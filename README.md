# Technical Test — Programmer (AI & Web Developer)

**Durasi: 60 menit** · **Live coding** · AI coding tools boleh dipakai.

---

## Konteks

Perusahaan punya teknisi lapangan yang bekerja berdasarkan Scope of Work (SOW).
Setiap teknisi menulis laporan pekerjaan dalam bentuk teks bebas. Manajemen ingin
laporan tersebut dianalisis otomatis oleh AI menjadi data terstruktur:

- pekerjaan selesai
- pekerjaan berjalan
- pekerjaan belum dikerjakan
- kendala
- rekomendasi tindak lanjut

Contoh laporan ada di [`sample/report.txt`](sample/report.txt).

> Perhatikan: "instalasi 5 unit" **tidak** berarti kelima perangkat berhasil dikonfigurasi.
> Output harus mencerminkan isi laporan, bukan asumsi.

---

## Requirement

**Software**

| Kebutuhan | Versi minimum | Catatan |
| --- | --- | --- |
| Python | 3.10 | 3.11 / 3.12 juga boleh |
| Node.js | 20 (LTS) | termasuk `npm` 10+ |
| Git | sembarang | opsional, untuk versioning |
| Editor | - | VS Code / Cursor / dll, bebas |
| OS | Windows 10 / macOS 12 / Ubuntu 20.04 | apa pun yang bisa jalan Python + Node |

Tidak perlu Docker, database, atau cloud account.

**Akses & kredensial**

- `LLM_API_KEY` untuk testing: disediakan interviewer lewat environment (limit penggunaan terbatas).
- `LLM_BASE_URL` dan `LLM_MODEL` mengikuti provider yang dipakai; lihat `.env.example`.
- Koneksi internet: hanya untuk memanggil endpoint LLM. Dependency sudah bisa di-install dari `requirements.txt` dan `package.json`.

**Pengetahuan yang diasumsikan**

- Python: async/await atau `httpx`/`requests`, class dasar.
- HTTP: method, header, status code, JSON.
- React dasar: component, state, fetch.
- Git dasar (opsional, tidak dinilai).

---

## Yang sudah disediakan

| Disediakan                             | Tidak disediakan           |
| -------------------------------------- | -------------------------- |
| Python 3.10+ & Node 20+                | Fungsi `call_llm()`        |
| `backend/` kosong + `requirements.txt` | Endpoint API               |
| `frontend/` kosong React + Vite + TS   | System prompt              |
| `sample/report.txt`                    | Pydantic schema / validasi |
| `.env.example` (LLM_API_KEY, dll)      | Error handling & retry     |
|                                        | UI aplikasi                |

Implementasi **semuanya** tugas Anda.

---

## Task A — Python & LLM Integration

Backend di `backend/`:

1. REST API yang menerima laporan teks.
2. Integrasi LLM via HTTP API.
3. System prompt.

Contoh output yang diharapkan (bentuk boleh berbeda, isi tidak boleh):

```json
{
  "project": "CIT-30",
  "sow": "CIT-30-001",
  "total_devices": 5,
  "completed": [
    { "task": "Instalasi access point", "quantity": 5 },
    { "task": "Konfigurasi perangkat", "quantity": 4 },
    { "task": "Dokumentasi instalasi", "quantity": 4 }
  ],
  "in_progress": ["Konfigurasi VLAN pada 1 perangkat"],
  "pending": ["Pengujian koneksi akhir"],
  "blockers": ["Menunggu akses dari tim network"]
}
```

## Task B — Frontend

Aplikasi React :

- Textarea input laporan + tombol **Analyze**.
- Integrasi ke backend Anda.
- Hasil ditampilkan per kategori.

## Task C — Problem Solving & AI Reliability

## Task D — Improvement

## Menjalankan

**Backend**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
copy ..\.env.example .env     # lalu isi LLM_API_KEY
uvicorn main:app --reload --port 8000
```

**Frontend**

```bash
cd frontend
npm install
npm run dev
```

Frontend jalan di `http://localhost:5173`, backend di `http://localhost:8000`.


YANG SUDAH DI JALANKAN :

# Ringkasan Implementasi — Field Report Analyzer

Dokumen ini merangkum seluruh bagian yang telah dikerjakan pada proyek **Technical Test — Programmer (AI & Web Developer)**.

---

## 1. Apa yang Sudah Dibuat

### A. Backend (Python, FastAPI, Pydantic, HTTPX, PyPDF, FPDF2, SQLite)
Lokasi: `backend/`

#### Konfigurasi Environment (`backend/config.py`, `backend/.env`)
Membaca konfigurasi dari `backend/.env` via `pydantic-settings`:
| Variabel | Nilai Default / Aktif |
|---|---|
| `LLM_API_KEY` | Google AI Studio key (di `backend/.env`) |
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` |
| `LLM_MODEL` | `gemini-2.5-flash` |
| `LLM_TIMEOUT_SECONDS` | `30.0` |
| `LLM_MAX_RETRIES` | `2` |
| `DATABASE_PATH` | `backend/data/reports.db` |
| `CORS_ORIGINS` | `http://localhost:5173`, `http://127.0.0.1:5173` |

#### Schema & Validasi Data (`backend/schemas.py`)
- `AnalyzeRequest` — validasi teks laporan (10–20.000 karakter non-spasi).
- `CompletedTask` — `{ task: str, quantity: int | None }`.
- `ReportAnalysis` — output terstruktur (`project`, `sow`, `total_devices`, `completed`, `in_progress`, `pending`, `blockers`, `recommendations`).
- `PDFAnalyzeResponse` — respons analisis dari upload PDF (`filename`, `extracted_text`, `analysis`).
- `StoredReportSummary` — ringkasan item riwayat dari database.
- `StoredReport` — detail lengkap riwayat termasuk teks laporan asli.
- `HealthResponse` — status server dan kesiapan `LLM_API_KEY`.

#### System Prompt Anti-Asumsi (`backend/prompts.py`)
- `SYSTEM_PROMPT` — instruksi ketat: kembalikan hanya JSON valid, dilarang berasumsi (instalasi 5 unit ≠ 5 unit sukses dikonfigurasi), isi `null`/`[]` jika tidak ada data, `recommendations` harus berbasis `blockers` dan `pending`.
- `build_user_prompt(report_text)` — memisahkan instruksi dari isi laporan dengan pembatas eksplisit.

#### Integrasi LLM & AI Reliability (`backend/llm.py`)
- `call_llm()` — `POST {LLM_BASE_URL}/chat/completions` async via `httpx.AsyncClient` (`temperature=0.0`, `response_format: json_object`).
- **Retry & Exponential Backoff** untuk `429`, `500`–`504`, timeout, error koneksi. Tidak retry `401`/`403`.
- **Fallback `response_format`** otomatis jika provider menolak dengan `400`.
- **Ekstraksi JSON + 1x Repair Turn** — `extract_json_payload()` menangani JSON dalam markdown fence; jika gagal validasi Pydantic, melakukan satu putaran perbaikan ke LLM sebelum melempar `LLMInvalidOutputError`.

#### Utilitas PDF (`backend/pdf_utils.py`)
- `extract_text_from_pdf(pdf_bytes)` — ekstraksi teks per halaman via `pypdf`. Menolak non-PDF, terenkripsi, dan PDF scan tanpa teks (`PDFExtractionError`).
- `render_analysis_pdf(analysis)` — menghasilkan PDF terstruktur via `fpdf2` (judul, kotak metadata, 5 kategori hasil analisis) dengan `_to_latin1_safe()` untuk normalisasi karakter.

#### Database Permanen (`backend/database.py`)
- SQLite melalui `sqlite3` bawaan Python (tanpa ORM eksternal).
- `init_db(db_path)` — membuat direktori dan tabel `analysis_reports` jika belum ada.
- `save_report(...)` — menyimpan laporan dan hasil analisis (sebagai JSON) ke database.
- `list_reports(db_path, limit, query)` — daftar riwayat terbaru; mendukung pencarian teks bebas di kolom `project`, `sow`, `source_filename`, dan `report_text`.
- `get_report(db_path, id)` — detail lengkap satu entri.
- `delete_report(db_path, id)` — hapus satu entri.

#### REST API Endpoints (`backend/main.py`)
| Method | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/api/health` | Status server & kesiapan `LLM_API_KEY` |
| `GET` | `/api/sample` | Mengambil contoh laporan `sample/report.txt` |
| `POST` | `/api/analyze` | Analisis teks laporan → JSON + simpan ke DB |
| `POST` | `/api/analyze-pdf` | Upload `.pdf` → ekstrak teks → analisis → simpan ke DB |
| `POST` | `/api/export-pdf` | JSON `ReportAnalysis` → unduh file `.pdf` |
| `GET` | `/api/reports` | Daftar riwayat analisis (param: `limit`, `q`) |
| `GET` | `/api/reports/{id}` | Detail satu riwayat analisis |
| `DELETE` | `/api/reports/{id}` | Hapus satu riwayat analisis |

---

### B. Frontend (React, TypeScript, Vite)
Lokasi: `frontend/`

- **Vite Proxy** (`vite.config.ts`) — `/api` → `http://localhost:8000`.
- **TypeScript Types** (`src/types.ts`) — `ReportAnalysis`, `CompletedTask`, `HealthResponse`, `PDFAnalyzeResponse`, `StoredReportSummary`, `StoredReport`.
- **API Client** (`src/api.ts`) — `fetchHealth`, `fetchSampleReport`, `analyzeReport`, `analyzePdfReport`, `exportAnalysisPdf`, `fetchReports`, `fetchReportDetail`, `deleteReport`.
- **Antarmuka Aplikasi** (`src/App.tsx`, `src/styles.css`):
  - Status koneksi backend & kesiapan `LLM_API_KEY`.
  - **Upload PDF** (file `.pdf`) → otomatis isi textarea + tampilkan hasil analisis.
  - Textarea laporan teknisi + penghitung karakter.
  - Tombol **Muat Contoh**, **Reset**, **Analyze**.
  - **Panel Riwayat Analisis** — daftar scrollable dengan badge `text`/`pdf`, jumlah selesai & kendala, timestamp; klik item untuk memuat ulang hasilnya; tombol **Hapus** per item; kolom pencarian bebas.
  - Hasil analisis per kategori dengan badge jumlah unit (`Pekerjaan Selesai`, `Sedang Berjalan`, `Belum Dikerjakan`, `Kendala`, `Rekomendasi`).
  - Tombol **Ekspor PDF** dan toggle **Lihat Raw JSON**.

---

### C. Hasil Pengujian

#### Unit & Integration Test Backend (`pytest`) — **14 passed, 1 warning in 4.32s**
Perintah: `backend\.venv\Scripts\python -m pytest -v backend\test_main.py`

| Test | Status |
|---|---|
| `test_extract_json_payload_variants` | ✅ PASSED |
| `test_call_llm_success_with_sample_report[asyncio]` | ✅ PASSED |
| `test_call_llm_retries_on_503_then_succeeds[asyncio]` | ✅ PASSED |
| `test_call_llm_repairs_invalid_json_once[asyncio]` | ✅ PASSED |
| `test_call_llm_raises_invalid_output_when_repair_fails[asyncio]` | ✅ PASSED |
| `test_call_llm_falls_back_when_response_format_unsupported[asyncio]` | ✅ PASSED |
| `test_call_llm_timeout_raises_timeout_error[asyncio]` | ✅ PASSED |
| `test_call_llm_missing_api_key_raises_config_error[asyncio]` | ✅ PASSED |
| `test_call_llm_401_does_not_retry[asyncio]` | ✅ PASSED |
| `test_api_endpoints` (CORS, health, sample, analyze, 422, 503) | ✅ PASSED |
| `test_render_and_extract_pdf_roundtrip` | ✅ PASSED |
| `test_extract_text_from_pdf_errors` | ✅ PASSED |
| `test_pdf_endpoints` (upload PDF, export PDF) | ✅ PASSED |
| `test_history_persistence_and_endpoints` (save, list, search, detail, delete, 404) | ✅ PASSED |

#### Tes Live End-to-End ke Google Gemini API (`gemini-2.5-flash`)
| Skenario | Hasil |
|---|---|
| `POST /api/analyze` → simpan ke DB | ✅ `200`, `project: CIT-30` |
| `GET /api/reports` → 2 entri tersimpan | ✅ `HISTORY_COUNT: 2` |
| `GET /api/reports/{id}` → detail + analisis | ✅ `sow: CIT-30-001`, `has_analysis: True` |
| `GET /api/reports?q=CIT` → pencarian | ✅ `SEARCH_COUNT: 2` |
| `DELETE /api/reports/{id}` | ✅ `deleted: True`, count turun jadi `1` |
| `GET /api/reports/{id}` setelah dihapus | ✅ `404` |

#### Build Frontend (`tsc -b && vite build`)
Perintah: `npm --prefix frontend run build`
Hasil: **Sukses** (`built in 2.51s`, 28 modules transformed).

---

## 2. Cara Menjalankan Secara Lokal

1. Terminal 1 (Backend di folder `backend/`):
   ```powershell
   .venv\Scripts\activate
   uvicorn main:app --reload --port 8000
   ```
   > Database `backend/data/reports.db` dibuat otomatis saat server pertama kali dijalankan.

2. Terminal 2 (Frontend di folder `frontend/`):
   ```powershell
   npm run dev
   ```

3. Buka `http://localhost:5173`, lalu coba:
   - **Muat Contoh** → **Analyze** → lihat hasil terstruktur.
   - **Upload PDF** untuk mengunggah laporan dalam format file.
   - **Ekspor PDF** untuk mengunduh hasil analisis.
   - **Riwayat Analisis** untuk melihat, memuat ulang, atau menghapus analisis sebelumnya.


