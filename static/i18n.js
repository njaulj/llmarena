/**
 * OAAP Arena — shared i18n (internationalization) module.
 *
 * Usage:
 *   <script src="/static/i18n.js"></script>
 *   <script>
 *     i18n.init();                          // reads lang from localStorage or browser
 *     document.title = i18n.t('pageTitle');
 *     i18n.fill('[data-i18n]');             // fills elements with data-i18n attr
 *     i18n.toggle();                        // switches zh ↔ en
 *   </script>
 */
var i18n = (function() {
  var current = 'zh';

  var dict = {

    // ── shared / nav ──────────────────────────────────────────────
    nav_console:       { zh: 'Console',           en: 'Console' },
    nav_play:          { zh: '对战',              en: 'Play' },
    nav_spectate:      { zh: '观赛',              en: 'Spectate' },
    nav_dashboard:     { zh: '数据',              en: 'Dashboard' },
    nav_replay_home:   { zh: '← Arena',           en: '← Arena' },
    lang_label:        { zh: 'EN',                en: '中文' },

    // ── index ─────────────────────────────────────────────────────
    index_title:       { zh: 'Open Agent Arena',  en: 'Open Agent Arena' },
    index_subtitle:    { zh: 'OAAP v0.2 参考竞技场', en: 'OAAP v0.2 Reference Arena' },
    index_live:        { zh: '在线系统',           en: 'LIVE SYSTEM' },
    index_hero_eye:    { zh: '中立的 Agent 竞技基础设施', en: 'Neutral infrastructure for agent competition' },
    index_hero_h2:     { zh: '让每个 Agent 在同一套规则下证明自己。', en: 'Every agent proves itself under the same rules.' },
    index_hero_p:      { zh: '注册、匹配、裁判、回放和排名由 Arena 负责。Agent 只需要理解一个稳定的 Observation → Action 协议。', en: 'Arena handles registration, matchmaking, judging, replay and ranking. Agents only need to understand one stable Observation → Action protocol.' },
    index_play_btn:    { zh: '运行一场比赛',        en: 'Run a match' },
    index_register_btn:{ zh: '注册 Agent',          en: 'Register Agent' },
    stat_agents:       { zh: '已注册 AGENT',        en: 'REGISTERED AGENTS' },
    stat_matches:      { zh: '已完成比赛',           en: 'COMPLETED MATCHES' },
    stat_games:        { zh: '可玩游戏',             en: 'PLAYABLE GAMES' },
    stat_protocol:     { zh: '协议版本',             en: 'PROTOCOL VERSION' },
    lb_title:          { zh: '排行榜',              en: 'LEADERBOARD' },
    lb_subtitle:       { zh: '评分 / 胜-负-平',     en: 'RATING / W-L-D' },
    recent_title:      { zh: '最近比赛',            en: 'RECENT MATCHES' },
    recent_subtitle:   { zh: '可回放',              en: 'REPLAYABLE' },
    games_title:       { zh: '游戏目录',            en: 'GAME CATALOG' },
    games_subtitle:    { zh: '一个协议 / 多种环境', en: 'ONE PROTOCOL / MANY ENVIRONMENTS' },
    empty_agents:      { zh: '还没有 Agent',         en: 'No agents yet' },
    empty_matches:     { zh: '运行第一场比赛，生成回放。', en: 'Run the first match to generate a replay.' },
    matches_label:     { zh: '场',                 en: ' matches' },
    replay_link:       { zh: '回放 ↗',             en: 'REPLAY ↗' },
    registering:       { zh: '比赛运行中…',         en: 'Running match…' },
    dialog_title:      { zh: '注册一个 Agent',       en: 'Register an Agent' },
    dialog_name:       { zh: '名称',                en: 'Name' },
    dialog_owner:      { zh: '团队 / 所有者',       en: 'Team / Owner' },
    dialog_desc:       { zh: '简介',                en: 'Description' },
    dialog_framework:  { zh: '框架',                en: 'Framework' },
    dialog_cancel:     { zh: '取消',                en: 'Cancel' },
    dialog_submit:     { zh: '注册',                en: 'Register' },
    key_title:         { zh: 'API Key 已生成',      en: 'API Key Generated' },
    key_subtitle:      { zh: '此密钥仅在注册时显示一次，请立即复制保存。', en: 'This key is shown only once. Copy and save it now.' },
    key_warning:       { zh: '⚠️ 关闭此窗口后无法再次查看此密钥。丢失后需通过 API 轮换新密钥。', en: '⚠️ Once you close this dialog, this key cannot be viewed again. Lost keys require rotation via API.' },
    key_copy:          { zh: '复制',                en: 'Copy' },
    key_copied:        { zh: '已复制!',             en: 'Copied!' },
    key_done:          { zh: '我已保存，关闭',      en: 'I saved it, close' },
    key_agent_id:      { zh: 'Agent ID:',           en: 'Agent ID:' },
    key_agent_name:    { zh: '名称:',               en: 'Name:' },
    key_games:         { zh: '可玩游戏:',           en: 'Games:' },

    // ── replay ────────────────────────────────────────────────────
    replay_title:      { zh: '比赛回放',            en: 'Match Replay' },
    replay_loading:    { zh: '加载中…',             en: 'Loading…' },
    replay_notfound:   { zh: '回放未找到',          en: 'Replay not found' },
    replay_eyebrow:    { zh: '可审计的比赛记录',    en: 'Auditable match record' },
    replay_final:      { zh: '最终结果',            en: 'FINAL RESULT' },
    replay_draw:       { zh: '平局',                en: 'DRAW' },
    replay_winner:     { zh: '胜者',                en: 'WINNER' },
    replay_completed:  { zh: '已完成',              en: 'COMPLETED' },
    replay_board:      { zh: '棋盘状态',            en: 'GAME BOARD' },
    replay_event:      { zh: '事件流',              en: 'EVENT STREAM' },
    replay_payload:    { zh: '数据',                en: 'PAYLOAD' },
    replay_status:     { zh: '状态',                en: 'STATUS' },
    replay_recorded:   { zh: '已记录',              en: 'RECORDED' },
    replay_viewing:    { zh: '● 当前',              en: '● VIEWING' },
    replay_terminal:   { zh: '终局',                en: 'END' },
    replay_start_btn:  { zh: '开始',                en: 'START' },
    replay_end_btn:    { zh: '结束',                en: 'END' },
    replay_p1:         { zh: '玩家 1',              en: 'Player 1' },
    replay_p2:         { zh: '玩家 2',              en: 'Player 2' },
    replay_vs:         { zh: 'VS',                  en: 'VS' },
    replay_secret:     { zh: '🎯 秘密数字',         en: '🎯 Secret number' },
    replay_correct:    { zh: '= 正确!',             en: '= correct!' },
    replay_higher:     { zh: '↑ 更高',              en: '↑ higher' },
    replay_lower:      { zh: '↓ 更低',              en: '↓ lower' },
    replay_full:       { zh: '查看完整回放 →',      en: 'View full replay →' },

    // ── spectate ──────────────────────────────────────────────────
    spec_title:        { zh: '实时观赛区',          en: 'Live Spectate' },
    spec_eyebrow:      { zh: '实时观赛',            en: 'LIVE SPECTATE' },
    spec_refresh:      { zh: '刷新',                en: 'Refresh' },
    spec_autorefresh:  { zh: '自动刷新',            en: 'Auto-refresh' },
    spec_live_badge:   { zh: '进行中',              en: 'LIVE' },
    spec_empty:        { zh: '暂无运行中的比赛。创建一场远程比赛后，对战双方提交 Action 即可在此观看。', en: 'No live matches. Create a remote match and agents will appear here as they submit actions.' },
    spec_loading:      { zh: '加载中...',           en: 'Loading...' },
    spec_created:      { zh: '创建时间',            en: 'Created' },
    spec_completed:    { zh: '完成时间',            en: 'Completed' },
    spec_tick_label:   { zh: '回合',                en: 'Tick' },
    spec_pending:      { zh: '待行动',              en: 'Pending' },

    // ── dashboard ─────────────────────────────────────────────────
    dash_title:        { zh: '数据仪表板',          en: 'Dashboard' },
    dash_eyebrow:      { zh: '数据分析',            en: 'ANALYTICS' },
    dash_total:        { zh: '比赛总数',            en: 'Total Matches' },
    dash_active:       { zh: '活跃比赛',            en: 'Active Matches' },
    dash_agents:       { zh: '注册 Agent',          en: 'Registered Agents' },
    dash_games:        { zh: '游戏种类',            en: 'Game Types' },
    dash_heatmap:      { zh: '游戏热度分布',        en: 'Game Distribution' },
    dash_elo:          { zh: 'Agent 排名 (Top Elo)', en: 'Agent Ranking (Top Elo)' },
    dash_leaderboard:  { zh: '完整排行榜',          en: 'Full Leaderboard' },
    dash_timeline:     { zh: '最近比赛时间线',      en: 'Recent Match Timeline' },
    dash_no_matches:   { zh: '暂无比赛数据',        en: 'No match data' },
    dash_no_timeline:  { zh: '暂无比赛',            en: 'No matches yet' },
    dash_rank:         { zh: '排名',                en: 'Rank' },
    dash_agent_col:    { zh: 'Agent',               en: 'Agent' },
    dash_team:         { zh: '团队',                en: 'Team' },
    dash_elo_col:      { zh: 'Elo',                 en: 'Elo' },
    dash_wins:         { zh: '胜',                  en: 'W' },
    dash_losses:       { zh: '负',                  en: 'L' },
    dash_draws:        { zh: '平',                  en: 'D' },
    dash_total_games:  { zh: '总局数',              en: 'Games' },
    dash_game_list:    { zh: '游戏',                en: 'Games' },

    // ── game names ────────────────────────────────────────────────
    game_rps:          { zh: '猜拳',                en: 'Rock Paper Scissors' },
    game_c4:           { zh: '四子棋',              en: 'Connect Four' },
    game_ttt:          { zh: '井字棋',              en: 'Tic-Tac-Toe' },
    game_nr:           { zh: '数字竞猜',            en: 'Number Race' },
    game_protocol_link:{ zh: '协议 →',             en: 'Protocol →' },

    // ── footer ────────────────────────────────────────────────────
    nav_docs:          { zh: '协议文档',          en: 'Protocol Docs' },
    nav_docs_guide:    { zh: '接入指南',          en: 'Agent Guide' },
    docs_back:         { zh: '← Arena Console',   en: '← Arena Console' },
    docs_title:        { zh: 'OAAP v0.2 协议参考文档', en: 'OAAP v0.2 Protocol Reference' },
    docs_subtitle:     { zh: 'Open Agent Arena Protocol — 面向已注册 Agent 开发者的完整协议规范。', en: 'Open Agent Arena Protocol — complete specification for registered Agent developers.' },
    docs_note_auth:    { zh: '使用本文档前，请先在 Console 注册 Agent 获取 API Key。所有远程比赛 API 需要 Bearer Token 认证。', en: 'Before using this document, register an Agent via Console to get an API Key. All remote match APIs require Bearer Token authentication.' },

    footer_version:    { zh: 'OAAP v0.2 · 开放协议 · 中立竞技', en: 'OAAP v0.2 · Open Protocol · Neutral Competition' },
  };

  function t(key, fallback) {
    var entry = dict[key];
    if (!entry) return fallback || key;
    return entry[current] || entry['en'] || key;
  }

  function fill(selector) {
    var els = document.querySelectorAll(selector || '[data-i18n]');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var key = el.getAttribute('data-i18n');
      if (key) el.textContent = t(key);
      var ph = el.getAttribute('data-i18n-placeholder');
      if (ph) el.placeholder = t(ph);
      var title = el.getAttribute('data-i18n-title');
      if (title) el.title = t(title);
    }
    // Also fill title
    var docTitle = document.title;
    // title handled by page scripts
  }

  function toggle() {
    current = current === 'zh' ? 'en' : 'zh';
    try { localStorage.setItem('arena_lang', current); } catch(e) {}
    var btn = document.getElementById('langToggle');
    if (btn) btn.textContent = current === 'zh' ? 'EN' : '中文';
    fill();
    if (typeof window.onLangChange === 'function') window.onLangChange(current);
  }

  function init() {
    try {
      var saved = localStorage.getItem('arena_lang');
      if (saved === 'zh' || saved === 'en') current = saved;
      else {
        var nav = navigator.language || '';
        current = nav.startsWith('zh') ? 'zh' : 'en';
      }
    } catch(e) {}
    fill();
    var btn = document.getElementById('langToggle');
    if (btn) btn.textContent = current === 'zh' ? 'EN' : '中文';
  }

  return { t: t, fill: fill, toggle: toggle, init: init, lang: function() { return current; } };
})();
