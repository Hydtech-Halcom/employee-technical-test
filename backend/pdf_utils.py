"""Utilitas untuk ekstraksi teks dari PDF dan pembuatan laporan PDF terstruktur."""

import io

from fpdf import FPDF
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from schemas import ReportAnalysis

MAX_EXTRACTED_CHARS = 20000


class PDFExtractionError(Exception):
    """Dilempar ketika file PDF tidak valid, terenkripsi, atau tidak memiliki teks."""


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Mengekstrak teks dari file PDF yang diunggah."""
    if not pdf_bytes or b"%PDF" not in pdf_bytes[:1024]:
        raise PDFExtractionError("File yang diunggah bukan file PDF yang valid.")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        if reader.is_encrypted:
            decrypt_result = reader.decrypt("")
            if decrypt_result == 0:
                raise PDFExtractionError("File PDF terproteksi password dan tidak dapat dibaca.")

        pages_text: list[str] = []
        for page in reader.pages:
            text = (page.extract_text() or "").strip()
            if text:
                pages_text.append(text)
    except PDFExtractionError:
        raise
    except (PdfReadError, Exception) as exc:
        raise PDFExtractionError(f"Gagal membaca isi file PDF: {exc}") from exc

    combined = "\n\n".join(pages_text).strip()
    if len(combined) < 10:
        raise PDFExtractionError(
            "File PDF tidak mengandung teks yang cukup untuk dianalisis "
            "(pastikan bukan PDF hasil scan gambar)."
        )

    return combined[:MAX_EXTRACTED_CHARS]


def _to_latin1_safe(text: str) -> str:
    """Menormalisasi karakter agar aman dirender dengan font standar Helvetica FPDF."""
    replacements = {
        "\u2013": "-",
        "\u2014": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u00a0": " ",
    }
    normalized = text
    for src, target in replacements.items():
        normalized = normalized.replace(src, target)
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def _write_section(pdf: FPDF, title: str, items: list[str], empty_text: str) -> None:
    """Menulis satu blok kategori ke dokumen PDF."""
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(pdf.epw, 8, _to_latin1_safe(title), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(51, 65, 85)
    if not items:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "I", 10)
        pdf.set_text_color(100, 116, 139)
        pdf.multi_cell(
            pdf.epw,
            6,
            _to_latin1_safe(empty_text),
            new_x="LMARGIN",
            new_y="NEXT",
        )
    else:
        for item in items:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                pdf.epw,
                6,
                _to_latin1_safe(f"- {item}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )

    pdf.ln(3)


def render_analysis_pdf(analysis: ReportAnalysis) -> bytes:
    """Membuat file PDF terstruktur dari hasil analisis ReportAnalysis."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Judul Dokumen
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 10, "Laporan Analisis Pekerjaan Teknisi", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(
        0,
        6,
        "Ringkasan terstruktur otomatis dari Field Report Analyzer",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    # Ringkasan Metadata
    pdf.set_fill_color(241, 245, 249)
    pdf.set_draw_color(203, 213, 225)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(15, 23, 42)
    total_devices_label = (
        f"{analysis.total_devices} unit" if analysis.total_devices is not None else "-"
    )
    meta_line = (
        f"Project: {analysis.project or '-'}   |   "
        f"SOW: {analysis.sow or '-'}   |   "
        f"Total Perangkat: {total_devices_label}"
    )
    pdf.cell(
        0,
        10,
        _to_latin1_safe(meta_line),
        border=1,
        fill=True,
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(6)

    completed_lines = [
        f"{item.task} ({item.quantity} unit)" if item.quantity is not None else item.task
        for item in analysis.completed
    ]

    _write_section(
        pdf,
        f"Pekerjaan Selesai ({len(completed_lines)})",
        completed_lines,
        "Tidak ada pekerjaan selesai yang tercatat.",
    )
    _write_section(
        pdf,
        f"Sedang Berjalan ({len(analysis.in_progress)})",
        analysis.in_progress,
        "Tidak ada pekerjaan yang sedang berjalan.",
    )
    _write_section(
        pdf,
        f"Belum Dikerjakan ({len(analysis.pending)})",
        analysis.pending,
        "Tidak ada pekerjaan tertunda.",
    )
    _write_section(
        pdf,
        f"Kendala / Blockers ({len(analysis.blockers)})",
        analysis.blockers,
        "Tidak ada kendala yang dilaporkan.",
    )
    _write_section(
        pdf,
        f"Rekomendasi Tindak Lanjut ({len(analysis.recommendations)})",
        analysis.recommendations,
        "Tidak ada rekomendasi tambahan.",
    )

    return bytes(pdf.output())
