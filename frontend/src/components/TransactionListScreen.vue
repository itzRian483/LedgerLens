<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { ApiError } from '../api/imports'
import {
  listTransactions,
  type TransactionListItem,
} from '../api/transactions'

const PAGE_SIZE = 20

const props = withDefaults(
  defineProps<{
    refreshKey?: number
  }>(),
  {
    refreshKey: 0,
  },
)

const transactions = ref<TransactionListItem[]>([])
const total = ref(0)
const offset = ref(0)
const isLoading = ref(false)
const errorMessage = ref('')
let requestVersion = 0

const currentPage = computed(() => Math.floor(offset.value / PAGE_SIZE) + 1)
const totalPages = computed(() => Math.max(Math.ceil(total.value / PAGE_SIZE), 1))
const rangeStart = computed(() => (total.value === 0 ? 0 : offset.value + 1))
const rangeEnd = computed(() =>
  Math.min(offset.value + transactions.value.length, total.value),
)
const hasPrevious = computed(() => offset.value > 0 && !isLoading.value)
const hasNext = computed(
  () => offset.value + PAGE_SIZE < total.value && !isLoading.value,
)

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

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message
  }
  return 'Could not reach the transactions API. Check that the backend is running on port 8001.'
}

async function loadTransactions(): Promise<void> {
  const currentRequest = ++requestVersion
  isLoading.value = true
  errorMessage.value = ''

  try {
    const response = await listTransactions({
      limit: PAGE_SIZE,
      offset: offset.value,
    })

    if (currentRequest !== requestVersion) {
      return
    }

    if (response.items.length === 0 && offset.value > 0) {
      const lastPageOffset =
        response.total === 0
          ? 0
          : Math.floor((response.total - 1) / PAGE_SIZE) * PAGE_SIZE

      if (offset.value !== lastPageOffset) {
        offset.value = lastPageOffset
        await loadTransactions()
        return
      }
    }

    transactions.value = response.items
    total.value = response.total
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

function previousPage(): void {
  if (offset.value === 0 || isLoading.value) {
    return
  }
  offset.value = Math.max(offset.value - PAGE_SIZE, 0)
  void loadTransactions()
}

function nextPage(): void {
  if (isLoading.value || offset.value + PAGE_SIZE >= total.value) {
    return
  }
  offset.value += PAGE_SIZE
  void loadTransactions()
}

watch(
  () => props.refreshKey,
  () => {
    offset.value = 0
    void loadTransactions()
  },
)

onMounted(() => {
  void loadTransactions()
})
</script>

<template>
  <section class="transactions-screen" aria-label="Saved transactions">
    <div class="card">
      <div class="section-head">
        <div>
          <h2>Saved transactions</h2>
          <p class="hint">Confirmed imports from the database, newest first.</p>
        </div>
        <span v-if="!isLoading && !errorMessage" class="count">
          {{ total }} total
        </span>
      </div>

      <div v-if="errorMessage" class="alert" role="alert">
        <span>{{ errorMessage }}</span>
        <button
          type="button"
          class="secondary"
          :disabled="isLoading"
          @click="loadTransactions"
        >
          Retry
        </button>
      </div>

      <p v-else-if="isLoading" class="state" role="status">
        Loading saved transactions…
      </p>

      <p v-else-if="transactions.length === 0" class="empty">
        No saved transactions yet. Confirm an import above to see transactions here.
      </p>

      <template v-else>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Date</th>
                <th scope="col">Description</th>
                <th scope="col">Reference</th>
                <th scope="col">Source</th>
                <th scope="col" class="amount">Amount</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="transaction in transactions" :key="transaction.id">
                <td class="nowrap">{{ transaction.transaction_date }}</td>
                <td>{{ transaction.description }}</td>
                <td>{{ transaction.reference ?? '—' }}</td>
                <td>
                  <span class="batch-name">{{ transaction.batch_filename }}</span>
                  <span class="batch-id">· Batch #{{ transaction.batch_id }}</span>
                </td>
                <td
                  class="amount nowrap"
                  :class="amountClass(transaction.amount_cents)"
                >
                  {{ formatSignedAmount(transaction.amount_cents, transaction.currency) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="pagination">
          <span>Showing {{ rangeStart }}–{{ rangeEnd }} of {{ total }}</span>
          <div class="pager">
            <button
              type="button"
              class="secondary"
              :disabled="!hasPrevious"
              @click="previousPage"
            >
              Previous
            </button>
            <span>Page {{ currentPage }} of {{ totalPages }}</span>
            <button
              type="button"
              class="secondary"
              :disabled="!hasNext"
              @click="nextPage"
            >
              Next
            </button>
          </div>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.transactions-screen {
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
  margin-bottom: 1rem;
}

h2 {
  margin: 0 0 0.25rem;
  font-size: 1.25rem;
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

.state,
.empty {
  margin: 0;
  padding: 1rem;
  border-radius: 8px;
  background: #f8fafc;
  color: #475569;
  text-align: center;
}

.alert {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  border: 1px solid #fca5a5;
  background: #fef2f2;
  color: #991b1b;
}

.table-wrap {
  overflow-x: auto;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9rem;
}

th,
td {
  text-align: left;
  padding: 0.5rem 0.6rem;
  border-bottom: 1px solid #e2e8f0;
  vertical-align: top;
}

th {
  font-size: 0.75rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #64748b;
}

th.amount,
td.amount {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

td.amount {
  font-weight: 600;
}

td.amount.positive {
  color: #166534;
}

td.amount.negative {
  color: #b91c1c;
}

td.amount.zero {
  color: #475569;
}

.nowrap {
  white-space: nowrap;
}

.batch-name {
  display: block;
  overflow-wrap: anywhere;
}

.batch-id {
  display: block;
  margin-top: 0.1rem;
  font-size: 0.75rem;
  color: #64748b;
}

.pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
  margin-top: 1rem;
  font-size: 0.9rem;
  color: #475569;
}

.pager {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

button {
  font: inherit;
  font-weight: 600;
  border-radius: 8px;
  padding: 0.4rem 0.75rem;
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
</style>
