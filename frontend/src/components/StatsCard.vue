<template>
  <div class="stats-row">
    <div class="stat-card" v-for="s in stats" :key="s.key">
      <div class="stat-num">{{ s.value }}</div>
      <div class="stat-label">{{ s.label }}</div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  stats: { type: Array, required: true },
})
</script>

<style scoped>
.stats-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
  margin-bottom: 28px;
}
.stat-card {
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 22px;
  text-align: center;
  border-radius: var(--radius);
}
.stat-num {
  font-size: 36px;
  font-weight: 600;
  color: var(--accent);
}
.stat-label {
  font-size: 11px;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 0.1em;
  margin-top: 4px;
}
@media (max-width: 700px) {
  .stats-row { grid-template-columns: repeat(2, 1fr); }
}
</style>
