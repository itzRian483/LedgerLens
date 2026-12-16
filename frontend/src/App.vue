<script setup lang="ts">
import CsvImportScreen from './components/CsvImportScreen.vue'

const appTitle = 'LedgerLens'
const subtitle = 'Financial operations and payment reconciliation platform'
</script>

<template>
  <main class="container">
    <header class="hero">
      <span class="badge">CSV Import</span>
      <h1>{{ appTitle }}</h1>
      <p>{{ subtitle }}</p>
    </header>

    <CsvImportScreen />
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
