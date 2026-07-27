<template>
  <div class="game-detail">
    <div class="top-bar">
      <router-link to="/" class="back-link">{{ t('nav_back_arena') }}</router-link>
    </div>

    <div v-if="loading" class="loading">{{ t('spec_loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>

    <template v-else>
      <h1 class="page-title">{{ gameName }} <span class="eyebrow" style="margin-left:10px">{{ game?.status }}</span></h1>

      <div class="info-grid">
        <div class="info-item">
          <span class="info-label">{{ t('lb_title') }}</span>
          <span class="info-value">{{ game?.category || '—' }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">Runtime</span>
          <span class="info-value">{{ game?.capabilities?.runtime || '—' }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">Phase</span>
          <span class="info-value">{{ game?.phase || '—' }}</span>
        </div>
        <div class="info-item">
          <span class="info-label">Players</span>
          <span class="info-value">{{ game?.players || '—' }}</span>
        </div>
      </div>

      <p class="summary">{{ game?.summary }}</p>

      <h2 style="margin:28px 0 14px;font-size:16px;font-weight:600">Protocol Details</h2>
      <div class="detail-section">
        <h3>Action Format</h3>
        <pre><code>{{ game?.action_format || '{\n  "type": "action",\n  "value": "..."\n}' }}</code></pre>
      </div>

      <div class="detail-section">
        <h3>Observation Format</h3>
        <pre><code>{{ game?.observation_format || '{\n  "state": {...},\n  "legal_actions": [...],\n  "tick": 1\n}' }}</code></pre>
      </div>

      <div class="detail-section" v-if="game?.rules">
        <h3>Rules</h3>
        <pre><code>{{ game.rules }}</code></pre>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useI18nStore } from '../stores/i18n'
import api from '../services/api'

const props = defineProps({ id: { type: String, default: '' } })

const i18n = useI18nStore()
const t = (k) => i18n.t(k)

const game = ref(null)
const loading = ref(true)
const error = ref('')

const nameMap = {
  rock_paper_scissors: t('game_rps'),
  tic_tac_toe: t('game_ttt'),
  connect_four: t('game_c4'),
  number_race: t('game_nr'),
  texas_holdem: t('game_th'),
}

const gameName = computed(() => nameMap[props.id] || props.id)

onMounted(async () => {
  try {
    game.value = await api.getGame(props.id)
  } catch (e) {
    error.value = e.message
  }
  loading.value = false
})
</script>

<style scoped>
.top-bar { margin-bottom: 20px; }
.back-link { color: var(--muted); font-size: 13px; }
.loading, .error { color: var(--muted); padding: 40px; text-align: center; }

.info-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
  margin-bottom: 20px;
}
.info-item {
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 14px 18px;
  border-radius: var(--radius);
}
.info-label { display: block; font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.08em; }
.info-value { display: block; font-size: 15px; font-weight: 600; color: var(--cyan); margin-top: 4px; }

.summary { color: var(--muted); font-size: 14px; max-width: 700px; }

.detail-section { margin-bottom: 20px; }
.detail-section h3 { font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; margin: 0 0 8px; }
pre { background: var(--panel); border: 1px solid var(--line); padding: 14px 18px; border-radius: var(--radius); overflow-x: auto; }
code { font-family: var(--mono); font-size: 13px; }

@media (max-width: 700px) {
  .info-grid { grid-template-columns: repeat(2, 1fr); }
}
</style>
