import { ApiError, type ValidationError } from './imports'

export interface ExpectedPayment {
  id: number
  expected_date: string
  description: string
  amount_cents: number
  currency: string
  reference: string | null
  created_at: string
}

export interface ExpectedPaymentListResponse {
  items: ExpectedPayment[]
  total: number
  limit: number
  offset: number
}

export interface ExpectedPaymentListParams {
  limit?: number
  offset?: number
}

export interface ExpectedPaymentCreateInput {
  expected_date: string
  description: string
  amount: string
  currency: string
  reference: string | null
}

export interface ExpectedPaymentImportResponse {
  imported_count: number
  items: ExpectedPayment[]
}

export interface ExpectedPaymentValidationDetail {
  message: string
  errors: ValidationError[]
  filename?: string
  total_rows?: number
  valid_row_count?: number
}

async function parseResponse<T>(response: Response): Promise<T> {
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

export async function listExpectedPayments(
  params: ExpectedPaymentListParams = {},
): Promise<ExpectedPaymentListResponse> {
  const search = new URLSearchParams()
  if (params.limit !== undefined) {
    search.set('limit', String(params.limit))
  }
  if (params.offset !== undefined) {
    search.set('offset', String(params.offset))
  }

  const query = search.toString()
  const response = await fetch(`/api/expected-payments${query ? `?${query}` : ''}`)
  return parseResponse<ExpectedPaymentListResponse>(response)
}

export async function createExpectedPayment(
  input: ExpectedPaymentCreateInput,
): Promise<ExpectedPayment> {
  const response = await fetch('/api/expected-payments', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      expected_date: input.expected_date,
      description: input.description,
      amount: input.amount,
      currency: input.currency,
      reference: input.reference,
    }),
  })
  return parseResponse<ExpectedPayment>(response)
}

export async function importExpectedPayments(
  file: File,
): Promise<ExpectedPaymentImportResponse> {
  const formData = new FormData()
  formData.append('file', file, file.name)

  const response = await fetch('/api/expected-payments/import', {
    method: 'POST',
    body: formData,
  })
  return parseResponse<ExpectedPaymentImportResponse>(response)
}
