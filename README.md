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
