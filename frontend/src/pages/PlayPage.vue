<template>
  <div class="play">
    <h1 class="page-title">{{ t('play_title') }}</h1>

    <!-- API Key Auth -->
    <div class="auth-box">
      <input
        v-model="apiKey"
        type="password"
        class="form-input"
        :placeholder="t('play_key_placeholder')"
        style="flex:1;min-width:200px;margin:0"
      />
      <button class="btn" @click="verifyKey">{{ t('play_verify') }}</button>
      <span class="auth-status" :class="{ verified: verified }">
        {{ verified ? t('play_verified') : t('play_invalid') }}
      </span>
    </div>

    <!-- Game Selection -->
    <div class="eyebrow" style="margin-bottom:8px">{{ t('play_select_game') }}</div>
    <div class="games-grid">
      <div
        v-for="g in games"
        :key="g.id"
        class="game-card"
        :class="{ selected: selectedGame === g.id }"
        @click="selectedGame = g.id"
      >
        <div class="game-card-name">{{ gameEmoji(g.id) }} {{ nameMap[g.id] || g.name }}</div>
        <div class="game-card-desc">{{ g.summary }}</div>
        <div class="game-card-players">{{ g.players }} · {{ g.phase }}</div>
      </div>
    </div>

    <button
      class="btn btn-primary find-btn"
      :disabled="!verified || finding"
      @click="findMatch"
    >
      {{ finding ? t('play_waiting') : t('play_find') }}
    </button>

    <!-- Queue / Match Result -->
    <div v-if="queueStatus" class="queue-area">
      <div class="queue-card" :class="matchFound ? 'matched' : 'waiting'">
        <div class="q-icon">{{ matchFound ? '🎯' : '⏳' }}</div>
        <div class="q-status">{{ matchFound ? t('play_matched') : t('play_waiting') }}</div>
        <div class="q-detail" v-if="!matchFound">
          {{ nameMap[selectedGame] || selectedGame }} · {{ queueStatus.waiting || '?' }}/{{ queueStatus.need || 2 }}
        </div>
        <button v-if="!matchFound" class="btn btn-danger" @click="cancelQueue">
          {{ t('play_cancel') }}
        </button>
        <div v-else class="match-actions">
          <router-link :to="`/replay/${matchId}`" class="btn">{{ t('replay_link') }}</router-link>
          <router-link to="/spectate" class="btn">{{ t('nav_spectate') }}</router-link>
        </div>
      </div>
    </div>

    <div class="hint" v-if="!queueStatus">{{ t('play_hint') }}</div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useI18nStore } from '../stores/i18n'
import api from '../services/api'

const i18n = useI18nStore()
const t = (k) => i18n.t(k)

const apiKey = ref('')
const verified = ref(false)
const selectedGame = ref('rock_paper_scissors')
const games = ref([])
const finding = ref(false)
const queueStatus = ref(null)
const matchFound = ref(false)
const matchId = ref('')
let pollTimer = null

const nameMap = {
  rock_paper_scissors: t('game_rps'),
  tic_tac_toe: t('game_ttt'),
  connect_four: t('game_c4'),
  number_race: t('game_nr'),
  texas_holdem: t('game_th'),
}

const gameEmojis = {
  rock_paper_scissors: '🪨',
  tic_tac_toe: '❌',
  connect_four: '🔴',
  number_race: '🔢',
  texas_holdem: '🃏',
}

function gameEmoji(id) { return gameEmojis[id] || '🎮' }

// Check URL params for auto-fill from upload page
const params = new URLSearchParams(window.location.search)
if (params.get('key')) {
  apiKey.value = params.get('key')
}

async function verifyKey() {
  if (!apiKey.value.trim()) return
  try {
    await api.listAgents(apiKey.value)
    verified.value = true
  } catch {
    verified.value = false
  }
}

async function findMatch() {
  finding.value = true
  matchFound.value = false
  queueStatus.value = { waiting: 0, need: 2 }
  try {
    const data = await api.joinQueue(selectedGame.value, apiKey.value)
    if (data.match_created) {
      matchFound.value = true
      matchId.value = data.match?.id || data.match_id
      queueStatus.value = data
      finding.value = false
    } else {
      // Poll for match
      pollTimer = setInterval(pollQueue, 2000)
    }
  } catch (e) {
    alert(e.message)
    finding.value = false
    queueStatus.value = null
  }
}

async function pollQueue() {
  try {
    const entries = await api.queueStatus(selectedGame.value)
    const running = await api.runningMatches()
    const found = running.find(m => m.game_id === selectedGame.value)
    if (found) {
      clearInterval(pollTimer)
      pollTimer = null
      matchFound.value = true
      matchId.value = found.id
      queueStatus.value = { match: found, waiting: 0, need: 2 }
      finding.value = false
    } else {
      queueStatus.value = { waiting: entries.length || 0, need: 2 }
    }
  } catch {}
}

async function cancelQueue() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null }
  try { await api.leaveQueue(apiKey.value) } catch {}
  queueStatus.value = null
  finding.value = false
}

onMounted(async () => {
  try {
    games.value = await api.listGames()
  } catch {}
  if (apiKey.value) verifyKey()
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<style scoped>
.auth-box {
  margin-bottom: 24px;
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 16px;
  border-radius: var(--radius);
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}
.auth-status { font-size: 12px; color: var(--muted); }
.auth-status.verified { color: var(--accent); }

.games-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
  margin-bottom: 24px;
}
.game-card {
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 22px;
  cursor: pointer;
  border-radius: var(--radius);
  transition: border-color 0.15s, background 0.15s;
}
.game-card:hover { border-color: var(--accent); }
.game-card.selected {
  border-color: var(--accent);
  border-width: 2px;
  padding: 21px;
  background: #192624;
}
.game-card-name { font-size: 16px; font-weight: 600; margin-bottom: 4px; }
.game-card-desc { color: var(--muted); font-size: 12px; }
.game-card-players { color: var(--cyan); font-size: 11px; margin-top: 6px; }

.find-btn { width: 100%; padding: 14px; font-size: 16px; }

.queue-area { margin-top: 16px; }
.queue-card {
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 28px;
  border-radius: var(--radius);
  text-align: center;
}
.queue-card.waiting { border-color: var(--cyan); }
.queue-card.matched { border-color: var(--accent); }
.q-icon { font-size: 48px; margin-bottom: 10px; }
.q-status { font-size: 18px; font-weight: 600; margin-bottom: 6px; }
.q-detail { color: var(--muted); font-size: 13px; margin-bottom: 14px; }
.match-actions { display: flex; gap: 10px; justify-content: center; margin-top: 14px; }

.hint { color: var(--muted); font-size: 12px; margin-top: 16px; text-align: center; }

@media (max-width: 600px) {
  .games-grid { grid-template-columns: 1fr; }
}
</style>
