"""Lapisan penyimpanan permanen SQLite untuk riwayat analisis laporan."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterator

from schemas import ReportAnalysis, StoredReport, StoredReportSummary


def init_db(db_path: Path) -> None:
    """Memastikan direktori database dan tabel analysis_reports tersedia."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analysis_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_type TEXT NOT NULL,
                source_filename TEXT,
                report_text TEXT NOT NULL,
                project TEXT,
                sow TEXT,
                total_devices INTEGER,
                analysis_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


@contextmanager
def _connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Membuka koneksi SQLite yang siap pakai setelah memastikan schema ada."""
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _row_to_summary(row: sqlite3.Row, analysis: ReportAnalysis) -> StoredReportSummary:
    return StoredReportSummary(
        id=row["id"],
        source_type=row["source_type"],
        source_filename=row["source_filename"],
        project=row["project"],
        sow=row["sow"],
        total_devices=row["total_devices"],
        completed_count=len(analysis.completed),
        blockers_count=len(analysis.blockers),
        created_at=row["created_at"],
    )


def save_report(
    db_path: Path,
    *,
    source_type: str,
    report_text: str,
    analysis: ReportAnalysis,
    source_filename: str | None = None,
) -> StoredReport:
    """Menyimpan hasil analisis baru ke database SQLite."""
    created_at = datetime.now(timezone.utc).isoformat()
    analysis_json = analysis.model_dump_json()

    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO analysis_reports (
                source_type,
                source_filename,
                report_text,
                project,
                sow,
                total_devices,
                analysis_json,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_type,
                source_filename,
                report_text,
                analysis.project,
                analysis.sow,
                analysis.total_devices,
                analysis_json,
                created_at,
            ),
        )
        new_id = int(cursor.lastrowid)

    return StoredReport(
        id=new_id,
        source_type=source_type,
        source_filename=source_filename,
        project=analysis.project,
        sow=analysis.sow,
        total_devices=analysis.total_devices,
        completed_count=len(analysis.completed),
        blockers_count=len(analysis.blockers),
        created_at=created_at,
        report_text=report_text,
        analysis=analysis,
    )


def list_reports(
    db_path: Path,
    *,
    limit: int = 50,
    query: str | None = None,
) -> list[StoredReportSummary]:
    """Mengambil daftar riwayat analisis terbaru, dengan filter pencarian opsional."""
    safe_limit = max(1, min(limit, 200))
    cleaned_query = (query or "").strip()

    with _connect(db_path) as conn:
        if cleaned_query:
            like = f"%{cleaned_query}%"
            rows = conn.execute(
                """
                SELECT * FROM analysis_reports
                WHERE COALESCE(project, '') LIKE ?
                   OR COALESCE(sow, '') LIKE ?
                   OR COALESCE(source_filename, '') LIKE ?
                   OR report_text LIKE ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (like, like, like, like, safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM analysis_reports
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()

    results: list[StoredReportSummary] = []
    for row in rows:
        analysis = ReportAnalysis.model_validate_json(row["analysis_json"])
        results.append(_row_to_summary(row, analysis))
    return results


def get_report(db_path: Path, report_id: int) -> StoredReport | None:
    """Mengambil detail satu riwayat analisis berdasarkan ID."""
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM analysis_reports WHERE id = ?",
            (report_id,),
        ).fetchone()

    if row is None:
        return None

    analysis = ReportAnalysis.model_validate_json(row["analysis_json"])
    summary = _row_to_summary(row, analysis)
    return StoredReport(
        **summary.model_dump(),
        report_text=row["report_text"],
        analysis=analysis,
    )


def delete_report(db_path: Path, report_id: int) -> bool:
    """Menghapus satu riwayat analisis berdasarkan ID."""
    with _connect(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM analysis_reports WHERE id = ?",
            (report_id,),
        )
        return cursor.rowcount > 0
