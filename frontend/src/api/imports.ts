export interface ParsedRow {
  row_number: number
  transaction_date: string
  description: string
  amount_cents: number
  currency: string
  reference: string | null
}

export interface ValidationError {
  row_number: number | null
  field: string | null
  message: string
}

export interface CsvPreview {
  filename: string
  file_hash: string
  is_valid: boolean
  total_rows: number
  valid_row_count: number
  total_amount_cents: number
  currency: string | null
  valid_rows: ParsedRow[]
  errors: ValidationError[]
}

export interface ImportBatch {
  id: number
  filename: string
  file_hash: string
  source: string
  row_count: number
  total_amount_cents: number
  currency: string | null
  created_at: string
}

export interface ImportSummary {
  transaction_count: number
  total_amount_cents: number
  currency: string | null
}

export interface ImportConfirmation {
  batch: ImportBatch
  summary: ImportSummary
}

function extractMessage(detail: unknown, status: number): string {
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }

  if (typeof detail === 'object' && detail !== null) {
    const message = (detail as { message?: unknown }).message
    if (typeof message === 'string' && message.trim()) {
      return message
    }
  }

  return `The request failed with status ${status}.`
}

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, detail: unknown) {
    super(extractMessage(detail, status))
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

async function postCsv<T>(path: string, file: File): Promise<T> {
  const formData = new FormData()
  formData.append('file', file, file.name)

  const response = await fetch(path, {
    method: 'POST',
    body: formData,
  })

  const payload: unknown = await response.json().catch(() => null)

  if (!response.ok) {
    const detail =
      typeof payload === 'object' && payload !== null && 'detail' in payload
        ? (payload as { detail: unknown }).detail
        : payload
    throw new ApiError(response.status, detail)
  }

  return payload as T
}

export function previewImport(file: File): Promise<CsvPreview> {
  return postCsv<CsvPreview>('/api/imports/preview', file)
}

export function confirmImport(file: File): Promise<ImportConfirmation> {
  return postCsv<ImportConfirmation>('/api/imports/confirm', file)
}
