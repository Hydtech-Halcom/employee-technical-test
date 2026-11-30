"""Integrasi HTTP ke endpoint LLM (OpenAI-compatible) beserta retry & validasi."""

import asyncio
import json
import re
from typing import Any, Awaitable, Callable

import httpx
from pydantic import ValidationError

from config import Settings
from prompts import SYSTEM_PROMPT, build_user_prompt
from schemas import CompletedTask, ReportAnalysis

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
PLACEHOLDER_API_KEY = "sk-xxxxxxxxxxxxxxxxxxxxxxxx"


class LLMConfigurationError(Exception):
    """Dilempar ketika konfigurasi LLM (misalnya API key) belum lengkap."""


class LLMUpstreamError(Exception):
    """Dilempar ketika pemanggilan ke provider LLM gagal."""


class LLMTimeoutError(LLMUpstreamError):
    """Dilempar ketika request ke provider LLM melebihi batas timeout."""


class LLMInvalidOutputError(LLMUpstreamError):
    """Dilempar ketika output LLM tidak berupa JSON yang valid sesuai skema."""


def extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Mengambil objek JSON dari respons teks LLM, termasuk jika terbungkus markdown."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise ValueError("Respons LLM kosong.")

    # Hilangkan pembungkus code block markdown seperti ```json ... ```
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("Tidak ditemukan objek JSON yang valid pada respons LLM.")
        parsed = json.loads(cleaned[start : end + 1])

    if not isinstance(parsed, dict):
        raise ValueError("Output JSON LLM harus berupa object ({...}).")

    return parsed


def _normalize_analysis(analysis: ReportAnalysis) -> ReportAnalysis:
    """Membersihkan spasi berlebih dan entri kosong dari hasil ekstraksi."""
    cleaned_completed = [
        CompletedTask(task=item.task.strip(), quantity=item.quantity)
        for item in analysis.completed
        if item.task.strip()
    ]
    return ReportAnalysis(
        project=analysis.project.strip() if analysis.project else None,
        sow=analysis.sow.strip() if analysis.sow else None,
        total_devices=analysis.total_devices,
        completed=cleaned_completed,
        in_progress=[item.strip() for item in analysis.in_progress if item.strip()],
        pending=[item.strip() for item in analysis.pending if item.strip()],
        blockers=[item.strip() for item in analysis.blockers if item.strip()],
        recommendations=[
            item.strip() for item in analysis.recommendations if item.strip()
        ],
    )


async def _send_chat_completion(
    client: httpx.AsyncClient,
    settings: Settings,
    messages: list[dict[str, str]],
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> str:
    """Mengirim request chat completion dengan retry dan backoff untuk error sementara."""
    base_url = settings.llm_base_url.rstrip("/")
    endpoint = f"{base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }

    use_json_mode = True
    last_error: Exception | None = None

    for attempt in range(settings.llm_max_retries + 1):
        payload: dict[str, Any] = {
            "model": settings.llm_model,
            "messages": messages,
            "temperature": 0.0,
        }
        if use_json_mode:
            payload["response_format"] = {"type": "json_object"}

        try:
            response = await client.post(endpoint, headers=headers, json=payload)

            # Beberapa provider OpenAI-compatible tidak mendukung response_format
            if response.status_code == 400 and use_json_mode:
                use_json_mode = False
                response = await client.post(
                    endpoint,
                    headers=headers,
                    json={
                        "model": settings.llm_model,
                        "messages": messages,
                        "temperature": 0.0,
                    },
                )

            if response.status_code in RETRYABLE_STATUS_CODES:
                last_error = LLMUpstreamError(
                    f"Provider LLM mengembalikan status {response.status_code}."
                )
                if attempt < settings.llm_max_retries:
                    await sleep_fn(0.5 * (2**attempt))
                    continue
                raise last_error

            if response.status_code in (401, 403):
                raise LLMConfigurationError(
                    "Autentikasi ke provider LLM gagal. Periksa LLM_API_KEY Anda."
                )

            if response.status_code >= 400:
                raise LLMUpstreamError(
                    f"Request ke provider LLM gagal (HTTP {response.status_code}): {response.text[:300]}"
                )

            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                raise LLMInvalidOutputError("Respons provider LLM tidak memiliki choices.")

            content = choices[0].get("message", {}).get("content")
            if not isinstance(content, str) or not content.strip():
                raise LLMInvalidOutputError("Konten respons LLM kosong.")

            return content

        except httpx.TimeoutException as exc:
            last_error = LLMTimeoutError(
                f"Permintaan ke LLM timeout setelah {settings.llm_timeout_seconds} detik."
            )
            if attempt < settings.llm_max_retries:
                await sleep_fn(0.5 * (2**attempt))
                continue
            raise last_error from exc

        except httpx.RequestError as exc:
            last_error = LLMUpstreamError(f"Gagal terhubung ke provider LLM: {exc}")
            if attempt < settings.llm_max_retries:
                await sleep_fn(0.5 * (2**attempt))
                continue
            raise last_error from exc

    raise last_error or LLMUpstreamError("Gagal memanggil provider LLM.")


async def call_llm(
    report_text: str,
    settings: Settings,
    client: httpx.AsyncClient | None = None,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> ReportAnalysis:
    """Menganalisis teks laporan menggunakan LLM dan memvalidasi hasil ke skema Pydantic."""
    api_key = settings.llm_api_key.strip()
    if not api_key or api_key == PLACEHOLDER_API_KEY:
        raise LLMConfigurationError(
            "LLM_API_KEY belum dikonfigurasi. Salin .env.example ke backend/.env dan isi API key yang valid."
        )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(report_text)},
    ]

    async def _run_with_client(active_client: httpx.AsyncClient) -> ReportAnalysis:
        raw_content = await _send_chat_completion(
            active_client, settings, messages, sleep_fn=sleep_fn
        )

        # Coba parse & validasi; jika gagal, lakukan 1x repair turn ke LLM
        for repair_attempt in range(2):
            try:
                parsed = extract_json_payload(raw_content)
                validated = ReportAnalysis.model_validate(parsed)
                return _normalize_analysis(validated)
            except (ValueError, json.JSONDecodeError, ValidationError) as err:
                if repair_attempt == 1:
                    raise LLMInvalidOutputError(
                        f"Output LLM tidak sesuai skema JSON yang diharapkan: {err}"
                    ) from err

                repair_messages = [
                    *messages,
                    {"role": "assistant", "content": raw_content},
                    {
                        "role": "user",
                        "content": (
                            f"Output JSON sebelumnya tidak valid ({err}). "
                            "Perbaiki dan kembalikan HANYA satu objek JSON yang valid sesuai skema."
                        ),
                    },
                ]
                raw_content = await _send_chat_completion(
                    active_client, settings, repair_messages, sleep_fn=sleep_fn
                )

        raise LLMInvalidOutputError("Gagal memvalidasi output LLM.")

    if client is not None:
        return await _run_with_client(client)

    timeout = httpx.Timeout(settings.llm_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout) as managed_client:
        return await _run_with_client(managed_client)
