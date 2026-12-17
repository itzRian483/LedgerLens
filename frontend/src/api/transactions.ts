import { ApiError } from './imports'

export interface TransactionListItem {
  id: number
  batch_id: number
  batch_filename: string
  row_number: number
  transaction_date: string
  description: string
  amount_cents: number
  currency: string
  reference: string | null
  created_at: string
}

export interface TransactionListResponse {
  items: TransactionListItem[]
  total: number
  limit: number
  offset: number
}

export interface TransactionListParams {
  limit?: number
  offset?: number
}

export async function listTransactions(
  params: TransactionListParams = {},
): Promise<TransactionListResponse> {
  const search = new URLSearchParams()
  if (params.limit !== undefined) {
    search.set('limit', String(params.limit))
  }
  if (params.offset !== undefined) {
    search.set('offset', String(params.offset))
  }

  const query = search.toString()
  const response = await fetch(`/api/transactions${query ? `?${query}` : ''}`)
  const payload: unknown = await response.json().catch(() => null)

  if (!response.ok) {
    const detail =
      typeof payload === 'object' && payload !== null && 'detail' in payload
        ? (payload as { detail: unknown }).detail
        : payload
    throw new ApiError(response.status, detail)
  }

  return payload as TransactionListResponse
}
