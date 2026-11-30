import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import {
  analyzePdfReport,
  analyzeReport,
  deleteReport,
  exportAnalysisPdf,
  fetchHealth,
  fetchReportDetail,
  fetchReports,
  fetchSampleReport,
} from './api'
import './styles.css'
import type { HealthResponse, ReportAnalysis, StoredReportSummary } from './types'

const FALLBACK_SAMPLE_REPORT = `Project: CIT-30
SOW: CIT-30-001

Pada tanggal 28 November teknisi melakukan
instalasi perangkat access point sebanyak
5 unit. Dari 5 unit tersebut, 4 unit berhasil
dikonfigurasi dan dapat terhubung ke jaringan.

Satu perangkat masih mengalami masalah
koneksi karena konfigurasi VLAN belum sesuai.

Pengujian koneksi akhir belum dilakukan
karena menunggu akses dari tim network.

Dokumentasi instalasi untuk 4 perangkat
yang berhasil sudah selesai dibuat.`

function formatTimestamp(isoString: string): string {
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return isoString
  return date.toLocaleString('id-ID', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function App() {
  const [reportText, setReportText] = useState('')
  const [analysis, setAnalysis] = useState<ReportAnalysis | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingSample, setLoadingSample] = useState(false)
  const [exportingPdf, setExportingPdf] = useState(false)
  const [uploadedFilename, setUploadedFilename] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [showRawJson, setShowRawJson] = useState(false)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [healthError, setHealthError] = useState(false)

  const [history, setHistory] = useState<StoredReportSummary[]>([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historySearch, setHistorySearch] = useState('')
  const [selectedReportId, setSelectedReportId] = useState<number | null>(null)

  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const loadHistory = useCallback(async (query?: string) => {
    setHistoryLoading(true)
    try {
      const items = await fetchReports(query)
      setHistory(items)
    } catch {
      // Abaikan jika backend belum aktif saat awal dibuka
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    fetchHealth()
      .then((data) => {
        if (active) {
          setHealth(data)
          setHealthError(false)
        }
      })
      .catch(() => {
        if (active) setHealthError(true)
      })
    loadHistory()
    return () => {
      active = false
    }
  }, [loadHistory])

  async function handleLoadSample() {
    setLoadingSample(true)
    setError(null)
    setUploadedFilename(null)
    setSelectedReportId(null)
    try {
      const sample = await fetchSampleReport()
      setReportText(sample)
    } catch {
      setReportText(FALLBACK_SAMPLE_REPORT)
    } finally {
      setLoadingSample(false)
    }
  }

  async function handleAnalyze() {
    const trimmed = reportText.trim()
    if (trimmed.length < 10) {
      setError('Masukkan teks laporan minimal 10 karakter sebelum menganalisis.')
      return
    }

    setLoading(true)
    setError(null)
    setSelectedReportId(null)
    try {
      const result = await analyzeReport(trimmed)
      setAnalysis(result)
      await loadHistory(historySearch)
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Terjadi kesalahan saat menganalisis laporan.'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  async function handlePdfUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return

    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('Hanya file berformat .pdf yang didukung.')
      return
    }

    setLoading(true)
    setError(null)
    setUploadedFilename(file.name)
    setSelectedReportId(null)
    try {
      const response = await analyzePdfReport(file)
      setReportText(response.extracted_text)
      setAnalysis(response.analysis)
      await loadHistory(historySearch)
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Terjadi kesalahan saat memproses file PDF.'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  async function handleExportPdf() {
    if (!analysis) return
    setExportingPdf(true)
    setError(null)
    try {
      const { blob, filename } = await exportAnalysisPdf(analysis)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Terjadi kesalahan saat mengekspor PDF.'
      setError(message)
    } finally {
      setExportingPdf(false)
    }
  }

  async function handleSelectHistory(reportId: number) {
    setError(null)
    try {
      const detail = await fetchReportDetail(reportId)
      setSelectedReportId(detail.id)
      setReportText(detail.report_text)
      setUploadedFilename(detail.source_filename)
      setAnalysis(detail.analysis)
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Gagal memuat detail riwayat analisis.'
      setError(message)
    }
  }

  async function handleDeleteHistory(reportId: number) {
    setError(null)
    try {
      await deleteReport(reportId)
      setHistory((prev) => prev.filter((item) => item.id !== reportId))
      if (selectedReportId === reportId) {
        setSelectedReportId(null)
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Gagal menghapus riwayat analisis.'
      setError(message)
    }
  }

  function handleHistorySearchSubmit(event: FormEvent) {
    event.preventDefault()
    loadHistory(historySearch)
  }

  function handleReset() {
    setReportText('')
    setAnalysis(null)
    setError(null)
    setUploadedFilename(null)
    setSelectedReportId(null)
    setShowRawJson(false)
  }

  const statusClass = healthError
    ? 'offline'
    : health?.llm_configured
      ? 'ready'
      : 'warn'

  const statusText = healthError
    ? 'Backend belum terhubung'
    : health
      ? health.llm_configured
        ? `Siap (${health.llm_model})`
        : `LLM_API_KEY belum diisi (${health.llm_model})`
      : 'Mengecek status backend...'

  return (
    <div className="page">
      <header className="header">
        <div>
          <h1>Field Report Analyzer</h1>
          <p className="subtitle">
            Analisis otomatis laporan pekerjaan teknisi lapangan menjadi data terstruktur.
          </p>
        </div>
        <div className={`status-pill ${statusClass}`} role="status">
          <span className="status-dot" aria-hidden="true" />
          <span>{statusText}</span>
        </div>
      </header>

      <main className="layout">
        <div className="left-column">
          <section className="card" aria-label="Input Laporan">
            <div className="panel-header">
              <h2>Laporan Teknisi</h2>
              <span className="char-count">{reportText.trim().length} karakter</span>
            </div>

            <div className="pdf-upload-bar">
              <span className="pdf-upload-info">
                {uploadedFilename ? `File: ${uploadedFilename}` : 'Atau unggah laporan PDF (.pdf)'}
              </span>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,application/pdf"
                className="hidden-file-input"
                onChange={handlePdfUpload}
                disabled={loading}
              />
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => fileInputRef.current?.click()}
                disabled={loading}
              >
                Upload PDF
              </button>
            </div>

            <textarea
              className="report-textarea"
              placeholder="Tempel atau ketik laporan pekerjaan teknisi di sini..."
              value={reportText}
              onChange={(e) => setReportText(e.target.value)}
              disabled={loading}
            />

            <div className="actions">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleLoadSample}
                disabled={loading || loadingSample}
              >
                {loadingSample ? 'Memuat...' : 'Muat Contoh'}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleReset}
                disabled={loading || (!reportText && !analysis && !error)}
              >
                Reset
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleAnalyze}
                disabled={loading || reportText.trim().length < 10}
              >
                {loading ? 'Menganalisis...' : 'Analyze'}
              </button>
            </div>

            {error && (
              <div className="error-box" role="alert">
                <strong>Gagal memproses:</strong> {error}
              </div>
            )}
          </section>

          <section className="card" aria-label="Riwayat Analisis">
            <div className="panel-header">
              <h2>Riwayat Analisis</h2>
              <span className="count-badge">{history.length}</span>
            </div>

            <form className="history-search-row" onSubmit={handleHistorySearchSubmit}>
              <input
                type="search"
                className="history-search-input"
                placeholder="Cari project, SOW, atau kata kunci..."
                value={historySearch}
                onChange={(e) => setHistorySearch(e.target.value)}
              />
              <button type="submit" className="btn btn-secondary" disabled={historyLoading}>
                {historyLoading ? '...' : 'Cari'}
              </button>
            </form>

            {history.length === 0 ? (
              <p className="empty-category">
                {historyLoading
                  ? 'Memuat riwayat...'
                  : 'Belum ada riwayat analisis tersimpan.'}
              </p>
            ) : (
              <div className="history-list">
                {history.map((item) => {
                  const title =
                    [item.project, item.sow].filter(Boolean).join(' • ') ||
                    item.source_filename ||
                    `Laporan #${item.id}`
                  return (
                    <div
                      key={item.id}
                      className={`history-item ${selectedReportId === item.id ? 'active' : ''}`}
                      onClick={() => handleSelectHistory(item.id)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          handleSelectHistory(item.id)
                        }
                      }}
                    >
                      <div className="history-item-top">
                        <span className="history-title">{title}</span>
                        <div className="history-badges">
                          <span className={`source-badge ${item.source_type === 'pdf' ? 'pdf' : ''}`}>
                            {item.source_type}
                          </span>
                          <button
                            type="button"
                            className="btn-delete-mini"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleDeleteHistory(item.id)
                            }}
                          >
                            Hapus
                          </button>
                        </div>
                      </div>
                      <div className="history-meta">
                        <span>
                          Selesai: {item.completed_count} • Kendala: {item.blockers_count}
                        </span>
                        <span>{formatTimestamp(item.created_at)}</span>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </section>
        </div>

        <section className="card" aria-label="Hasil Analisis">
          <div className="panel-header">
            <h2>Hasil Analisis Terstruktur</h2>
            {analysis && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleExportPdf}
                disabled={exportingPdf}
              >
                {exportingPdf ? 'Menyiapkan PDF...' : 'Ekspor PDF'}
              </button>
            )}
          </div>

          {!analysis ? (
            <div className="empty-state">
              <h3>Belum ada hasil analisis</h3>
              <p>
                Masukkan laporan teknisi di sebelah kiri, klik <strong>Upload PDF</strong>, pilih
                dari <strong>Riwayat Analisis</strong>, atau klik <strong>Muat Contoh</strong>.
              </p>
            </div>
          ) : (
            <div>
              <div className="meta-grid">
                <div className="meta-card">
                  <span className="meta-label">Project</span>
                  <span className="meta-value">{analysis.project ?? '-'}</span>
                </div>
                <div className="meta-card">
                  <span className="meta-label">SOW</span>
                  <span className="meta-value">{analysis.sow ?? '-'}</span>
                </div>
                <div className="meta-card">
                  <span className="meta-label">Total Perangkat</span>
                  <span className="meta-value">
                    {analysis.total_devices !== null ? `${analysis.total_devices} unit` : '-'}
                  </span>
                </div>
              </div>

              <div className="categories-grid">
                <div className="category-card completed">
                  <div className="category-header">
                    <h3 className="category-title">Pekerjaan Selesai</h3>
                    <span className="count-badge">{analysis.completed.length}</span>
                  </div>
                  {analysis.completed.length === 0 ? (
                    <p className="empty-category">Tidak ada pekerjaan selesai yang tercatat.</p>
                  ) : (
                    <ul className="category-list">
                      {analysis.completed.map((item, idx) => (
                        <li key={`${item.task}-${idx}`}>
                          <div className="task-row">
                            <span>{item.task}</span>
                            {item.quantity !== null && (
                              <span className="qty-badge">{item.quantity} unit</span>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <CategoryListCard
                  title="Sedang Berjalan"
                  variant="in-progress"
                  items={analysis.in_progress}
                  emptyText="Tidak ada pekerjaan yang sedang berjalan."
                />

                <CategoryListCard
                  title="Belum Dikerjakan"
                  variant="pending"
                  items={analysis.pending}
                  emptyText="Tidak ada pekerjaan tertunda."
                />

                <CategoryListCard
                  title="Kendala / Blockers"
                  variant="blockers"
                  items={analysis.blockers}
                  emptyText="Tidak ada kendala yang dilaporkan."
                />

                <CategoryListCard
                  title="Rekomendasi Tindak Lanjut"
                  variant="recommendations"
                  items={analysis.recommendations}
                  emptyText="Tidak ada rekomendasi tambahan."
                />
              </div>

              <div className="raw-json-wrap">
                <div className="result-footer-actions">
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => setShowRawJson((prev) => !prev)}
                  >
                    {showRawJson ? 'Sembunyikan Raw JSON' : 'Lihat Raw JSON'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={handleExportPdf}
                    disabled={exportingPdf}
                  >
                    {exportingPdf ? 'Menyiapkan PDF...' : 'Ekspor PDF'}
                  </button>
                </div>
                {showRawJson && (
                  <pre className="raw-json">{JSON.stringify(analysis, null, 2)}</pre>
                )}
              </div>
            </div>
          )}
        </section>
      </main>
    </div>
  )
}

interface CategoryListCardProps {
  title: string
  variant: 'in-progress' | 'pending' | 'blockers' | 'recommendations'
  items: string[]
  emptyText: string
}

function CategoryListCard({ title, variant, items, emptyText }: CategoryListCardProps) {
  return (
    <div className={`category-card ${variant}`}>
      <div className="category-header">
        <h3 className="category-title">{title}</h3>
        <span className="count-badge">{items.length}</span>
      </div>
      {items.length === 0 ? (
        <p className="empty-category">{emptyText}</p>
      ) : (
        <ul className="category-list">
          {items.map((item, idx) => (
            <li key={`${variant}-${idx}`}>{item}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
