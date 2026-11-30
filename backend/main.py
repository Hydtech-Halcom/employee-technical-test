"""Entry point backend.

Jalankan: uvicorn main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
from pathlib import Path
import re

from fastapi import Depends, FastAPI, File, HTTPException, Query, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware

from config import Settings, get_settings
from database import delete_report, get_report, init_db, list_reports, save_report
from llm import (
    LLMConfigurationError,
    LLMTimeoutError,
    LLMUpstreamError,
    PLACEHOLDER_API_KEY,
    call_llm,
)
from pdf_utils import PDFExtractionError, extract_text_from_pdf, render_analysis_pdf
from schemas import (
    AnalyzeRequest,
    HealthResponse,
    PDFAnalyzeResponse,
    ReportAnalysis,
    StoredReport,
    StoredReportSummary,
)

SAMPLE_REPORT_PATH = Path(__file__).resolve().parent.parent / "sample" / "report.txt"
MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Menyiapkan tabel database SQLite saat aplikasi dimulai."""
    init_db(get_settings().database_path)
    yield


app = FastAPI(
    title="Field Technician Report Analyzer API",
    description=(
        "## Field Report Analyzer\n\n"
        "REST API untuk menganalisis laporan pekerjaan teknisi lapangan secara otomatis "
        "menggunakan **Large Language Model (LLM)** dan menghasilkan data terstruktur.\n\n"
        "### Fitur Utama\n"
        "- 📄 **Analisis teks laporan** → JSON terstruktur (`completed`, `in_progress`, `pending`, `blockers`, `recommendations`)\n"
        "- 📤 **Upload PDF** → ekstrak teks otomatis lalu analisis\n"
        "- 📥 **Ekspor PDF** → unduh hasil analisis dalam format dokumen\n"
        "- 🗄️ **Riwayat Analisis** → tersimpan permanen di SQLite, dapat dicari dan dihapus\n\n"
        "### Cara Mencoba\n"
        "1. Jalankan `GET /api/sample` untuk mendapatkan contoh teks laporan.\n"
        "2. Salin teks tersebut lalu kirim ke `POST /api/analyze`.\n"
        "3. Gunakan respons JSON dari langkah 2 untuk mencoba `POST /api/export-pdf`.\n\n"
        "> **Catatan:** `LLM_API_KEY` dikonfigurasi di `backend/.env` — tidak pernah dikirim ke frontend."
    ),
    version="1.1.0",
    contact={
        "name": "Field Report Analyzer",
    },
    license_info={
        "name": "MIT",
    },
    openapi_tags=[
        {
            "name": "System",
            "description": "Endpoint untuk mengecek status server dan kesiapan konfigurasi LLM.",
        },
        {
            "name": "Report",
            "description": (
                "Endpoint utama: analisis laporan teks, upload PDF, dan ekspor hasil ke PDF."
            ),
        },
        {
            "name": "History",
            "description": (
                "Endpoint riwayat analisis: daftar, detail, pencarian, dan hapus entri yang tersimpan di database SQLite."
            ),
        },
    ],
    lifespan=lifespan,
)

_default_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_default_settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _analyze_with_http_mapping(
    report_text: str,
    settings: Settings,
) -> ReportAnalysis:
    """Memanggil LLM dan memetakan exception ke HTTP status code yang sesuai."""
    try:
        return await call_llm(report_text, settings=settings)
    except LLMConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except LLMTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
        ) from exc
    except LLMUpstreamError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


def _build_pdf_filename(analysis: ReportAnalysis) -> str:
    """Membentuk nama file PDF unduhan yang aman."""
    parts = [p for p in (analysis.project, analysis.sow) if p]
    raw_slug = "-".join(parts) if parts else "laporan-analisis"
    safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_slug).strip("-") or "laporan-analisis"
    return f"{safe_slug}.pdf"


@app.get(
    "/api/health",
    response_model=HealthResponse,
    tags=["System"],
    summary="Cek status server dan kesiapan LLM",
)
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """
    Mengecek apakah server berjalan normal dan apakah `LLM_API_KEY` sudah dikonfigurasi.

    - `llm_configured: true` → siap menerima permintaan analisis.
    - `llm_configured: false` → isi `LLM_API_KEY` di `backend/.env` terlebih dahulu.
    """
    api_key = settings.llm_api_key.strip()
    is_configured = bool(api_key and api_key != PLACEHOLDER_API_KEY)
    return HealthResponse(
        status="ok",
        llm_configured=is_configured,
        llm_model=settings.llm_model,
    )


@app.get(
    "/api/sample",
    tags=["Report"],
    summary="Ambil contoh laporan teknisi",
    response_description="Teks laporan contoh dari file sample/report.txt",
)
async def get_sample_report() -> dict[str, str]:
    """
    Mengembalikan isi file `sample/report.txt` sebagai contoh laporan teknisi.

    Gunakan teks ini untuk mencoba endpoint `POST /api/analyze` di Swagger.
    """
    if not SAMPLE_REPORT_PATH.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File sample/report.txt tidak ditemukan.",
        )
    return {"report_text": SAMPLE_REPORT_PATH.read_text(encoding="utf-8")}


@app.post(
    "/api/analyze",
    response_model=ReportAnalysis,
    tags=["Report"],
    summary="Analisis laporan teknisi (teks)",
    response_description="Hasil analisis laporan dalam format JSON terstruktur",
)
async def analyze_report(
    payload: AnalyzeRequest,
    settings: Settings = Depends(get_settings),
) -> ReportAnalysis:
    """
    Menerima teks laporan teknisi lapangan dan menganalisisnya menggunakan LLM.

    **Alur kerja:**
    1. Validasi input (minimal 10 karakter, maksimal 20.000 karakter).
    2. Kirim teks ke LLM bersama system prompt anti-asumsi.
    3. Parse dan validasi respons JSON dari LLM.
    4. Simpan hasil ke database SQLite.
    5. Kembalikan JSON terstruktur.

    **Catatan penting:**
    > "Instalasi 5 unit" **bukan berarti** semua 5 unit berhasil dikonfigurasi.
    > Output mencerminkan isi laporan, bukan asumsi.
    """
    analysis = await _analyze_with_http_mapping(payload.report_text, settings=settings)
    save_report(
        settings.database_path,
        source_type="text",
        report_text=payload.report_text,
        analysis=analysis,
    )
    return analysis


@app.post(
    "/api/analyze-pdf",
    response_model=PDFAnalyzeResponse,
    tags=["Report"],
    summary="Analisis laporan teknisi dari file PDF",
    response_description="Teks yang diekstrak dari PDF beserta hasil analisis terstruktur",
)
async def analyze_pdf_report(
    file: UploadFile = File(..., description="File PDF laporan teknisi (maks. 10 MB)."),
    settings: Settings = Depends(get_settings),
) -> PDFAnalyzeResponse:
    """
    Menerima file PDF laporan teknisi, mengekstrak teksnya, lalu menganalisisnya.

    **Batasan:**
    - Hanya file `.pdf` yang diterima.
    - Maksimal ukuran file: **10 MB**.
    - PDF hasil scan gambar (tanpa layer teks) tidak didukung.

    Respons menyertakan `extracted_text` (teks yang diekstrak) dan `analysis` (hasil analisis).
    """
    filename = file.filename or "laporan.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format file harus berupa PDF (.pdf).",
        )

    pdf_bytes = await file.read()
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Ukuran file PDF melebihi batas maksimal 10 MB.",
        )

    try:
        extracted_text = extract_text_from_pdf(pdf_bytes)
    except PDFExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    analysis = await _analyze_with_http_mapping(extracted_text, settings=settings)
    save_report(
        settings.database_path,
        source_type="pdf",
        source_filename=filename,
        report_text=extracted_text,
        analysis=analysis,
    )
    return PDFAnalyzeResponse(
        filename=filename,
        extracted_text=extracted_text,
        analysis=analysis,
    )


@app.post(
    "/api/export-pdf",
    tags=["Report"],
    summary="Ekspor hasil analisis ke file PDF",
    response_description="File PDF yang siap diunduh",
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "File PDF berisi laporan analisis terstruktur siap diunduh.",
        }
    },
)
async def export_analysis_pdf(analysis: ReportAnalysis) -> Response:
    """
    Menerima JSON `ReportAnalysis` dan menghasilkan file **PDF terstruktur** yang siap diunduh.

    PDF berisi:
    - Judul dan metadata (`Project`, `SOW`, `Total Perangkat`)
    - Pekerjaan Selesai (dengan jumlah unit)
    - Pekerjaan Sedang Berjalan
    - Pekerjaan Belum Dikerjakan
    - Kendala / Blockers
    - Rekomendasi Tindak Lanjut

    **Tips:** Gunakan respons dari `POST /api/analyze` sebagai body request di sini.
    """
    pdf_bytes = render_analysis_pdf(analysis)
    filename = _build_pdf_filename(analysis)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/api/reports",
    response_model=list[StoredReportSummary],
    tags=["History"],
    summary="Daftar riwayat analisis",
    response_description="Daftar ringkasan analisis, diurutkan dari yang terbaru",
)
async def get_report_history(
    limit: int = Query(50, ge=1, le=200, description="Jumlah maksimal item yang dikembalikan."),
    q: str | None = Query(
        None,
        description="Kata kunci pencarian di kolom project, SOW, nama file, atau isi laporan.",
    ),
    settings: Settings = Depends(get_settings),
) -> list[StoredReportSummary]:
    """
    Mengambil daftar riwayat analisis yang tersimpan di database SQLite.

    - Gunakan parameter `q` untuk mencari berdasarkan nama project, SOW, nama file PDF, atau kata kunci di dalam teks laporan.
    - Gunakan parameter `limit` untuk membatasi jumlah hasil.
    """
    return list_reports(settings.database_path, limit=limit, query=q)


@app.get(
    "/api/reports/{report_id}",
    response_model=StoredReport,
    tags=["History"],
    summary="Detail satu riwayat analisis",
    response_description="Detail lengkap termasuk teks laporan asli dan hasil analisis",
)
async def get_report_detail(
    report_id: int,
    settings: Settings = Depends(get_settings),
) -> StoredReport:
    """
    Mengambil detail lengkap satu riwayat analisis berdasarkan `id`.

    Respons menyertakan `report_text` (teks laporan asli) dan `analysis` (hasil analisis lengkap).
    """
    report = get_report(settings.database_path, report_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Riwayat analisis dengan ID {report_id} tidak ditemukan.",
        )
    return report


@app.delete(
    "/api/reports/{report_id}",
    tags=["History"],
    summary="Hapus satu riwayat analisis",
    response_description="Konfirmasi penghapusan",
)
async def remove_report(
    report_id: int,
    settings: Settings = Depends(get_settings),
) -> dict[str, int | bool]:
    """
    Menghapus satu item riwayat analisis dari database berdasarkan `id`.

    Mengembalikan `{ "deleted": true, "id": <id> }` jika berhasil,
    atau HTTP `404` jika ID tidak ditemukan.
    """
    deleted = delete_report(settings.database_path, report_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Riwayat analisis dengan ID {report_id} tidak ditemukan.",
        )
    return {"deleted": True, "id": report_id}
