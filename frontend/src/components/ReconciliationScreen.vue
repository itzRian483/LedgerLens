<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { ApiError } from '../api/imports'
import {
  getReconciliation,
  type ReconciliationResponse,
} from '../api/reconciliation'

const props = withDefaults(
  defineProps<{
    refreshKey?: number
  }>(),
  {
    refreshKey: 0,
  },
)

const result = ref<ReconciliationResponse | null>(null)
const isLoading = ref(false)
const errorMessage = ref('')
let requestVersion = 0

const isEmptyDatabase = computed(() => {
  if (!result.value) {
    return false
  }
  return (
    result.value.summary.expected_payment_count === 0 &&
    result.value.summary.unmatched_transaction_count === 0
  )
})

function formatAmount(cents: number, currency: string): string {
  const sign = cents < 0 ? '-' : ''
  const absolute = Math.abs(cents)
  const whole = Math.floor(absolute / 100)
  const fraction = String(absolute % 100).padStart(2, '0')
  return `${sign}${whole}.${fraction} ${currency}`
}

function formatSignedAmount(cents: number, currency: string): string {
  const sign = cents > 0 ? '+' : cents < 0 ? '-' : ''
  const absolute = Math.abs(cents)
  const whole = Math.floor(absolute / 100)
  const fraction = String(absolute % 100).padStart(2, '0')
  return `${sign}${whole}.${fraction} ${currency}`
}

function amountClass(cents: number): string {
  if (cents > 0) {
    return 'positive'
  }
  if (cents < 0) {
    return 'negative'
  }
  return 'zero'
}

function matchMethodLabel(method: string): string {
  if (method === 'reference') {
    return 'Reference match'
  }
  if (method === 'fallback') {
    return 'Fallback match'
  }
  return method
}

function ambiguousReasonLabel(reason: string): string {
  if (reason === 'multiple_matching_transactions') {
    return 'Multiple actual transactions could match this expected payment.'
  }
  if (reason === 'transaction_claimed_by_multiple_expected_payments') {
    return 'The candidate actual transaction is also claimed by another expected payment.'
  }
  return reason
}

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message
  }
  return 'Could not reach the reconciliation API. Check that the backend is running on port 8001.'
}

async function loadReconciliation(): Promise<void> {
  const currentRequest = ++requestVersion
  isLoading.value = true
  errorMessage.value = ''

  try {
    const response = await getReconciliation()
    if (currentRequest !== requestVersion) {
      return
    }
    result.value = response
  } catch (error) {
    if (currentRequest !== requestVersion) {
      return
    }
    errorMessage.value = describeError(error)
  } finally {
    if (currentRequest === requestVersion) {
      isLoading.value = false
    }
  }
}

watch(
  () => props.refreshKey,
  () => {
    void loadReconciliation()
  },
)

onMounted(() => {
  void loadReconciliation()
})
</script>

<template>
  <section
    class="reconciliation-screen"
    aria-label="Payment reconciliation"
    :aria-busy="isLoading"
  >
    <div class="card">
      <div class="section-head">
        <div>
          <span class="eyebrow">Read-only snapshot</span>
          <h2>Payment reconciliation</h2>
          <p class="hint">
            Expected incoming payments compared with saved actual transactions.
            Results are calculated by the backend on each refresh.
          </p>
        </div>
        <button
          type="button"
          class="secondary"
          :disabled="isLoading"
          @click="loadReconciliation"
        >
          {{ isLoading ? 'Refreshing…' : 'Refresh' }}
        </button>
      </div>

      <div v-if="errorMessage" class="alert" role="alert">
        <div>
          <p class="alert-title">{{ errorMessage }}</p>
          <p v-if="result" class="alert-note">
            Showing the last loaded results.
          </p>
        </div>
        <button
          type="button"
          class="secondary"
          :disabled="isLoading"
          @click="loadReconciliation"
        >
          Retry
        </button>
      </div>

      <p v-if="isLoading && !result" class="state" role="status">
        Loading reconciliation results…
      </p>

      <template v-if="result">
        <dl class="summary-grid" aria-label="Reconciliation summary">
          <div>
            <dt>Matched</dt>
            <dd>{{ result.summary.matched_count }}</dd>
          </div>
          <div>
            <dt>Amount discrepancies</dt>
            <dd>{{ result.summary.discrepancy_count }}</dd>
          </div>
          <div>
            <dt>Missing expected</dt>
            <dd>{{ result.summary.missing_count }}</dd>
          </div>
          <div>
            <dt>Ambiguous matches</dt>
            <dd>{{ result.summary.ambiguous_count }}</dd>
          </div>
          <div>
            <dt>Unmatched transactions</dt>
            <dd>{{ result.summary.unmatched_transaction_count }}</dd>
          </div>
        </dl>

        <p class="summary-context">
          {{ result.summary.expected_payment_count }} expected
          {{
            result.summary.expected_payment_count === 1
              ? 'payment'
              : 'payments'
          }}
          evaluated.
        </p>

        <div class="rules">
          <h3>How matching works</h3>
          <ul>
            <li>
              <strong>Reference match:</strong> same non-empty reference and
              same currency.
            </li>
            <li>
              <strong>Fallback match:</strong> same currency, exact same
              amount, within 7 days, and at least one side has no reference.
            </li>
            <li>Ambiguous matches are never counted as matched.</li>
          </ul>
        </div>

        <p v-if="isEmptyDatabase" class="empty">
          Nothing to reconcile yet. Add an expected payment or import
          transactions above, then refresh.
        </p>
      </template>
    </div>

    <template v-if="result && !isEmptyDatabase">
      <section
        class="card"
        aria-labelledby="reconciliation-matched-heading"
      >
        <div class="section-head">
          <div>
            <h3 id="reconciliation-matched-heading">Matched payments</h3>
            <p class="hint">
              Unique matches where the expected and actual amounts agree.
            </p>
          </div>
          <span class="count">{{ result.summary.matched_count }}</span>
        </div>

        <p v-if="result.matched.length === 0" class="category-empty">
          No matched payments.
        </p>
        <div v-else class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Expected payment</th>
                <th scope="col">Actual transaction</th>
                <th scope="col" class="amount">Amount</th>
                <th scope="col">Match method</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in result.matched"
                :key="`${item.expected_payment.id}-${item.transaction.id}`"
              >
                <td>
                  <span class="cell-title">
                    {{ item.expected_payment.description }}
                  </span>
                  <span class="cell-meta">
                    {{ item.expected_payment.expected_date }} · Ref:
                    {{ item.expected_payment.reference ?? '—' }}
                  </span>
                </td>
                <td>
                  <span class="cell-title">
                    {{ item.transaction.description }}
                  </span>
                  <span class="cell-meta">
                    {{ item.transaction.transaction_date }} · Ref:
                    {{ item.transaction.reference ?? '—' }}
                  </span>
                </td>
                <td class="amount nowrap">
                  {{
                    formatAmount(
                      item.expected_payment.amount_cents,
                      item.expected_payment.currency,
                    )
                  }}
                </td>
                <td class="nowrap">
                  {{ matchMethodLabel(item.match_method) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section
        class="card"
        aria-labelledby="reconciliation-discrepancies-heading"
      >
        <div class="section-head">
          <div>
            <h3 id="reconciliation-discrepancies-heading">
              Amount discrepancies
            </h3>
            <p class="hint">
              Reference-linked matches where the actual amount differs from
              the expected amount. Difference = actual amount − expected
              amount: positive means the actual payment was higher, negative
              means lower.
            </p>
          </div>
          <span class="count">{{ result.summary.discrepancy_count }}</span>
        </div>

        <p
          v-if="result.amount_discrepancies.length === 0"
          class="category-empty"
        >
          No amount discrepancies.
        </p>
        <div v-else class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Expected payment</th>
                <th scope="col">Actual transaction</th>
                <th scope="col" class="amount">Expected</th>
                <th scope="col" class="amount">Actual</th>
                <th scope="col" class="amount">Difference</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in result.amount_discrepancies"
                :key="`${item.expected_payment.id}-${item.transaction.id}`"
              >
                <td>
                  <span class="cell-title">
                    {{ item.expected_payment.description }}
                  </span>
                  <span class="cell-meta">
                    {{ item.expected_payment.expected_date }} · Ref:
                    {{ item.expected_payment.reference ?? '—' }}
                  </span>
                </td>
                <td>
                  <span class="cell-title">
                    {{ item.transaction.description }}
                  </span>
                  <span class="cell-meta">
                    {{ item.transaction.transaction_date }} · Ref:
                    {{ item.transaction.reference ?? '—' }}
                  </span>
                </td>
                <td class="amount nowrap">
                  {{
                    formatAmount(
                      item.expected_payment.amount_cents,
                      item.expected_payment.currency,
                    )
                  }}
                </td>
                <td class="amount nowrap">
                  {{
                    formatAmount(
                      item.transaction.amount_cents,
                      item.transaction.currency,
                    )
                  }}
                </td>
                <td
                  class="amount nowrap"
                  :class="amountClass(item.difference_cents)"
                >
                  {{
                    formatSignedAmount(
                      item.difference_cents,
                      item.transaction.currency,
                    )
                  }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section
        class="card"
        aria-labelledby="reconciliation-missing-heading"
      >
        <div class="section-head">
          <div>
            <h3 id="reconciliation-missing-heading">
              Missing expected payments
            </h3>
            <p class="hint">
              Expected payments with no matching actual transaction.
            </p>
          </div>
          <span class="count">{{ result.summary.missing_count }}</span>
        </div>

        <p v-if="result.missing.length === 0" class="category-empty">
          No missing expected payments.
        </p>
        <div v-else class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Expected date</th>
                <th scope="col">Description</th>
                <th scope="col">Reference</th>
                <th scope="col" class="amount">Amount</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in result.missing" :key="item.id">
                <td class="nowrap">{{ item.expected_date }}</td>
                <td>{{ item.description }}</td>
                <td>{{ item.reference ?? '—' }}</td>
                <td class="amount nowrap">
                  {{ formatAmount(item.amount_cents, item.currency) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section
        class="card"
        aria-labelledby="reconciliation-ambiguous-heading"
      >
        <div class="section-head">
          <div>
            <h3 id="reconciliation-ambiguous-heading">Ambiguous matches</h3>
            <p class="hint">
              Expected payments that could not be matched to one actual
              transaction. Ambiguous items are never counted as matched.
            </p>
          </div>
          <span class="count">{{ result.summary.ambiguous_count }}</span>
        </div>

        <p v-if="result.ambiguous.length === 0" class="category-empty">
          No ambiguous matches.
        </p>
        <div v-else class="ambiguous-list">
          <article
            v-for="item in result.ambiguous"
            :key="item.expected_payment.id"
            class="ambiguous-item"
          >
            <div class="ambiguous-head">
              <div>
                <h4>{{ item.expected_payment.description }}</h4>
                <p class="cell-meta">
                  Expected {{ item.expected_payment.expected_date }} · Ref:
                  {{ item.expected_payment.reference ?? '—' }}
                </p>
              </div>
              <span class="amount nowrap">
                {{
                  formatAmount(
                    item.expected_payment.amount_cents,
                    item.expected_payment.currency,
                  )
                }}
              </span>
            </div>

            <p class="reason">{{ ambiguousReasonLabel(item.reason) }}</p>

            <h5>Candidate transactions</h5>
            <p v-if="item.candidates.length === 0" class="category-empty">
              No candidate transactions were returned.
            </p>
            <div v-else class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Date</th>
                    <th scope="col">Description</th>
                    <th scope="col">Reference</th>
                    <th scope="col" class="amount">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="candidate in item.candidates"
                    :key="candidate.id"
                  >
                    <td class="nowrap">{{ candidate.transaction_date }}</td>
                    <td>{{ candidate.description }}</td>
                    <td>{{ candidate.reference ?? '—' }}</td>
                    <td class="amount nowrap">
                      {{ formatAmount(candidate.amount_cents, candidate.currency) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </article>
        </div>
      </section>

      <section
        class="card"
        aria-labelledby="reconciliation-unmatched-heading"
      >
        <div class="section-head">
          <div>
            <h3 id="reconciliation-unmatched-heading">
              Unmatched actual transactions
            </h3>
            <p class="hint">
              Actual transactions not assigned to any expected payment.
              Negative and zero amounts remain unmatched for review.
            </p>
          </div>
          <span class="count">
            {{ result.summary.unmatched_transaction_count }}
          </span>
        </div>

        <p v-if="result.unmatched_transactions.length === 0" class="category-empty">
          No unmatched actual transactions.
        </p>
        <div v-else class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Date</th>
                <th scope="col">Description</th>
                <th scope="col">Reference</th>
                <th scope="col" class="amount">Amount</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in result.unmatched_transactions"
                :key="item.id"
              >
                <td class="nowrap">{{ item.transaction_date }}</td>
                <td>{{ item.description }}</td>
                <td>{{ item.reference ?? '—' }}</td>
                <td
                  class="amount nowrap"
                  :class="amountClass(item.amount_cents)"
                >
                  {{ formatSignedAmount(item.amount_cents, item.currency) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.reconciliation-screen {
  display: grid;
  gap: 1.25rem;
  margin-top: 1.5rem;
}

.card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 1.5rem;
}

.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  margin-bottom: 0.75rem;
}

.eyebrow {
  display: inline-block;
  margin-bottom: 0.25rem;
  font-size: 0.72rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #1e40af;
}

h2 {
  margin: 0 0 0.35rem;
  font-size: 1.25rem;
}

h3 {
  margin: 0 0 0.25rem;
  font-size: 1.05rem;
}

h4 {
  margin: 0;
  font-size: 0.95rem;
}

h5 {
  margin: 0.75rem 0 0.4rem;
  font-size: 0.78rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #64748b;
}

.hint {
  margin: 0;
  color: #475569;
  font-size: 0.9rem;
}

.count {
  display: inline-block;
  font-size: 0.8rem;
  font-weight: 600;
  color: #1e40af;
  background: #dbeafe;
  border-radius: 999px;
  padding: 0.2rem 0.6rem;
  white-space: nowrap;
}

button {
  font: inherit;
  font-weight: 600;
  border-radius: 8px;
  padding: 0.45rem 0.85rem;
  cursor: pointer;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #1e293b;
}

button:not(:disabled):hover {
  background: #f1f5f9;
}

button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.state,
.empty,
.category-empty {
  margin: 0;
  padding: 0.9rem 1rem;
  border-radius: 8px;
  background: #f8fafc;
  color: #475569;
  font-size: 0.9rem;
  text-align: center;
}

.empty {
  margin-top: 1rem;
}

.alert {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  margin-top: 0.75rem;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  border: 1px solid #fca5a5;
  background: #fef2f2;
  color: #991b1b;
}

.alert-title {
  margin: 0;
  font-weight: 600;
}

.alert-note {
  margin: 0.25rem 0 0;
  font-size: 0.85rem;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 0.75rem;
  margin: 1rem 0 0.5rem;
}

.summary-grid div {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 0.65rem 0.75rem;
  background: #f8fafc;
}

.summary-grid dt {
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #64748b;
}

.summary-grid dd {
  margin: 0.2rem 0 0;
  font-size: 1.35rem;
  font-weight: 700;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}

.summary-context {
  margin: 0;
  font-size: 0.85rem;
  color: #64748b;
}

.rules {
  margin-top: 1rem;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.rules h3 {
  margin: 0 0 0.4rem;
  font-size: 0.95rem;
}

.rules ul {
  margin: 0;
  padding-left: 1.2rem;
  color: #475569;
  font-size: 0.9rem;
}

.rules li + li {
  margin-top: 0.25rem;
}

.table-wrap {
  overflow-x: auto;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9rem;
}

th,
td {
  text-align: left;
  padding: 0.55rem 0.65rem;
  border-bottom: 1px solid #e2e8f0;
  vertical-align: top;
}

tbody tr:last-child td {
  border-bottom: none;
}

th {
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #64748b;
  background: #f8fafc;
}

th.amount,
td.amount {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

td.amount {
  font-weight: 600;
}

.amount.positive {
  color: #166534;
}

.amount.negative {
  color: #b91c1c;
}

.amount.zero {
  color: #475569;
}

.nowrap {
  white-space: nowrap;
}

.cell-title {
  display: block;
  font-weight: 600;
  color: #0f172a;
  overflow-wrap: anywhere;
}

.cell-meta {
  display: block;
  margin-top: 0.15rem;
  font-size: 0.78rem;
  color: #64748b;
  overflow-wrap: anywhere;
}

.ambiguous-list {
  display: grid;
  gap: 0.75rem;
}

.ambiguous-item {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 0.9rem 1rem;
  background: #f8fafc;
}

.ambiguous-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.ambiguous-head .amount {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.reason {
  margin: 0.5rem 0 0;
  font-size: 0.9rem;
  color: #9a3412;
}

.ambiguous-item .table-wrap {
  background: #ffffff;
}
</style>
