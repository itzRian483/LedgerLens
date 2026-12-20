<script setup lang="ts">
import { computed, ref } from 'vue'

import { ApiError, type ValidationError } from '../api/imports'
import {
  createExpectedPayment,
  importExpectedPayments,
  type ExpectedPayment,
  type ExpectedPaymentImportResponse,
} from '../api/expectedPayments'

interface DisplayError {
  message: string
  errors: ValidationError[]
  filename?: string
  totalRows?: number
  validRowCount?: number
}

const emit = defineEmits<{
  saved: []
}>()

const currencies = ['USD', 'BDT']

const expectedDate = ref('')
const description = ref('')
const amount = ref('')
const currency = ref('USD')
const reference = ref('')
const isSaving = ref(false)
const savedPayment = ref<ExpectedPayment | null>(null)
const formError = ref<DisplayError | null>(null)

const csvFileInput = ref<HTMLInputElement | null>(null)
const selectedCsv = ref<File | null>(null)
const isImporting = ref(false)
const csvResult = ref<ExpectedPaymentImportResponse | null>(null)
const csvError = ref<DisplayError | null>(null)

const isBusy = computed(() => isSaving.value || isImporting.value)
const importedPreview = computed(() => csvResult.value?.items.slice(0, 50) ?? [])
const hiddenImportedCount = computed(() =>
  Math.max((csvResult.value?.items.length ?? 0) - 50, 0),
)

function formatAmount(cents: number, currencyCode: string): string {
  const sign = cents < 0 ? '-' : ''
  const absolute = Math.abs(cents)
  const whole = Math.floor(absolute / 100)
  const fraction = String(absolute % 100).padStart(2, '0')
  return `${sign}${whole}.${fraction} ${currencyCode}`
}

function formatCreatedAt(value: string): string {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString()
}

function errorLabel(error: ValidationError): string {
  if (error.row_number !== null) {
    return error.field
      ? `Row ${error.row_number} (${error.field})`
      : `Row ${error.row_number}`
  }
  if (!error.field) {
    return 'File'
  }
  const normalized = error.field.replaceAll('_', ' ')
  return normalized[0].toUpperCase() + normalized.slice(1)
}

function normalizeErrors(raw: unknown): ValidationError[] {
  if (!Array.isArray(raw)) {
    return []
  }

  const normalized: ValidationError[] = []
  for (const item of raw) {
    if (typeof item !== 'object' || item === null) {
      continue
    }

    const record = item as Record<string, unknown>
    if (typeof record.message === 'string') {
      normalized.push({
        row_number:
          typeof record.row_number === 'number' ? record.row_number : null,
        field: typeof record.field === 'string' ? record.field : null,
        message: record.message,
      })
      continue
    }

    if (Array.isArray(record.loc) && typeof record.msg === 'string') {
      const location = record.loc.filter((part) => part !== 'body')
      const fieldPart = location.length > 0 ? location[location.length - 1] : null
      normalized.push({
        row_number: null,
        field: fieldPart === null ? null : String(fieldPart),
        message: record.msg,
      })
    }
  }

  return normalized
}

function toDisplayError(error: unknown): DisplayError {
  if (error instanceof ApiError) {
    const detail = error.detail
    if (
      typeof detail === 'object' &&
      detail !== null &&
      !Array.isArray(detail)
    ) {
      const record = detail as Record<string, unknown>
      return {
        message:
          typeof record.message === 'string' && record.message.trim()
            ? record.message
            : error.message,
        errors: normalizeErrors(record.errors),
        filename:
          typeof record.filename === 'string' ? record.filename : undefined,
        totalRows:
          typeof record.total_rows === 'number' ? record.total_rows : undefined,
        validRowCount:
          typeof record.valid_row_count === 'number'
            ? record.valid_row_count
            : undefined,
      }
    }

    const errors = normalizeErrors(detail)
    return {
      message: errors.length
        ? 'The request could not be processed because some fields are invalid.'
        : error.message,
      errors,
    }
  }

  return {
    message:
      'Could not reach the expected payments API. Check that the backend is running on port 8001.',
    errors: [],
  }
}

function hasFormError(field: string): boolean {
  return formError.value?.errors.some((error) => error.field === field) ?? false
}

async function handleCreate(): Promise<void> {
  if (isBusy.value) {
    return
  }

  formError.value = null
  savedPayment.value = null

  const localErrors: ValidationError[] = []
  if (!expectedDate.value) {
    localErrors.push({
      row_number: null,
      field: 'expected_date',
      message: 'Expected date is required.',
    })
  }
  if (!description.value.trim()) {
    localErrors.push({
      row_number: null,
      field: 'description',
      message: 'Description is required.',
    })
  }
  if (!amount.value.trim()) {
    localErrors.push({
      row_number: null,
      field: 'amount',
      message: 'Amount is required.',
    })
  }
  if (!currency.value) {
    localErrors.push({
      row_number: null,
      field: 'currency',
      message: 'Currency is required.',
    })
  }

  if (localErrors.length > 0) {
    formError.value = {
      message: 'Please fix the highlighted fields.',
      errors: localErrors,
    }
    return
  }

  isSaving.value = true
  try {
    const created = await createExpectedPayment({
      expected_date: expectedDate.value,
      description: description.value,
      amount: amount.value,
      currency: currency.value,
      reference: reference.value.trim() ? reference.value : null,
    })

    savedPayment.value = created
    description.value = ''
    amount.value = ''
    reference.value = ''
    emit('saved')
  } catch (error) {
    formError.value = toDisplayError(error)
  } finally {
    isSaving.value = false
  }
}

function handleCsvChange(event: Event): void {
  const input = event.target as HTMLInputElement
  selectedCsv.value = input.files?.[0] ?? null
  csvResult.value = null
  csvError.value = null
}

async function handleCsvImport(): Promise<void> {
  if (isBusy.value) {
    return
  }
  if (!selectedCsv.value) {
    csvError.value = {
      message: 'Choose a CSV file before importing.',
      errors: [],
    }
    return
  }

  isImporting.value = true
  csvError.value = null
  csvResult.value = null

  try {
    const result = await importExpectedPayments(selectedCsv.value)
    csvResult.value = result
    selectedCsv.value = null
    if (csvFileInput.value) {
      csvFileInput.value.value = ''
    }
    emit('saved')
  } catch (error) {
    csvError.value = toDisplayError(error)
  } finally {
    isImporting.value = false
  }
}
</script>

<template>
  <section class="expected-panel" aria-label="Expected payments">
    <div class="card">
      <h2>Record an expected payment</h2>
      <p class="hint">
        Add an incoming payment you expect to receive. Enter the amount as a
        plain decimal number; it is validated and stored as integer cents.
      </p>

      <form class="form-grid" novalidate @submit.prevent="handleCreate">
        <div class="field">
          <label for="expected-payment-date">Expected date</label>
          <input
            id="expected-payment-date"
            v-model="expectedDate"
            type="date"
            required
            :disabled="isSaving"
            :aria-invalid="hasFormError('expected_date')"
            @input="formError = null"
          />
        </div>

        <div class="field">
          <label for="expected-payment-currency">Currency</label>
          <select
            id="expected-payment-currency"
            v-model="currency"
            required
            :disabled="isSaving"
            :aria-invalid="hasFormError('currency')"
            @change="formError = null"
          >
            <option v-for="option in currencies" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </div>

        <div class="field field-wide">
          <label for="expected-payment-description">Description</label>
          <input
            id="expected-payment-description"
            v-model="description"
            type="text"
            required
            maxlength="500"
            autocomplete="off"
            :disabled="isSaving"
            :aria-invalid="hasFormError('description')"
            @input="formError = null"
          />
        </div>

        <div class="field">
          <label for="expected-payment-reference">
            Reference <span class="optional">(optional)</span>
          </label>
          <input
            id="expected-payment-reference"
            v-model="reference"
            type="text"
            maxlength="255"
            autocomplete="off"
            :disabled="isSaving"
            @input="formError = null"
          />
        </div>

        <div class="field">
          <label for="expected-payment-amount">Amount</label>
          <input
            id="expected-payment-amount"
            v-model="amount"
            type="text"
            inputmode="decimal"
            placeholder="1250.50"
            required
            autocomplete="off"
            aria-describedby="expected-payment-amount-hint"
            :disabled="isSaving"
            :aria-invalid="hasFormError('amount')"
            @input="formError = null"
          />
          <span id="expected-payment-amount-hint" class="field-hint">
            Plain decimal number, up to two decimal places (for example,
            1250.50).
          </span>
        </div>

        <div class="field-wide actions">
          <button type="submit" class="primary" :disabled="isBusy">
            {{ isSaving ? 'Saving…' : 'Save expected payment' }}
          </button>
        </div>
      </form>

      <div v-if="formError" class="alert" role="alert">
        <p class="alert-title">{{ formError.message }}</p>
        <ul v-if="formError.errors.length" class="error-list">
          <li
            v-for="(error, index) in formError.errors"
            :key="`${error.row_number}-${error.field}-${index}`"
          >
            <strong>{{ errorLabel(error) }}:</strong> {{ error.message }}
          </li>
        </ul>
      </div>

      <div v-if="savedPayment" class="success" role="status">
        <h3>Expected payment saved</h3>
        <dl class="summary-grid">
          <div>
            <dt>Expected date</dt>
            <dd>{{ savedPayment.expected_date }}</dd>
          </div>
          <div>
            <dt>Amount</dt>
            <dd>
              {{ formatAmount(savedPayment.amount_cents, savedPayment.currency) }}
            </dd>
          </div>
          <div>
            <dt>Description</dt>
            <dd>{{ savedPayment.description }}</dd>
          </div>
          <div>
            <dt>Reference</dt>
            <dd>{{ savedPayment.reference ?? '—' }}</dd>
          </div>
          <div>
            <dt>Saved at</dt>
            <dd>{{ formatCreatedAt(savedPayment.created_at) }}</dd>
          </div>
        </dl>
      </div>
    </div>

    <div class="card">
      <h2>Import expected payments CSV</h2>
      <p class="hint">
        CSV import validates the file and saves all rows in one request. There
        is no preview or confirmation step: if any row is invalid, nothing is
        imported.
      </p>
      <p class="hint">
        Required columns: <code>expected_date</code>,
        <code>description</code>, <code>amount</code>. Optional:
        <code>currency</code> (defaults to USD), <code>reference</code>.
        UTF-8, up to 5 MB.
      </p>

      <div class="field">
        <label for="expected-payment-csv">CSV file</label>
        <div class="upload-row">
          <input
            id="expected-payment-csv"
            ref="csvFileInput"
            type="file"
            accept=".csv,text/csv"
            :disabled="isImporting"
            @change="handleCsvChange"
          />
          <button
            type="button"
            class="primary"
            :disabled="!selectedCsv || isBusy"
            @click="handleCsvImport"
          >
            {{ isImporting ? 'Importing…' : 'Import CSV' }}
          </button>
        </div>
      </div>

      <p v-if="selectedCsv" class="selected-file">
        Selected: <strong>{{ selectedCsv.name }}</strong>
      </p>

      <div v-if="csvError" class="alert" role="alert">
        <p class="alert-title">{{ csvError.message }}</p>
        <p v-if="csvError.filename !== undefined" class="alert-meta">
          File: <strong>{{ csvError.filename }}</strong>
          <template
            v-if="
              csvError.totalRows !== undefined &&
              csvError.validRowCount !== undefined
            "
          >
            · {{ csvError.validRowCount }} valid of {{ csvError.totalRows }}
            rows
          </template>
        </p>
        <ul v-if="csvError.errors.length" class="error-list">
          <li
            v-for="(error, index) in csvError.errors"
            :key="`${error.row_number}-${error.field}-${index}`"
          >
            <strong>{{ errorLabel(error) }}:</strong> {{ error.message }}
          </li>
        </ul>
      </div>

      <div v-if="csvResult" class="success" role="status">
        <h3>Expected payment import complete</h3>
        <p class="success-summary">
          Saved {{ csvResult.imported_count }} expected
          {{ csvResult.imported_count === 1 ? 'payment' : 'payments' }}.
        </p>

        <div v-if="importedPreview.length" class="table-wrap">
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
              <tr v-for="item in importedPreview" :key="item.id">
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
        <p v-if="hiddenImportedCount > 0" class="hint table-note">
          Showing the first 50 saved rows. {{ hiddenImportedCount }} more not
          shown.
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.expected-panel {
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

h2 {
  margin: 0 0 0.5rem;
  font-size: 1.25rem;
}

h3 {
  margin: 0 0 0.5rem;
  font-size: 1rem;
}

.hint {
  margin: 0 0 1rem;
  color: #475569;
  font-size: 0.9rem;
}

code {
  font-size: 0.85em;
  background: #f1f5f9;
  border-radius: 4px;
  padding: 0.1em 0.35em;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 1rem;
  margin-bottom: 0.25rem;
}

.field {
  display: grid;
  gap: 0.35rem;
}

.field-wide {
  grid-column: 1 / -1;
}

label {
  font-size: 0.85rem;
  font-weight: 600;
  color: #334155;
}

.optional {
  font-weight: 400;
  color: #64748b;
}

input,
select {
  font: inherit;
  width: 100%;
  padding: 0.5rem 0.6rem;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  color: #0f172a;
}

input:disabled,
select:disabled {
  background: #f1f5f9;
  color: #64748b;
}

input[aria-invalid='true'],
select[aria-invalid='true'] {
  border-color: #dc2626;
}

input[type='file'] {
  padding: 0.45rem;
  background: #f8fafc;
}

input[type='file']:disabled {
  background: #f1f5f9;
}

.field-hint {
  font-size: 0.8rem;
  color: #64748b;
}

.actions {
  display: flex;
  justify-content: flex-start;
}

button {
  font: inherit;
  font-weight: 600;
  border-radius: 8px;
  padding: 0.55rem 1rem;
  cursor: pointer;
  border: 1px solid transparent;
}

button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.primary {
  background: #1e40af;
  color: #ffffff;
}

.primary:not(:disabled):hover {
  background: #1d4ed8;
}

.upload-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

.upload-row input[type='file'] {
  flex: 1 1 260px;
  min-width: 0;
  width: auto;
  font: inherit;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
}

.selected-file {
  margin: 0.75rem 0 0;
  font-size: 0.9rem;
  color: #334155;
}

.alert {
  margin-top: 1rem;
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

.alert-meta {
  margin: 0.4rem 0 0;
  font-size: 0.9rem;
}

.error-list {
  margin: 0.5rem 0 0;
  padding-left: 1.2rem;
  font-size: 0.9rem;
}

.error-list li + li {
  margin-top: 0.3rem;
}

.success {
  margin-top: 1rem;
  padding: 0.9rem 1rem;
  border-radius: 8px;
  border: 1px solid #86efac;
  background: #f0fdf4;
  color: #166534;
}

.success-summary {
  margin: 0 0 0.75rem;
  font-size: 0.9rem;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 0.75rem 1rem;
  margin: 0;
}

.summary-grid div {
  border: 1px solid #bbf7d0;
  border-radius: 8px;
  padding: 0.6rem 0.75rem;
  background: #ffffff;
}

.summary-grid dt {
  font-size: 0.75rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #64748b;
}

.summary-grid dd {
  margin: 0.2rem 0 0;
  font-weight: 600;
  color: #0f172a;
  overflow-wrap: anywhere;
}

.table-wrap {
  overflow-x: auto;
  border: 1px solid #bbf7d0;
  border-radius: 8px;
  background: #ffffff;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9rem;
  color: #0f172a;
}

th,
td {
  text-align: left;
  padding: 0.5rem 0.6rem;
  border-bottom: 1px solid #e2e8f0;
  vertical-align: top;
}

tbody tr:last-child td {
  border-bottom: none;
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

.nowrap {
  white-space: nowrap;
}

.table-note {
  margin: 0.5rem 0 0;
}
</style>
