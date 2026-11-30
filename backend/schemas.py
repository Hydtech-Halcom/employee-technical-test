"""Schema Pydantic untuk validasi request dan response analisis laporan."""

from pydantic import BaseModel, Field, field_validator

_SAMPLE_REPORT = (
    "Project: CIT-30\n"
    "SOW: CIT-30-001\n\n"
    "Pada tanggal 28 November teknisi melakukan instalasi perangkat access point "
    "sebanyak 5 unit. Dari 5 unit tersebut, 4 unit berhasil dikonfigurasi dan "
    "dapat terhubung ke jaringan.\n\n"
    "Satu perangkat masih mengalami masalah koneksi karena konfigurasi VLAN belum sesuai.\n\n"
    "Pengujian koneksi akhir belum dilakukan karena menunggu akses dari tim network.\n\n"
    "Dokumentasi instalasi untuk 4 perangkat yang berhasil sudah selesai dibuat."
)


class AnalyzeRequest(BaseModel):
    """Payload input laporan teks dari teknisi."""

    report_text: str = Field(
        ...,
        min_length=10,
        max_length=20000,
        description="Teks laporan pekerjaan teknisi lapangan (teks bebas).",
        examples=[_SAMPLE_REPORT],
    )

    @field_validator("report_text")
    @classmethod
    def strip_and_validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 10:
            raise ValueError("Laporan teks terlalu singkat atau hanya berisi spasi.")
        return cleaned


class CompletedTask(BaseModel):
    """Item pekerjaan yang sudah selesai dikerjakan."""

    task: str = Field(..., min_length=1, description="Nama pekerjaan yang selesai.")
    quantity: int | None = Field(
        default=None,
        ge=0,
        description="Jumlah unit/item yang selesai jika disebutkan dalam laporan.",
    )


class ReportAnalysis(BaseModel):
    """Output terstruktur hasil analisis laporan oleh LLM."""

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "project": "CIT-30",
                    "sow": "CIT-30-001",
                    "total_devices": 5,
                    "completed": [
                        {"task": "Instalasi perangkat access point", "quantity": 5},
                        {"task": "Konfigurasi perangkat access point", "quantity": 4},
                        {"task": "Pembuatan dokumentasi instalasi", "quantity": 4},
                    ],
                    "in_progress": [],
                    "pending": ["Pengujian koneksi akhir"],
                    "blockers": [
                        "Konfigurasi VLAN belum sesuai pada 1 perangkat",
                        "Akses dari tim network belum tersedia",
                    ],
                    "recommendations": [
                        "Sesuaikan konfigurasi VLAN pada 1 unit access point yang bermasalah",
                        "Koordinasi dengan tim network untuk mendapatkan akses pengujian",
                    ],
                }
            ]
        }
    }

    project: str | None = Field(default=None, description="Kode/nama project.")
    sow: str | None = Field(default=None, description="Nomor Scope of Work (SOW).")
    total_devices: int | None = Field(
        default=None,
        ge=0,
        description="Total perangkat yang disebut dalam laporan.",
    )
    completed: list[CompletedTask] = Field(
        default_factory=list,
        description="Daftar pekerjaan yang benar-benar sudah selesai beserta jumlah unit.",
    )
    in_progress: list[str] = Field(
        default_factory=list,
        description="Daftar pekerjaan yang sedang berjalan atau baru selesai sebagian.",
    )
    pending: list[str] = Field(
        default_factory=list,
        description="Daftar pekerjaan yang belum dikerjakan.",
    )
    blockers: list[str] = Field(
        default_factory=list,
        description="Daftar kendala atau hambatan yang ditemukan.",
    )
    recommendations: list[str] = Field(
        default_factory=list,
        description="Rekomendasi tindak lanjut berdasarkan kendala dan sisa pekerjaan.",
    )


class HealthResponse(BaseModel):
    """Status kesehatan layanan backend."""

    status: str
    llm_configured: bool
    llm_model: str


class PDFAnalyzeResponse(BaseModel):
    """Respons analisis dari file PDF yang diunggah beserta teks hasil ekstraksi."""

    filename: str
    extracted_text: str
    analysis: ReportAnalysis


class StoredReportSummary(BaseModel):
    """Ringkasan item riwayat analisis yang tersimpan di database."""

    id: int
    source_type: str
    source_filename: str | None = None
    project: str | None = None
    sow: str | None = None
    total_devices: int | None = None
    completed_count: int
    blockers_count: int
    created_at: str


class StoredReport(StoredReportSummary):
    """Detail lengkap riwayat analisis beserta teks laporan asli."""

    report_text: str
    analysis: ReportAnalysis
