import type {
  HealthResponse,
  PDFAnalyzeResponse,
  ReportAnalysis,
  StoredReport,
  StoredReportSummary,
} from './types'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown }
    if (typeof data.detail === 'string' && data.detail.trim()) {
      return data.detail
    }
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      const first = data.detail[0] as { msg?: string }
      if (first?.msg) return first.msg
    }
  } catch {
    // Abaikan jika respons error bukan JSON
  }
  return `Permintaan gagal dengan status HTTP ${response.status}`
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/health`)
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }
  return (await response.json()) as HealthResponse
}

export async function fetchSampleReport(): Promise<string> {
  const response = await fetch(`${API_BASE_URL}/api/sample`)
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }
  const data = (await response.json()) as { report_text: string }
  return data.report_text
}

export async function analyzeReport(reportText: string): Promise<ReportAnalysis> {
  const response = await fetch(`${API_BASE_URL}/api/analyze`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ report_text: reportText }),
  })

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }

  return (await response.json()) as ReportAnalysis
}

export async function analyzePdfReport(file: File): Promise<PDFAnalyzeResponse> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch(`${API_BASE_URL}/api/analyze-pdf`, {
    method: 'POST',
    body: formData,
  })

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }

  return (await response.json()) as PDFAnalyzeResponse
}

export async function exportAnalysisPdf(analysis: ReportAnalysis): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch(`${API_BASE_URL}/api/export-pdf`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(analysis),
  })

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }

  const disposition = response.headers.get('content-disposition') ?? ''
  const match = disposition.match(/filename="([^"]+)"/)
  const filename = match?.[1] ?? 'laporan-analisis.pdf'
  const blob = await response.blob()
  return { blob, filename }
}

export async function fetchReports(query?: string): Promise<StoredReportSummary[]> {
  const params = new URLSearchParams()
  if (query && query.trim()) {
    params.set('q', query.trim())
  }
  const suffix = params.toString() ? `?${params.toString()}` : ''
  const response = await fetch(`${API_BASE_URL}/api/reports${suffix}`)
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }
  return (await response.json()) as StoredReportSummary[]
}

export async function fetchReportDetail(reportId: number): Promise<StoredReport> {
  const response = await fetch(`${API_BASE_URL}/api/reports/${reportId}`)
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }
  return (await response.json()) as StoredReport
}

export async function deleteReport(reportId: number): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/reports/${reportId}`, {
    method: 'DELETE',
  })
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response))
  }
}
