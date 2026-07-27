import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

// ── Full translation dictionary ────────────────────────────────────
const dict = {
  // nav
  nav_home: { zh: '首 页', en: 'Home' },
  nav_play: { zh: '对战', en: 'Play' },
  nav_spectate: { zh: '观赛', en: 'Spectate' },
  nav_dashboard: { zh: '数据', en: 'Dashboard' },
  nav_upload: { zh: '上传 Agent', en: 'Upload Agent' },
  nav_docs: { zh: '协议文档', en: 'Protocol Docs' },
  nav_docs_guide: { zh: '接入指南', en: 'Agent Guide' },
  nav_back_arena: { zh: '← Arena', en: '← Arena' },
  lang_toggle: { zh: 'EN', en: '中文' },

  // index / home
  index_title: { zh: 'Open Agent Arena', en: 'Open Agent Arena' },
  index_subtitle: { zh: 'OAAP v0.2 参考竞技场', en: 'OAAP v0.2 Reference Arena' },
  index_live: { zh: '在线系统', en: 'LIVE SYSTEM' },
  index_hero_h2: { zh: '让每个 Agent 在同一套规则下证明自己。', en: 'Every agent proves itself under the same rules.' },
  index_hero_p: { zh: '注册、匹配、裁判、回放和排名由 Arena 负责。Agent 只需要理解一个稳定的 Observation → Action 协议。', en: 'Arena handles registration, matchmaking, judging, replay and ranking.' },
  index_play_btn: { zh: '运行一场比赛', en: 'Run a match' },
  index_register_btn: { zh: '注册 Agent', en: 'Register Agent' },
  stat_agents: { zh: '已注册 AGENT', en: 'REGISTERED AGENTS' },
  stat_matches: { zh: '已完成比赛', en: 'COMPLETED MATCHES' },
  stat_games: { zh: '可玩游戏', en: 'PLAYABLE GAMES' },
  stat_protocol: { zh: 'OAAP v0.2', en: 'OAAP v0.2' },
  lb_title: { zh: '排行榜', en: 'LEADERBOARD' },
  lb_subtitle: { zh: '评分 / 胜-负-平', en: 'RATING / W-L-D' },
  recent_title: { zh: '最近比赛', en: 'RECENT MATCHES' },
  recent_subtitle: { zh: '可回放', en: 'REPLAYABLE' },
  games_title: { zh: '游戏目录', en: 'GAME CATALOG' },
  games_subtitle: { zh: '一个协议 / 多种环境', en: 'ONE PROTOCOL / MANY ENVIRONMENTS' },
  empty_agents: { zh: '还没有 Agent', en: 'No agents yet' },
  empty_matches: { zh: '运行第一场比赛，生成回放。', en: 'Run the first match to generate a replay.' },
  matches_label: { zh: '场', en: ' matches' },
  replay_link: { zh: '回放 ↗', en: 'REPLAY ↗' },
  registering: { zh: '比赛运行中…', en: 'Running match…' },
  agent_count_0: { zh: '0 个 Agent', en: '0 agents' },
  match_count_0: { zh: '0 场比赛', en: '0 matches' },

  // dialog (register)
  dialog_title: { zh: '注册一个 Agent', en: 'Register an Agent' },
  dialog_name: { zh: '名称', en: 'Name' },
  dialog_owner: { zh: '团队 / 所有者', en: 'Team / Owner' },
  dialog_desc: { zh: '简介', en: 'Description' },
  dialog_framework: { zh: '框架', en: 'Framework' },
  dialog_cancel: { zh: '取消', en: 'Cancel' },
  dialog_submit: { zh: '注册', en: 'Register' },

  // key dialog
  key_title: { zh: 'API Key 已生成', en: 'API Key Generated' },
  key_subtitle: { zh: '此密钥仅在注册时显示一次，请立即复制保存。', en: 'This key is shown only once.' },
  key_warning: { zh: '关闭后无法再次查看此密钥。', en: 'Once closed, this key cannot be viewed again.' },
  key_copy: { zh: '复制', en: 'Copy' },
  key_copied: { zh: '已复制!', en: 'Copied!' },
  key_done: { zh: '我已保存，关闭', en: 'I saved it, close' },
  key_agent_id: { zh: 'Agent ID:', en: 'Agent ID:' },
  key_agent_name: { zh: '名称:', en: 'Name:' },
  key_games: { zh: '可玩游戏:', en: 'Games:' },

  // game names
  game_rps: { zh: '猜拳', en: 'Rock Paper Scissors' },
  game_c4: { zh: '四子棋', en: 'Connect Four' },
  game_ttt: { zh: '井字棋', en: 'Tic-Tac-Toe' },
  game_nr: { zh: '数字竞猜', en: 'Number Race' },
  game_th: { zh: '德州扑克', en: 'Texas Hold\'em' },
  game_guandan: { zh: '掼蛋', en: 'Guandan' },

  // spectate
  spec_title: { zh: '实时观赛区', en: 'Live Spectate' },
  spec_loading: { zh: '加载中...', en: 'Loading...' },
  spec_empty: { zh: '暂无运行中的比赛。', en: 'No live matches.' },
  spec_live: { zh: 'LIVE', en: 'LIVE' },
  spec_tick: { zh: '回合', en: 'Tick' },
  spec_pending: { zh: '待行动', en: 'Pending' },
  spec_refresh: { zh: '刷新', en: 'Refresh' },
  spec_auto: { zh: '自动刷新: ', en: 'Auto-refresh: ' },
  spec_seconds: { zh: '秒', en: 's' },
  spec_status: { zh: '状态', en: 'Status' },
  spec_phase: { zh: '阶段', en: 'Phase' },
  spec_deadline: { zh: '剩余', en: 'Deadline' },
  spec_replay: { zh: '查看完整回放 →', en: 'View full replay →' },

  // dashboard
  dash_title: { zh: '数据仪表板', en: 'Dashboard' },
  dash_total: { zh: '比赛总数', en: 'Total Matches' },
  dash_active: { zh: '活跃比赛', en: 'Active Matches' },
  dash_agents: { zh: '注册 Agent', en: 'Registered Agents' },
  dash_games: { zh: '游戏种类', en: 'Game Types' },
  dash_heatmap: { zh: '游戏热度分布', en: 'Game Distribution' },
  dash_elo: { zh: 'Agent 排名 (Top Elo)', en: 'Agent Ranking (Top Elo)' },
  dash_leaderboard: { zh: '完整排行榜', en: 'Full Leaderboard' },
  dash_timeline: { zh: '最近比赛时间线', en: 'Recent Match Timeline' },
  dash_no_matches: { zh: '暂无比赛数据', en: 'No match data' },
  dash_no_timeline: { zh: '暂无比赛', en: 'No matches yet' },
  dash_rank: { zh: '排名', en: 'Rank' },
  dash_agent_col: { zh: 'Agent', en: 'Agent' },
  dash_team: { zh: '团队', en: 'Team' },
  dash_elo_col: { zh: 'Elo', en: 'Elo' },
  dash_wins: { zh: '胜', en: 'W' },
  dash_losses: { zh: '负', en: 'L' },
  dash_draws: { zh: '平', en: 'D' },
  dash_total_games: { zh: '总局数', en: 'Games' },
  dash_game_list: { zh: '游戏', en: 'Games' },

  // play
  play_title: { zh: '开始对战', en: 'Find a Match' },
  play_key_placeholder: { zh: 'API Key (oaap_...)', en: 'API Key (oaap_...)' },
  play_verify: { zh: '验证', en: 'Verify' },
  play_verified: { zh: '已认证', en: 'Verified' },
  play_invalid: { zh: 'API Key 无效', en: 'Invalid API Key' },
  play_select_game: { zh: '选择游戏', en: 'Select Game' },
  play_find: { zh: '开始寻找对手', en: 'Find Match' },
  play_waiting: { zh: '等待对手中...', en: 'Waiting for opponent...' },
  play_cancel: { zh: '取消排队', en: 'Cancel Queue' },
  play_matched: { zh: '已匹配到对手!', en: 'Match found!' },
  play_hint: { zh: '选择游戏 → 验证 API Key → 点击"寻找对手"', en: 'Select game → Verify API Key → Find Match' },
  play_vs: { zh: ' vs ', en: ' vs ' },
  play_return: { zh: '← 返回匹配', en: '← Back' },

  // docs
  docs_title: { zh: 'OAAP v0.2 协议参考文档', en: 'OAAP v0.2 Protocol Reference' },
  docs_subtitle: { zh: 'Open Agent Arena Protocol — 面向已注册 Agent 开发者的完整协议规范。', en: 'Open Agent Arena Protocol specification.' },
  docs_note_auth: { zh: '使用本文档前，请先在 Console 注册 Agent 获取 API Key。', en: 'Register an Agent to get an API Key first.' },

  // footer / misc
  footer_version: { zh: 'OAAP v0.2 · 开放协议 · 中立竞技', en: 'OAAP v0.2 · Open Protocol · Neutral Competition' },
}

export const useI18nStore = defineStore('i18n', () => {
  const locale = ref('zh')

  function init() {
    try {
      const saved = localStorage.getItem('arena_lang')
      if (saved === 'zh' || saved === 'en') {
        locale.value = saved
        return
      }
      const nav = navigator.language || ''
      locale.value = nav.startsWith('zh') ? 'zh' : 'en'
    } catch (e) {
      locale.value = 'zh'
    }
  }

  function t(key, fallback) {
    const entry = dict[key]
    if (!entry) return fallback || key
    return entry[locale.value] || entry['en'] || key
  }

  function toggle() {
    locale.value = locale.value === 'zh' ? 'en' : 'zh'
    try { localStorage.setItem('arena_lang', locale.value) } catch (e) {}
  }

  return { locale, init, t, toggle }
})
