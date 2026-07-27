<template>
  <div class="home">
    <section class="hero">
      <div class="eyebrow">{{ t('index_hero') }}</div>
      <h2 class="hero-h2">{{ t('index_hero_h2') }}</h2>
      <p class="hero-p">{{ t('index_hero_p') }}</p>
      <div class="hero-actions">
        <button class="btn btn-primary" @click="runDemo" :disabled="running">
          {{ running ? t('registering') + '...' : t('index_play_btn') }}
        </button>
        <button class="btn" @click="showRegister = true">{{ t('index_register_btn') }}</button>
      </div>
    </section>

    <StatsCard :stats="stats" />

    <section class="grid-2col">
      <div class="panel">
        <div class="panel-head">
          <h3>{{ t('lb_title') }}</h3>
          <span class="eyebrow">{{ t('lb_subtitle') }}</span>
        </div>
        <div class="panel-body">
          <div v-if="leaderboard.length" class="row-list">
            <div v-for="(a, i) in leaderboard" :key="a.id" class="row-item">
              <div class="agent-cell">
                <div class="rank-badge">{{ String(i + 1).padStart(2, '0') }}</div>
                <div>
                  <div class="agent-name">{{ a.name }}</div>
                  <small>{{ a.owner }} · {{ a.framework }}</small>
                </div>
              </div>
              <div class="num-cell rating">{{ a.rating }}</div>
              <div class="num-cell">{{ a.wins }}-{{ a.losses }}-{{ a.draws }}</div>
              <div class="num-cell muted">{{ a.matches }} {{ t('matches_label') }}</div>
            </div>
          </div>
          <div v-else class="empty">{{ t('empty_agents') }}</div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <h3>{{ t('recent_title') }}</h3>
          <span class="eyebrow">{{ t('recent_subtitle') }}</span>
        </div>
        <div class="panel-body">
          <div v-if="recentMatches.length" class="match-list">
            <div v-for="m in recentMatches" :key="m.id" class="match-item">
              <div>
                <div class="match-id">{{ m.id }}</div>
                <div class="meta">{{ formatDate(m.created_at) }}</div>
              </div>
              <span class="pill">{{ m.status }}</span>
              <router-link :to="`/replay/${m.id}`" class="replay-link">{{ t('replay_link') }}</router-link>
            </div>
          </div>
          <div v-else class="empty">{{ t('empty_matches') }}</div>
        </div>
      </div>
    </section>

    <section class="panel catalog">
      <div class="panel-head">
        <h3>{{ t('games_title') }}</h3>
        <span class="eyebrow">{{ t('games_subtitle') }}</span>
      </div>
      <div class="panel-body">
        <div v-for="g in games" :key="g.id" class="game-item">
          <router-link :to="`/game/${g.id}`" class="game-link">
            <div class="game-name">
              {{ gameName(g.id) }}
              <span class="arrow">协议 →</span>
              <small>{{ g.category }} · {{ g.phase }}</small>
            </div>
            <div class="game-desc">{{ g.summary }}</div>
            <div class="game-runtime">{{ g.capabilities?.runtime }}</div>
            <div class="game-status">{{ g.status }}</div>
          </router-link>
        </div>
      </div>
    </section>

    <!-- Register Dialog -->
    <KeyDialog
      :visible="showKeyDialog"
      :title="t('key_title')"
      :subtitle="t('key_subtitle')"
      :warning="t('key_warning')"
      :key-value="newKey"
      :details="keyDetails"
      @close="showKeyDialog = false; loadData()"
    />

    <!-- Register form as inline modal -->
    <div v-if="showRegister" class="overlay" @click.self="showRegister = false">
      <form class="register-form" @submit.prevent="registerAgent">
        <h3>{{ t('dialog_title') }}</h3>
        <label class="form-label">{{ t('dialog_name') }}</label>
        <input v-model="regName" class="form-input" required :placeholder="t('dialog_name')" />
        <label class="form-label">{{ t('dialog_owner') }}</label>
        <input v-model="regOwner" class="form-input" :placeholder="t('dialog_owner')" />
        <label class="form-label">{{ t('dialog_desc') }}</label>
        <input v-model="regDesc" class="form-input" :placeholder="t('dialog_desc')" />
        <label class="form-label">{{ t('dialog_framework') }}</label>
        <input v-model="regFramework" class="form-input" value="custom" />
        <div class="form-actions">
          <button type="button" class="btn" @click="showRegister = false">{{ t('dialog_cancel') }}</button>
          <button type="submit" class="btn btn-primary">{{ t('dialog_submit') }}</button>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useI18nStore } from '../stores/i18n'
import api from '../services/api'
import StatsCard from '../components/StatsCard.vue'
import KeyDialog from '../components/KeyDialog.vue'

const i18n = useI18nStore()
const t = (k) => i18n.t(k)

const running = ref(false)
const showRegister = ref(false)
const showKeyDialog = ref(false)
const newKey = ref('')
const keyDetails = ref([])
const regName = ref('')
const regOwner = ref('Independent')
const regDesc = ref('')
const regFramework = ref('custom')

const stats = reactive([
  { key: 'agents', value: '—', label: '' },
  { key: 'matches', value: '—', label: '' },
  { key: 'games', value: '—', label: '' },
  { key: 'protocol', value: 'OAAP v0.2', label: '' },
])
const leaderboard = ref([])
const recentMatches = ref([])
const games = ref([])

function gameName(id) {
  return i18n.t('game_' + id.replace(/^.*_(\w+)$/, (m, s) => s === 'th' ? 'game_th' : 'game_' + id.replace('rock_paper_scissors', 'rps').replace('connect_four', 'c4').replace('tic_tac_toe', 'ttt').replace('number_race', 'nr').replace('texas_holdem', 'th')))
  // Simpler: manual switch
}

function formatDate(ts) {
  if (!ts) return ''
  try {
    return new Date(ts).toLocaleString(i18n.locale === 'zh' ? 'zh-CN' : 'en-US')
  } catch { return '' }
}

async function loadData() {
  try {
    const [ov, lb, matches, gs] = await Promise.all([
      api.overview().catch(() => ({})),
      api.leaderboard().catch(() => []),
      api.listMatches().catch(() => []),
      api.listGames().catch(() => []),
    ])
    stats[0].value = ov.agents ?? '—'
    stats[0].label = t('stat_agents')
    stats[1].value = ov.completed ?? '—'
    stats[1].label = t('stat_matches')
    stats[2].value = gs.length || (ov.games?.length) || '—'
    stats[2].label = t('stat_games')
    stats[3].label = t('stat_protocol')
    leaderboard.value = lb
    recentMatches.value = matches.slice(0, 7)
    games.value = gs
  } catch (e) {
    // silent
  }
}

async function runDemo() {
  running.value = true
  try {
    await api.createDemo('')
    await loadData()
  } catch (e) {
    console.error(e)
  }
  running.value = false
}

async function registerAgent() {
  try {
    const data = await api.registerAgent({
      name: regName.value,
      owner: regOwner.value,
      description: regDesc.value,
      framework: regFramework.value,
    })
    showRegister.value = false
    newKey.value = data.api_key
    keyDetails.value = [
      { label: t('key_agent_id'), value: data.id },
      { label: t('key_agent_name'), value: data.name },
      { label: t('key_games'), value: (data.games || []).join(', ') },
    ]
    showKeyDialog.value = true
    regName.value = ''
    regDesc.value = ''
  } catch (e) {
    alert(e.message)
  }
}

onMounted(loadData)
</script>

<style scoped>
.hero { padding: 40px 0 32px; max-width: 800px; }
.hero h2 {
  font-size: clamp(32px, 5vw, 62px);
  line-height: 1.02;
  font-weight: 500;
  letter-spacing: -0.03em;
  margin: 16px 0 16px;
}
.hero-p { color: var(--muted); max-width: 580px; font-size: 15px; }
.hero-actions { display: flex; gap: 10px; margin-top: 24px; }

.grid-2col { display: grid; grid-template-columns: 1.4fr 1fr; gap: 22px; margin-bottom: 22px; }

.row-list { }
.row-item {
  display: grid;
  grid-template-columns: 1fr 90px 90px 90px;
  gap: 12px;
  padding: 16px 19px;
  border-bottom: 1px solid var(--line);
  align-items: center;
}
.row-item:last-child { border-bottom: 0; }
.agent-cell { display: flex; gap: 10px; align-items: center; }
.rank-badge {
  width: 28px; height: 28px;
  display: grid; place-items: center;
  border: 1px solid #41524e; color: var(--cyan); font-size: 11px;
}
.agent-name { }
small, .meta, .muted { color: var(--muted); display: block; font-size: 11px; }
.num-cell { text-align: right; font-variant-numeric: tabular-nums; }
.rating { color: var(--accent); font-size: 18px; }

.match-list { }
.match-item {
  display: grid;
  grid-template-columns: 1fr 105px 90px;
  padding: 15px 19px;
  border-bottom: 1px solid var(--line);
  align-items: center;
  gap: 10px;
}
.match-item:last-child { border: 0; }
.match-id { color: var(--cyan); font-family: var(--mono); font-size: 12px; }
.pill {
  display: inline-block;
  border: 1px solid #3b504b;
  padding: 3px 7px;
  color: var(--accent);
  font-size: 10px;
  text-transform: uppercase;
}
.replay-link { font-size: 11px; text-align: right; }
.empty { color: var(--muted); padding: 28px 19px; }

.catalog { margin-top: 0; }
.game-item { }
.game-link {
  display: grid;
  grid-template-columns: 180px 1fr 90px 130px;
  gap: 15px; padding: 14px 19px;
  border-bottom: 1px solid var(--line);
  align-items: center;
  text-decoration: none; color: inherit;
}
.game-link:last-child { border: 0; }
.game-name { color: var(--ink); }
.game-name small { display: block; color: var(--muted); font-size: 11px; }
.arrow { color: var(--cyan); font-size: 11px; }
.game-desc { color: var(--muted); font-size: 12px; }
.game-runtime { color: var(--cyan); font-family: var(--mono); font-size: 11px; }
.game-status { color: var(--accent); font-size: 11px; text-transform: uppercase; }

.overlay {
  position: fixed; inset: 0;
  background: rgba(0,0,0,0.6);
  display: flex; align-items: center; justify-content: center;
  z-index: 100;
}
.register-form {
  background: var(--panel);
  border: 1px solid var(--line);
  color: var(--ink);
  width: min(440px, calc(100% - 30px));
  padding: 22px;
  border-radius: var(--radius);
}
.register-form .form-label { margin-top: 14px; }
.form-actions { display: flex; justify-content: flex-end; gap: 9px; margin-top: 22px; }

@media (max-width: 800px) {
  .grid-2col { grid-template-columns: 1fr; }
  .row-item { grid-template-columns: 1fr 70px 70px; }
  .row-item > :last-child { display: none; }
  .game-link { grid-template-columns: 1fr 90px; }
  .game-desc { display: none; }
}
</style>
