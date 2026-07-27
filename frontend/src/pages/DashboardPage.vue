<template>
  <div class="dashboard">
    <h1 class="page-title">{{ t('dash_title') }}</h1>

    <StatsCard :stats="stats" />

    <div class="charts">
      <div class="chart-box">
        <h3>{{ t('dash_heatmap') }}</h3>
        <div class="bar-chart" v-if="gameDist.length">
          <div v-for="([gid, cnt]) in gameDist" :key="gid" class="bar-col">
            <div class="bar-val">{{ cnt }}</div>
            <div class="bar" :style="{ height: (cnt / maxGame * 160) + 'px' }"></div>
            <div class="bar-label">{{ gid }}</div>
          </div>
        </div>
        <div v-else class="chart-empty">{{ t('dash_no_matches') }}</div>
      </div>
      <div class="chart-box">
        <h3>{{ t('dash_elo') }}</h3>
        <div class="bar-chart" v-if="topAgents.length">
          <div v-for="a in topAgents" :key="a.id" class="bar-col">
            <div class="bar-val" style="font-size:10px">{{ a.rating }}</div>
            <div class="bar elo" :style="{ height: (a.rating / maxElo * 160) + 'px' }"></div>
            <div class="bar-label" style="font-size:9px">{{ a.name.substring(0, 10) }}</div>
          </div>
        </div>
        <div v-else class="chart-empty">{{ t('dash_no_matches') }}</div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <h3>{{ t('dash_leaderboard') }}</h3>
      </div>
      <table class="lb-table">
        <thead>
          <tr>
            <th>#</th>
            <th>{{ t('dash_agent_col') }}</th>
            <th>{{ t('dash_team') }}</th>
            <th>{{ t('dash_elo_col') }}</th>
            <th>{{ t('dash_wins') }}</th>
            <th>{{ t('dash_losses') }}</th>
            <th>{{ t('dash_draws') }}</th>
            <th>{{ t('dash_total_games') }}</th>
            <th>{{ t('dash_game_list') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(a, i) in agents" :key="a.id">
            <td class="rank">{{ i + 1 }}</td>
            <td>{{ a.name }}</td>
            <td>{{ a.owner }}</td>
            <td class="elo">{{ a.rating }}</td>
            <td>{{ a.wins }}</td>
            <td>{{ a.losses }}</td>
            <td>{{ a.draws }}</td>
            <td>{{ a.matches }}</td>
            <td>{{ (a.games || []).join(', ') }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="panel" style="margin-top:24px">
      <div class="panel-head">
        <h3>{{ t('dash_timeline') }}</h3>
      </div>
      <div class="timeline" v-if="timeline.length">
        <div v-for="m in timeline" :key="m.id" class="tl-item">
          <div class="tl-time">{{ formatDate(m.created_at) }}</div>
          <div class="tl-game">{{ m.game_id }}</div>
          <div class="tl-result">{{ resultLabel(m) }}</div>
          <div class="tl-link">
            <router-link :to="`/replay/${m.id}`">{{ t('replay_link') }}</router-link>
          </div>
        </div>
      </div>
      <div v-else class="chart-empty" style="padding:20px">{{ t('dash_no_timeline') }}</div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useI18nStore } from '../stores/i18n'
import api from '../services/api'
import StatsCard from '../components/StatsCard.vue'

const i18n = useI18nStore()
const t = (k) => i18n.t(k)

const stats = reactive([
  { key: 'total', value: '—', label: '' },
  { key: 'active', value: '—', label: '' },
  { key: 'agents', value: '—', label: '' },
  { key: 'games', value: '—', label: '' },
])

const agents = ref([])
const matches = ref([])
const gameDist = ref([])
const maxGame = ref(1)
const topAgents = ref([])
const maxElo = ref(1000)
const timeline = ref([])

function formatDate(ts) {
  if (!ts) return ''
  try {
    return new Date(ts).toLocaleString(i18n.locale === 'zh' ? 'zh-CN' : 'en-US')
  } catch { return '' }
}

function resultLabel(m) {
  if (m.status === 'completed') return m.winner_id ? 'WIN' : 'DRAW'
  return m.status.toUpperCase()
}

onMounted(async () => {
  try {
    const [ov, lb, ms, gs] = await Promise.all([
      api.overview(),
      api.leaderboard(),
      api.listMatches(),
      api.listGames(),
    ])
    stats[0].value = ov.matches ?? '—'
    stats[0].label = t('dash_total')
    stats[1].value = (ov.matches - ov.completed) ?? '—'
    stats[1].label = t('dash_active')
    stats[2].value = ov.agents ?? '—'
    stats[2].label = t('dash_agents')
    stats[3].value = gs.length || ov.games?.length || '—'
    stats[3].label = t('dash_games')

    agents.value = lb

    // Game distribution
    const dist = {}
    ms.forEach(m => { dist[m.game_id] = (dist[m.game_id] || 0) + 1 })
    const sorted = Object.entries(dist).sort((a, b) => b[1] - a[1])
    gameDist.value = sorted
    maxGame.value = Math.max(...sorted.map(e => e[1]), 1)

    // Top elo
    topAgents.value = lb.slice(0, 10)
    maxElo.value = Math.max(...topAgents.value.map(a => a.rating), 1000)

    // Timeline
    timeline.value = ms.slice(0, 30)
  } catch {}
})
</script>

<style scoped>
.charts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
  margin-bottom: 28px;
}
.chart-box {
  background: var(--panel);
  border: 1px solid var(--line);
  padding: 18px;
  border-radius: var(--radius);
}
.chart-box h3 {
  font-size: 13px;
  margin: 0 0 14px;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.bar-chart {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  padding: 20px 10px;
  height: 200px;
}
.bar-col {
  flex: 1;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  height: 100%;
}
.bar {
  width: 100%;
  max-width: 60px;
  background: var(--cyan);
  min-height: 2px;
  border-radius: 2px 2px 0 0;
  transition: height 0.4s;
}
.bar.elo { background: var(--blue); }
.bar-label { font-size: 10px; color: var(--muted); margin-top: 6px; word-break: break-word; }
.bar-val { font-size: 11px; color: var(--ink); margin-bottom: 4px; font-weight: 600; }
.chart-empty { color: var(--muted); text-align: center; padding: 40px; }

.lb-table {
  width: 100%;
  border-collapse: collapse;
}
.lb-table th {
  text-align: left;
  color: var(--muted);
  font-size: 11px;
  text-transform: uppercase;
  padding: 8px 12px;
  border-bottom: 1px solid var(--line);
}
.lb-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
}
.lb-table tr:hover td { background: #192624; }
.rank { color: var(--accent); font-weight: 600; }
.elo { color: var(--accent); font-weight: 600; }

.timeline { max-height: 300px; overflow-y: auto; }
.tl-item {
  display: flex;
  gap: 14px;
  padding: 10px 19px;
  border-bottom: 1px solid var(--line);
  align-items: center;
}
.tl-time { color: var(--muted); font-size: 11px; white-space: nowrap; min-width: 140px; }
.tl-game { color: var(--cyan); font-size: 12px; min-width: 100px; }
.tl-result { font-size: 12px; color: var(--accent); }
.tl-link { font-size: 11px; }

@media (max-width: 700px) {
  .charts { grid-template-columns: 1fr; }
}
</style>
