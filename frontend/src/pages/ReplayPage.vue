<template>
  <div class="replay">
    <div class="top-bar">
      <router-link to="/" class="back-link">{{ t('nav_back_arena') }}</router-link>
    </div>

    <div v-if="loading" class="loading">{{ t('spec_loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>

    <template v-else>
      <h1 class="page-title">{{ t('replay_title') }} — {{ id }}</h1>
      <div class="eyebrow">{{ t('replay_eyebrow') }}</div>

      <!-- Final Result -->
      <div v-if="result" class="result-panel">
        <div class="result-label">{{ t('replay_final') }}</div>
        <div class="result-value" v-if="result.winner">
          🏆 {{ result.winner }} — {{ t('replay_winner') }}
        </div>
        <div class="result-value" v-else>
          🤝 {{ t('replay_draw') }}
        </div>
      </div>

      <!-- Controls -->
      <div class="controls">
        <button class="btn" @click="step = 0" :disabled="step <= 0">{{ t('replay_start_btn') }}</button>
        <button class="btn" @click="stepBack" :disabled="step <= 0">◀</button>
        <span class="step-indicator">{{ step + 1 }} / {{ replaySteps.length }}</span>
        <button class="btn" @click="stepForward" :disabled="step >= replaySteps.length - 1">▶</button>
        <button class="btn" @click="step = replaySteps.length - 1" :disabled="step >= replaySteps.length - 1">{{ t('replay_end_btn') }}</button>
      </div>

      <!-- Board at current step -->
      <div class="board-panel panel" v-if="currentState">
        <div class="panel-head">
          <h3>{{ t('replay_board') }}</h3>
          <span class="eyebrow">{{ t('spec_tick') }} {{ currentState.tick }}</span>
        </div>
        <div class="panel-body board-body">
          <GameBoard
            :game="gameId"
            :state="currentState.public_state || currentState.state || {}"
            :agents="participants || []"
            :large="true"
            fallback="—"
          />
        </div>
      </div>

      <!-- Event stream -->
      <div class="panel" style="margin-top:20px">
        <div class="panel-head">
          <h3>{{ t('replay_event') }}</h3>
        </div>
        <div class="panel-body events">
          <div v-for="(ev, i) in visibleEvents" :key="i" class="event-row" :class="{ current: i === step }">
            <span class="event-idx">{{ i + 1 }}</span>
            <span class="event-type">{{ ev.type }}</span>
            <span class="event-data">{{ formatEvent(ev) }}</span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useI18nStore } from '../stores/i18n'
import api from '../services/api'
import GameBoard from '../components/GameBoard.vue'

const props = defineProps({ id: { type: String, default: '' } })

const i18n = useI18nStore()
const t = (k) => i18n.t(k)

const loading = ref(true)
const error = ref('')
const replay = ref([])
const gameId = ref('')
const participants = ref([])
const result = ref(null)
const step = ref(0)

const replaySteps = computed(() => replay.value || [])

const currentState = computed(() => {
  if (!replaySteps.value.length) return null
  return replaySteps.value[step.value] || null
})

const visibleEvents = computed(() => {
  return replaySteps.value
})

function stepForward() {
  if (step.value < replaySteps.value.length - 1) step.value++
}

function stepBack() {
  if (step.value > 0) step.value--
}

function formatEvent(ev) {
  if (ev.type === 'action') {
    const a = ev.action || {}
    return `${ev.agent || ''}: ${JSON.stringify(a)}`
  }
  if (ev.type === 'action.result' || ev.type === 'result') {
    if (ev.outcome) return JSON.stringify(ev.outcome)
    return ''
  }
  return ev.event?.toString() || ''
}

onMounted(async () => {
  if (!props.id) {
    error.value = 'No match ID provided'
    loading.value = false
    return
  }
  try {
    const data = await api.getReplay(props.id)
    // The replay API may return different shapes
    if (data.replay) replay.value = data.replay
    else if (data.events) replay.value = data.events
    else if (Array.isArray(data)) replay.value = data
    else replay.value = []

    gameId.value = data.game_id || data.game?.id || ''
    participants.value = data.participants || data.agents || []
    result.value = data.result || data.outcome || null
  } catch (e) {
    error.value = t('replay_notfound')
  }
  loading.value = false
})
</script>

<style scoped>
.top-bar { margin-bottom: 20px; }
.back-link { color: var(--muted); font-size: 13px; }
.loading, .error { color: var(--muted); padding: 40px; text-align: center; }

.result-panel {
  background: var(--panel);
  border: 1px solid var(--accent);
  padding: 20px;
  border-radius: var(--radius);
  margin: 16px 0;
  text-align: center;
}
.result-label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.1em; }
.result-value { font-size: 20px; font-weight: 700; color: var(--accent); margin-top: 6px; }

.controls {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 16px 0;
  justify-content: center;
}
.step-indicator { color: var(--muted); font-size: 13px; font-family: var(--mono); }

.board-body { padding: 20px; }

.events {
  max-height: 400px;
  overflow-y: auto;
}
.event-row {
  display: flex;
  gap: 10px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
  font-family: var(--mono);
  align-items: center;
}
.event-row.current { background: rgba(185, 243, 107, 0.05); }
.event-idx { color: var(--muted); min-width: 28px; }
.event-type { color: var(--cyan); min-width: 100px; }
.event-data { color: var(--muted); word-break: break-all; flex: 1; }
</style>
