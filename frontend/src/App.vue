<script setup lang="ts">
import { ref } from 'vue'

import CsvImportScreen from './components/CsvImportScreen.vue'
import ExpectedPaymentPanel from './components/ExpectedPaymentPanel.vue'
import ReconciliationScreen from './components/ReconciliationScreen.vue'
import TransactionListScreen from './components/TransactionListScreen.vue'

const appTitle = 'LedgerLens'
const subtitle = 'Financial operations and payment reconciliation platform'
const transactionsRefreshKey = ref(0)
const reconciliationRefreshKey = ref(0)

function handleImportCompleted(): void {
  transactionsRefreshKey.value += 1
  reconciliationRefreshKey.value += 1
}

function handleExpectedPaymentSaved(): void {
  reconciliationRefreshKey.value += 1
}
</script>

<template>
  <main class="container">
    <header class="hero">
      <span class="badge">CSV Imports &amp; Payment Reconciliation</span>
      <h1>{{ appTitle }}</h1>
      <p>{{ subtitle }}</p>
    </header>

    <CsvImportScreen @imported="handleImportCompleted" />
    <TransactionListScreen :refresh-key="transactionsRefreshKey" />
    <ExpectedPaymentPanel @saved="handleExpectedPaymentSaved" />
    <ReconciliationScreen :refresh-key="reconciliationRefreshKey" />
  </main>
</template>

<style scoped>
.container {
  max-width: 960px;
  margin: 3rem auto;
  padding: 0 1.5rem 3rem;
}

.hero {
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  padding: 1.5rem 2rem;
  background: #ffffff;
}

.badge {
  display: inline-block;
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #1e40af;
  background: #dbeafe;
  padding: 0.25rem 0.6rem;
  border-radius: 999px;
}

h1 {
  margin: 0.75rem 0 0.5rem;
  font-size: 2rem;
}

p {
  margin: 0;
  color: #475569;
}
</style>
