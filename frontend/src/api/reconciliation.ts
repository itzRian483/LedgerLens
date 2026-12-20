import { ApiError } from './imports'

export type MatchMethod = 'reference' | 'fallback'

export interface ReconciliationExpectedPayment {
  id: number
  expected_date: string
  description: string
  amount_cents: number
  currency: string
  reference: string | null
}

export interface ReconciliationTransaction {
  id: number
  transaction_date: string
  description: string
  amount_cents: number
  currency: string
  reference: string | null
}

export interface ReconciliationMatchedItem {
  expected_payment: ReconciliationExpectedPayment
  transaction: ReconciliationTransaction
  match_method: MatchMethod
  difference_cents: number
}

export interface ReconciliationDiscrepancyItem {
  expected_payment: ReconciliationExpectedPayment
  transaction: ReconciliationTransaction
  match_method: MatchMethod
  difference_cents: number
}

export interface ReconciliationAmbiguousItem {
  expected_payment: ReconciliationExpectedPayment
  reason: string
  candidates: ReconciliationTransaction[]
}

export interface ReconciliationSummary {
  expected_payment_count: number
  matched_count: number
  discrepancy_count: number
  missing_count: number
  ambiguous_count: number
  unmatched_transaction_count: number
}

export interface ReconciliationResponse {
  summary: ReconciliationSummary
  matched: ReconciliationMatchedItem[]
  amount_discrepancies: ReconciliationDiscrepancyItem[]
  missing: ReconciliationExpectedPayment[]
  ambiguous: ReconciliationAmbiguousItem[]
  unmatched_transactions: ReconciliationTransaction[]
}

export async function getReconciliation(): Promise<ReconciliationResponse> {
  const response = await fetch('/api/reconciliation')
  const payload: unknown = await response.json().catch(() => null)

  if (!response.ok) {
    const detail =
      typeof payload === 'object' && payload !== null && 'detail' in payload
        ? (payload as { detail: unknown }).detail
        : payload
    throw new ApiError(response.status, detail)
  }

  return payload as ReconciliationResponse
}
