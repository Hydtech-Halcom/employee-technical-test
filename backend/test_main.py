"""Unit & integration tests untuk backend Report Analyzer."""

import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import Settings, get_settings
from fpdf import FPDF
from llm import (
    LLMConfigurationError,
    LLMInvalidOutputError,
    LLMTimeoutError,
    PLACEHOLDER_API_KEY,
    call_llm,
    extract_json_payload,
)
from main import app
from pdf_utils import PDFExtractionError, extract_text_from_pdf, render_analysis_pdf
from schemas import CompletedTask, ReportAnalysis


async def _noop_sleep(_seconds: float) -> None:
    return None


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "llm_api_key": "sk-test-valid-key",
        "llm_base_url": "https://api.example.com/v1",
        "llm_model": "gpt-4o-mini",
        "llm_timeout_seconds": 5.0,
        "llm_max_retries": 2,
        "database_path": BACKEND_DIR / ".pytest_test.db",
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_extract_json_payload_variants() -> None:
    plain = '{"project": "CIT-30", "sow": "CIT-30-001", "completed": []}'
    assert extract_json_payload(plain)["project"] == "CIT-30"

    fenced = '```json\n{"project": "CIT-30", "total_devices": 5}\n```'
    assert extract_json_payload(fenced)["total_devices"] == 5

    noisy = 'Berikut hasilnya:\n{"project": "CIT-30", "blockers": ["Akses"]}\nTerima kasih.'
    assert extract_json_payload(noisy)["blockers"] == ["Akses"]

    with pytest.raises(ValueError):
        extract_json_payload("bukan json sama sekali")

    with pytest.raises(ValueError):
        extract_json_payload("[1, 2, 3]")


@pytest.mark.anyio
async def test_call_llm_success_with_sample_report() -> None:
    sample_text = (BACKEND_DIR.parent / "sample" / "report.txt").read_text(encoding="utf-8")
    llm_json = {
        "project": "CIT-30",
        "sow": "CIT-30-001",
        "total_devices": 5,
        "completed": [
            {"task": "Instalasi access point", "quantity": 5},
            {"task": "Konfigurasi perangkat", "quantity": 4},
            {"task": "Dokumentasi instalasi", "quantity": 4},
        ],
        "in_progress": ["Konfigurasi VLAN pada 1 perangkat"],
        "pending": ["Pengujian koneksi akhir"],
        "blockers": ["Menunggu akses dari tim network"],
        "recommendations": [
            "Koordinasi dengan tim network untuk membuka akses pengujian koneksi akhir",
            "Sesuaikan konfigurasi VLAN pada 1 unit access point yang masih bermasalah",
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "gpt-4o-mini"
        assert body["temperature"] == 0.0
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(llm_json)}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await call_llm(
            sample_text,
            settings=_make_settings(),
            client=client,
            sleep_fn=_noop_sleep,
        )

    assert isinstance(result, ReportAnalysis)
    assert result.project == "CIT-30"
    assert result.total_devices == 5
    assert result.completed[0].quantity == 5
    assert result.completed[1].quantity == 4
    assert len(result.recommendations) == 2


@pytest.mark.anyio
async def test_call_llm_retries_on_503_then_succeeds() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "project": "CIT-30",
                                    "sow": None,
                                    "total_devices": 1,
                                    "completed": [],
                                    "in_progress": [],
                                    "pending": [],
                                    "blockers": [],
                                    "recommendations": [],
                                }
                            )
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await call_llm(
            "Laporan singkat instalasi 1 unit perangkat.",
            settings=_make_settings(llm_max_retries=2),
            client=client,
            sleep_fn=_noop_sleep,
        )

    assert attempts == 2
    assert result.project == "CIT-30"


@pytest.mark.anyio
async def test_call_llm_repairs_invalid_json_once() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "Maaf, ini teks bukan JSON"}}]},
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"project": "PRJ-1", "completed": [], "in_progress": [], "pending": [], "blockers": [], "recommendations": []}'
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await call_llm(
            "Laporan perbaikan konfigurasi switch lantai 2.",
            settings=_make_settings(),
            client=client,
            sleep_fn=_noop_sleep,
        )

    assert calls == 2
    assert result.project == "PRJ-1"


@pytest.mark.anyio
async def test_call_llm_raises_invalid_output_when_repair_fails() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "tetap bukan json"}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(LLMInvalidOutputError):
            await call_llm(
                "Laporan pekerjaan pemasangan kabel LAN.",
                settings=_make_settings(),
                client=client,
                sleep_fn=_noop_sleep,
            )


@pytest.mark.anyio
async def test_call_llm_falls_back_when_response_format_unsupported() -> None:
    seen_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        seen_payloads.append(payload)
        if "response_format" in payload:
            return httpx.Response(400, text="response_format not supported")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"project": "ALT-1", "completed": [], "in_progress": [], "pending": [], "blockers": [], "recommendations": []}'
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await call_llm(
            "Laporan pekerjaan router cabang barat.",
            settings=_make_settings(),
            client=client,
            sleep_fn=_noop_sleep,
        )

    assert len(seen_payloads) == 2
    assert "response_format" in seen_payloads[0]
    assert "response_format" not in seen_payloads[1]
    assert result.project == "ALT-1"


@pytest.mark.anyio
async def test_call_llm_timeout_raises_timeout_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(LLMTimeoutError):
            await call_llm(
                "Laporan pekerjaan server rack utama.",
                settings=_make_settings(llm_max_retries=1),
                client=client,
                sleep_fn=_noop_sleep,
            )


@pytest.mark.anyio
async def test_call_llm_missing_api_key_raises_config_error() -> None:
    with pytest.raises(LLMConfigurationError):
        await call_llm(
            "Laporan pekerjaan instalasi CCTV.",
            settings=_make_settings(llm_api_key=PLACEHOLDER_API_KEY),
            sleep_fn=_noop_sleep,
        )


@pytest.mark.anyio
async def test_call_llm_401_does_not_retry() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(401, text="Unauthorized")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(LLMConfigurationError):
            await call_llm(
                "Laporan pekerjaan instalasi firewall.",
                settings=_make_settings(llm_max_retries=2),
                client=client,
                sleep_fn=_noop_sleep,
            )

    assert attempts == 1


def test_api_endpoints(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    db_path = tmp_path / "api_test.db"
    app.dependency_overrides[get_settings] = lambda: _make_settings(
        llm_api_key="", database_path=db_path
    )
    try:
        client = TestClient(app)

        preflight = client.options(
            "/api/analyze",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["llm_configured"] is False

        sample = client.get("/api/sample")
        assert sample.status_code == 200
        assert "CIT-30" in sample.json()["report_text"]

        invalid = client.post("/api/analyze", json={"report_text": "   pendek  "})
        assert invalid.status_code == 422

        unconfigured = client.post(
            "/api/analyze",
            json={"report_text": "Teknisi memasang 2 unit router dan konfigurasi selesai."},
        )
        assert unconfigured.status_code == 503

        async def fake_call_llm(report_text: str, settings: Settings) -> ReportAnalysis:
            return ReportAnalysis(
                project="CIT-30",
                sow="CIT-30-001",
                total_devices=5,
                completed=[],
                in_progress=["Konfigurasi VLAN"],
                pending=[],
                blockers=[],
                recommendations=["Koordinasi tim network"],
            )

        monkeypatch.setattr("main.call_llm", fake_call_llm)
        app.dependency_overrides[get_settings] = lambda: _make_settings(database_path=db_path)
        ok = client.post(
            "/api/analyze",
            json={"report_text": "Teknisi memasang 5 unit AP sesuai jadwal."},
        )
        assert ok.status_code == 200
        assert ok.json()["project"] == "CIT-30"
    finally:
        app.dependency_overrides.clear()


def _make_sample_pdf_bytes(text: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in text.splitlines():
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 6, line or " ", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def test_render_and_extract_pdf_roundtrip() -> None:
    analysis = ReportAnalysis(
        project="CIT-30",
        sow="CIT-30-001",
        total_devices=5,
        completed=[
            CompletedTask(task="Instalasi access point", quantity=5),
            CompletedTask(task="Konfigurasi perangkat", quantity=4),
        ],
        in_progress=["Konfigurasi “VLAN” — 1 unit"],
        pending=["Pengujian koneksi akhir"],
        blockers=["Menunggu akses dari tim network"],
        recommendations=["Koordinasi akses tim network"],
    )

    pdf_bytes = render_analysis_pdf(analysis)
    assert pdf_bytes.startswith(b"%PDF")

    extracted = extract_text_from_pdf(pdf_bytes)
    assert "CIT-30" in extracted
    assert "CIT-30-001" in extracted
    assert "Instalasi access point (5 unit)" in extracted
    assert "Pengujian koneksi akhir" in extracted


def test_extract_text_from_pdf_errors() -> None:
    with pytest.raises(PDFExtractionError):
        extract_text_from_pdf(b"bukan file pdf")

    blank_pdf = FPDF()
    blank_pdf.add_page()
    with pytest.raises(PDFExtractionError):
        extract_text_from_pdf(bytes(blank_pdf.output()))


def test_pdf_endpoints(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sample_text = (BACKEND_DIR.parent / "sample" / "report.txt").read_text(encoding="utf-8")
    pdf_bytes = _make_sample_pdf_bytes(sample_text)
    db_path = tmp_path / "pdf_test.db"

    app.dependency_overrides[get_settings] = lambda: _make_settings(database_path=db_path)
    try:
        client = TestClient(app)

        bad_ext = client.post(
            "/api/analyze-pdf",
            files={"file": ("report.txt", b"hello world", "text/plain")},
        )
        assert bad_ext.status_code == 400

        bad_pdf = client.post(
            "/api/analyze-pdf",
            files={"file": ("broken.pdf", b"not-a-pdf", "application/pdf")},
        )
        assert bad_pdf.status_code == 422

        async def fake_call_llm(report_text: str, settings: Settings) -> ReportAnalysis:
            return ReportAnalysis(
                project="CIT-30",
                sow="CIT-30-001",
                total_devices=5,
                completed=[CompletedTask(task="Instalasi access point", quantity=5)],
                in_progress=[],
                pending=["Pengujian koneksi akhir"],
                blockers=["Menunggu akses dari tim network"],
                recommendations=["Koordinasi tim network"],
            )

        monkeypatch.setattr("main.call_llm", fake_call_llm)
        upload_res = client.post(
            "/api/analyze-pdf",
            files={"file": ("laporan-cit30.pdf", pdf_bytes, "application/pdf")},
        )
        assert upload_res.status_code == 200
        body = upload_res.json()
        assert body["filename"] == "laporan-cit30.pdf"
        assert "CIT-30" in body["extracted_text"]
        assert body["analysis"]["project"] == "CIT-30"

        export_res = client.post("/api/export-pdf", json=body["analysis"])
        assert export_res.status_code == 200
        assert export_res.headers["content-type"] == "application/pdf"
        assert 'filename="CIT-30-CIT-30-001.pdf"' in export_res.headers["content-disposition"]
        assert export_res.content.startswith(b"%PDF")
    finally:
        app.dependency_overrides.clear()


def test_history_persistence_and_endpoints(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db_path = tmp_path / "history.db"
    app.dependency_overrides[get_settings] = lambda: _make_settings(database_path=db_path)

    async def fake_call_llm(report_text: str, settings: Settings) -> ReportAnalysis:
        if "CIT-99" in report_text:
            return ReportAnalysis(
                project="CIT-99",
                sow="CIT-99-002",
                total_devices=2,
                completed=[CompletedTask(task="Pasang router", quantity=2)],
                in_progress=[],
                pending=[],
                blockers=["Listrik padam"],
                recommendations=["Siapkan UPS"],
            )
        return ReportAnalysis(
            project="CIT-30",
            sow="CIT-30-001",
            total_devices=5,
            completed=[CompletedTask(task="Instalasi AP", quantity=5)],
            in_progress=[],
            pending=[],
            blockers=[],
            recommendations=[],
        )

    monkeypatch.setattr("main.call_llm", fake_call_llm)
    try:
        client = TestClient(app)

        assert client.get("/api/reports").json() == []

        r1 = client.post(
            "/api/analyze",
            json={"report_text": "Laporan CIT-30 instalasi 5 unit AP selesai."},
        )
        assert r1.status_code == 200

        r2 = client.post(
            "/api/analyze",
            json={"report_text": "Laporan CIT-99 pemasangan 2 router terkendala listrik."},
        )
        assert r2.status_code == 200

        all_items = client.get("/api/reports").json()
        assert len(all_items) == 2
        assert all_items[0]["project"] == "CIT-99"
        assert all_items[0]["blockers_count"] == 1
        assert all_items[1]["project"] == "CIT-30"

        filtered = client.get("/api/reports", params={"q": "CIT-30"}).json()
        assert len(filtered) == 1
        assert filtered[0]["sow"] == "CIT-30-001"

        detail = client.get(f"/api/reports/{all_items[0]['id']}")
        assert detail.status_code == 200
        assert "CIT-99" in detail.json()["report_text"]
        assert detail.json()["analysis"]["project"] == "CIT-99"

        deleted = client.delete(f"/api/reports/{all_items[0]['id']}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True

        missing = client.get(f"/api/reports/{all_items[0]['id']}")
        assert missing.status_code == 404

        remaining = client.get("/api/reports").json()
        assert len(remaining) == 1
        assert remaining[0]["project"] == "CIT-30"
    finally:
        app.dependency_overrides.clear()
