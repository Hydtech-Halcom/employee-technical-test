export interface CompletedTask {
  task: string
  quantity: number | null
}

export interface ReportAnalysis {
  project: string | null
  sow: string | null
  total_devices: number | null
  completed: CompletedTask[]
  in_progress: string[]
  pending: string[]
  blockers: string[]
  recommendations: string[]
}

export interface HealthResponse {
  status: string
  llm_configured: boolean
  llm_model: string
}

export interface PDFAnalyzeResponse {
  filename: string
  extracted_text: string
  analysis: ReportAnalysis
}

export interface StoredReportSummary {
  id: number
  source_type: string
  source_filename: string | null
  project: string | null
  sow: string | null
  total_devices: number | null
  completed_count: number
  blockers_count: number
  created_at: string
}

export interface StoredReport extends StoredReportSummary {
  report_text: string
  analysis: ReportAnalysis
}
