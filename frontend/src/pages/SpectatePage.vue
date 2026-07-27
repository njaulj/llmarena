<template>
  <div class="spectate">
    <h1 class="page-title">{{ t('spec_title') }}</h1>

    <div class="refresh-bar">
      <button class="btn" @click="loadMatches">{{ t('spec_refresh') }}</button>
      <span class="countdown">{{ t('spec_auto') }}{{ countdown }}{{ t('spec_seconds') }}</span>
    </div>

    <div v-if="loading" class="loading">{{ t('spec_loading') }}</div>

    <div v-else-if="!matches.length" class="empty">{{ t('spec_empty') }}</div>

    <div v-else class="match-grid">
      <div
        v-for="m in matches"
        :key="m.id"
        class="match-card"
        @click="openModal(m)"
      >
        <div class="card-info">
          <div class="card-game">{{ m.game_id }}</div>
          <div class="card-id">{{ m.id }}</div>
          <div class="card-agents">{{ agentList(m.agents) }}</div>
          <div class="card-tick">
            <span>{{ t('spec_tick') }} {{ m.tick }}</span>
            <span>{{ t('spec_pending') }}: {{ (m.pending_agents || []).length }}</span>
            <span>{{ Math.round(m.remaining_ms / 1000) }}s</span>
          </div>
        </div>
        <div class="card-board">
          <GameBoard
            :game="m.game_id"
            :state="m.public_state || {}"
            :agents="m.agents || []"
            :large="false"
          />
        </div>
        <div class="card-badge">{{ t('spec_live') }}</div>
      </div>
    </div>

    <!-- Modal -->
    <div v-if="modalMatch" class="modal-overlay" @click.self="closeModal">
      <div class="modal">
        <button class="modal-close" @click="closeModal">&times;</button>
        <h2 class="modal-title">{{ modalMatch.game_id }} — {{ modalMatch.id }}</h2>

        <div class="modal-meta">
          <span>{{ t('spec_status') }}: {{ modalMatch.status }}</span>
          <span>{{ t('spec_tick') }}: {{ modalMatch.tick }} · {{ t('spec_phase') }}: {{ modalMatch.phase || '—' }}</span>
        </div>

        <div class="score-row" v-if="modalMatch.agents">
          <div v-for="a in modalMatch.agents" :key="a.id" class="score-badge">
            <div class="score-name">{{ a.id.substring(0, 14) }}</div>
            <div class="score-val">{{ (modalMatch.scores || {})[a.id] || 0 }}</div>
          </div>
        </div>

        <div class="big-board">
          <GameBoard
            :game="modalMatch.game_id"
            :state="modalMatch.public_state || {}"
            :agents="modalMatch.agents || []"
            :large="true"
          />
        </div>

        <div class="modal-meta">
          <span>{{ t('spec_pending') }}: {{ (modalMatch.pending_agents || []).join(', ') }}</span>
          <span>{{ t('spec_deadline') }}: {{ modalMatch.remaining_ms }}ms</span>
        </div>

        <div class="modal-footer">
          <span class="modal-refresh">{{ t('spec_loading') }}</span>
          <router-link :to="`/replay/${modalMatch.id}`" class="replay-link">{{ t('spec_replay') }}</router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useI18nStore } from '../stores/i18n'
import api from '../services/api'
import GameBoard from '../components/GameBoard.vue'

const i18n = useI18nStore()
const t = (k) => i18n.t(k)

const matches = ref([])
const loading = ref(true)
const countdown = ref(5)
const modalMatch = ref(null)
let autoTimer = null
let modalTimer = null
let ws = null

function agentList(agents) {
  return (agents || []).map(a => a.id || a).join(' vs ')
}

async function loadMatches() {
  countdown.value = 5
  loading.value = true
  try {
    matches.value = await api.runningMatches()
  } catch (e) {
    console.error(e)
    matches.value = []
  }
  loading.value = false
}

function startAutoRefresh() {
  autoTimer = setInterval(() => {
    countdown.value--
    if (countdown.value <= 0) loadMatches()
  }, 1000)
}

function openModal(m) {
  modalMatch.value = { ...m }
  connectWs(m.id)
}

function closeModal() {
  modalMatch.value = null
  if (ws) { ws.close(); ws = null }
  if (modalTimer) { clearInterval(modalTimer); modalTimer = null }
}

function connectWs(matchId) {
  if (ws) { ws.close(); ws = null }
  if (modalTimer) { clearInterval(modalTimer); modalTimer = null }

  try {
    const url = `ws://${location.hostname}:8788/ws/spectate/${matchId}`
    ws = new WebSocket(url)

    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data)
        if (msg.type === 'match_update' && msg.match) {
          modalMatch.value = { ...msg.match }
        }
      } catch {}
    }

    ws.onclose = () => {
      // Fall back to polling
      modalTimer = setInterval(pollModal, 3000)
    }

    ws.onerror = () => {
      modalTimer = setInterval(pollModal, 3000)
    }
  } catch {
    modalTimer = setInterval(pollModal, 3000)
  }
}

async function pollModal() {
  if (!modalMatch.value) return
  try {
    const running = await api.runningMatches()
    const found = running.find(x => x.id === modalMatch.value.id)
    if (found) {
      modalMatch.value = { ...found }
      return
    }
    // Try completed match
    const completed = await api.getMatch(modalMatch.value.id)
    if (completed && !completed.error) {
      modalMatch.value = { ...completed }
    }
  } catch {}
}

onMounted(() => {
  loadMatches()
  startAutoRefresh()
})

onUnmounted(() => {
  if (autoTimer) clearInterval(autoTimer)
  if (modalTimer) clearInterval(modalTimer)
  if (ws) ws.close()
})
</script>

<style scoped>
.refresh-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}
.countdown { color: var(--muted); font-size: 12px; }

.loading, .empty {
  color: var(--muted);
  padding: 40px;
  text-align: center;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.match-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-bottom: 28px;
}
.match-card {
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 16px;
  cursor: pointer;
  transition: border-color 0.15s;
  display: flex;
  gap: 16px;
  border-radius: var(--radius);
  position: relative;
}
.match-card:hover { border-color: var(--accent); }
.card-info { flex: 1; min-width: 0; }
.card-game { font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; }
.card-id { font-family: var(--mono); font-size: 13px; color: var(--cyan); margin: 4px 0; }
.card-agents { font-size: 12px; color: var(--muted); }
.card-tick {
  display: flex;
  gap: 12px;
  font-size: 11px;
  color: var(--muted);
  margin-top: 6px;
}
.card-board { flex-shrink: 0; display: flex; align-items: center; }
.card-badge {
  position: absolute;
  top: 8px;
  right: 10px;
  font-size: 10px;
  text-transform: uppercase;
  padding: 2px 8px;
  border: 1px solid var(--accent);
  color: var(--accent);
  white-space: nowrap;
}

/* Modal */
.modal-overlay {
  position: fixed; inset: 0;
  background: rgba(0,0,0,0.7);
  z-index: 50;
  display: flex;
  align-items: center;
  justify-content: center;
}
.modal {
  background: var(--bg);
  border: 1px solid var(--line);
  max-width: 720px;
  width: calc(100% - 40px);
  max-height: 85vh;
  overflow-y: auto;
  padding: 28px;
  border-radius: var(--radius);
}
.modal-close {
  float: right;
  background: none;
  border: none;
  color: var(--muted);
  font-size: 22px;
  cursor: pointer;
  line-height: 1;
}
.modal-close:hover { color: var(--ink); }
.modal-title { font-size: 18px; margin: 0 0 18px; color: var(--cyan); }
.modal-meta {
  display: flex; justify-content: space-between;
  font-size: 12px; color: var(--muted);
  margin: 8px 0; padding: 6px 0;
  border-bottom: 1px solid var(--line);
}
.score-row {
  display: flex; gap: 20px; justify-content: center;
  margin: 12px 0;
}
.score-badge {
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 10px 20px;
  text-align: center;
  border-radius: var(--radius);
  min-width: 100px;
}
.score-name { font-size: 11px; color: var(--muted); }
.score-val { font-size: 24px; font-weight: 700; color: var(--accent); }
.big-board { margin: 16px 0; }
.modal-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 14px;
}
.modal-refresh { font-size: 11px; color: var(--muted); }
.replay-link { font-size: 13px; }

@media (max-width: 800px) {
  .match-grid { grid-template-columns: 1fr; }
  .match-card { flex-direction: column; }
}
</style>
