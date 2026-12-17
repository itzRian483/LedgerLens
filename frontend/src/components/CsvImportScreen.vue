<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  ApiError,
  confirmImport,
  previewImport,
  type CsvPreview,
  type ImportConfirmation,
  type ValidationError,
} from '../api/imports'

const emit = defineEmits<{
  imported: []
}>()

const selectedFile = ref<File | null>(null)
const preview = ref<CsvPreview | null>(null)
const confirmation = ref<ImportConfirmation | null>(null)
const errorMessage = ref('')
const isPreviewing = ref(false)
const isConfirming = ref(false)
const isDuplicate = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

const isBusy = computed(() => isPreviewing.value || isConfirming.value)
const canPreview = computed(() => selectedFile.value !== null && !isBusy.value)
const canConfirm = computed(
  () =>
    preview.value?.is_valid === true && !isBusy.value && !isDuplicate.value,
)
const previewRows = computed(() => preview.value?.valid_rows.slice(0, 50) ?? [])
const hiddenRowCount = computed(() =>
  Math.max((preview.value?.valid_rows.length ?? 0) - 50, 0),
)

function formatAmount(cents: number, currency: string | null): string {
  const sign = cents < 0 ? '-' : ''
  const absolute = Math.abs(cents)
  const whole = Math.floor(absolute / 100)
  const fraction = String(absolute % 100).padStart(2, '0')
  const suffix = currency ? ` ${currency}` : ''
  return `${sign}${whole}.${fraction}${suffix}`
}

function formatSummaryAmount(cents: number, currency: string | null): string {
  return currency === null ? '—' : formatAmount(cents, currency)
}

function formatCreatedAt(value: string): string {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString()
}

function errorLabel(error: ValidationError): string {
  if (error.row_number !== null) {
    return error.field ? `Row ${error.row_number} (${error.field})` : `Row ${error.row_number}`
  }
  if (error.field === 'file') {
    return 'File'
  }
  if (!error.field) {
    return 'File'
  }
  const label = error.field.replaceAll('_', ' ')
  return label[0].toUpperCase() + label.slice(1)
}

function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message
  }
  return 'Could not reach the import API. Check that the backend is running on port 8001.'
}

function handleFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  selectedFile.value = input.files?.[0] ?? null
  preview.value = null
  confirmation.value = null
  errorMessage.value = ''
  isDuplicate.value = false
}

async function handlePreview(): Promise<void> {
  if (!selectedFile.value) {
    errorMessage.value = 'Choose a CSV file before previewing.'
    return
  }

  isPreviewing.value = true
  errorMessage.value = ''
  confirmation.value = null
  isDuplicate.value = false

  try {
    preview.value = await previewImport(selectedFile.value)
  } catch (error) {
    preview.value = null
    errorMessage.value = describeError(error)
  } finally {
    isPreviewing.value = false
  }
}

async function handleConfirm(): Promise<void> {
  if (!selectedFile.value || preview.value?.is_valid !== true) {
    return
  }

  isConfirming.value = true
  errorMessage.value = ''
  isDuplicate.value = false

  try {
    confirmation.value = await confirmImport(selectedFile.value)
    emit('imported')
  } catch (error) {
    isDuplicate.value = error instanceof ApiError && error.status === 409
    errorMessage.value = describeError(error)
  } finally {
    isConfirming.value = false
  }
}

function resetImport(): void {
  selectedFile.value = null
  preview.value = null
  confirmation.value = null
  errorMessage.value = ''
  isDuplicate.value = false
  if (fileInput.value) {
    fileInput.value.value = ''
  }
}
</script>

<template>
  <section class="import-screen" aria-label="CSV import">
    <div class="card">
      <h2>Upload a CSV file</h2>
      <p class="hint">
        Required columns: <code>date</code>, <code>description</code>,
        <code>amount</code>. Optional: <code>currency</code>,
        <code>reference</code>. UTF-8, up to 5 MB.
      </p>

      <div class="upload-row">
        <input
          id="csv-file"
          ref="fileInput"
          type="file"
          accept=".csv,text/csv"
          aria-label="CSV file"
          :disabled="isBusy"
          @change="handleFileChange"
        />
        <button
          type="button"
          class="primary"
          :disabled="!canPreview"
          @click="handlePreview"
        >
          {{ isPreviewing ? 'Previewing…' : 'Preview file' }}
        </button>
      </div>

      <p v-if="selectedFile" class="selected-file">
        Selected: <strong>{{ selectedFile.name }}</strong>
      </p>

      <p v-if="errorMessage" class="alert" role="alert">{{ errorMessage }}</p>
    </div>

    <div v-if="confirmation" class="card success" role="status">
      <h2>Import complete</h2>
      <p class="hint">
        <strong>{{ confirmation.batch.filename }}</strong> was saved as import
        batch #{{ confirmation.batch.id }}.
      </p>

      <dl class="summary-grid">
        <div>
          <dt>Transactions</dt>
          <dd>{{ confirmation.summary.transaction_count }}</dd>
        </div>
        <div>
          <dt>Total</dt>
          <dd>
            {{
              formatSummaryAmount(
                confirmation.summary.total_amount_cents,
                confirmation.summary.currency,
              )
            }}
          </dd>
        </div>
        <div>
          <dt>Imported at</dt>
          <dd>{{ formatCreatedAt(confirmation.batch.created_at) }}</dd>
        </div>
      </dl>

      <button type="button" class="secondary" @click="resetImport">
        Import another file
      </button>
    </div>

    <template v-else-if="preview">
      <div class="card" :class="preview.is_valid ? 'valid' : 'invalid'">
        <div class="status-row">
          <h2>
            {{ preview.is_valid ? 'File is ready to import' : 'File has validation errors' }}
          </h2>
          <span class="pill" :class="preview.is_valid ? 'valid' : 'invalid'">
            {{ preview.is_valid ? 'Valid' : 'Invalid' }}
          </span>
        </div>

        <dl class="summary-grid">
          <div>
            <dt>Rows</dt>
            <dd>{{ preview.valid_row_count }} valid of {{ preview.total_rows }}</dd>
          </div>
          <div>
            <dt>Total</dt>
            <dd>{{ formatSummaryAmount(preview.total_amount_cents, preview.currency) }}</dd>
          </div>
          <div>
            <dt>File</dt>
            <dd>{{ preview.filename }}</dd>
          </div>
        </dl>

        <div v-if="preview.errors.length" class="errors">
          <h3>Validation errors</h3>
          <ul>
            <li
              v-for="(error, index) in preview.errors"
              :key="`${error.row_number}-${error.field}-${index}`"
            >
              <strong>{{ errorLabel(error) }}:</strong> {{ error.message }}
            </li>
          </ul>
        </div>

        <div v-if="!preview.is_valid" class="hint-block">
          Fix the errors above and preview the corrected file before importing.
        </div>
        <div v-else-if="isDuplicate" class="hint-block">
          This file has already been imported. Choose a different file to run a new preview.
        </div>

        <button
          type="button"
          class="primary"
          :disabled="!canConfirm"
          @click="handleConfirm"
        >
          {{ isConfirming ? 'Importing…' : 'Confirm import' }}
        </button>
      </div>

      <div v-if="preview.valid_rows.length" class="card">
        <h2>Preview rows</h2>
        <p v-if="hiddenRowCount > 0" class="hint">
          Showing the first 50 valid rows. {{ hiddenRowCount }} more not shown.
        </p>

        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Date</th>
                <th scope="col">Description</th>
                <th scope="col" class="amount">Amount</th>
                <th scope="col">Reference</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in previewRows" :key="row.row_number">
                <td>{{ row.row_number }}</td>
                <td class="nowrap">{{ row.transaction_date }}</td>
                <td>{{ row.description }}</td>
                <td class="amount nowrap">
                  {{ formatAmount(row.amount_cents, row.currency) }}
                </td>
                <td>{{ row.reference ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.import-screen {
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

.card.valid {
  border-color: #86efac;
}

.card.invalid {
  border-color: #fca5a5;
}

.card.success {
  border-color: #86efac;
  background: #f0fdf4;
}

h2 {
  margin: 0 0 0.75rem;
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

.upload-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

input[type='file'] {
  flex: 1 1 260px;
  min-width: 0;
  font: inherit;
  padding: 0.5rem;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #f8fafc;
}

.selected-file {
  margin: 0.75rem 0 0;
  font-size: 0.9rem;
  color: #334155;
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

.secondary {
  background: #ffffff;
  color: #1e293b;
  border-color: #cbd5e1;
}

.secondary:hover {
  background: #f1f5f9;
}

.alert {
  margin: 1rem 0 0;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  border: 1px solid #fca5a5;
  background: #fef2f2;
  color: #991b1b;
}

.status-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.status-row h2 {
  margin: 0;
}

.pill {
  display: inline-block;
  font-size: 0.75rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  border-radius: 999px;
  padding: 0.2rem 0.6rem;
}

.pill.valid {
  color: #166534;
  background: #dcfce7;
}

.pill.invalid {
  color: #991b1b;
  background: #fee2e2;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 0.75rem 1rem;
  margin: 1rem 0;
}

.summary-grid div {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 0.6rem 0.75rem;
  background: #f8fafc;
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
  overflow-wrap: anywhere;
}

.errors {
  margin: 1rem 0;
  padding: 0.75rem 1rem;
  border: 1px solid #fecaca;
  border-radius: 8px;
  background: #fef2f2;
  color: #7f1d1d;
}

.errors ul {
  margin: 0;
  padding-left: 1.2rem;
  font-size: 0.9rem;
}

.errors li + li {
  margin-top: 0.3rem;
}

.hint-block {
  margin: 0 0 1rem;
  padding: 0.6rem 0.75rem;
  border-radius: 8px;
  background: #fff7ed;
  color: #9a3412;
  font-size: 0.9rem;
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

.nowrap {
  white-space: nowrap;
}
</style>
