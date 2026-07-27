<template>
  <div class="board-display">
    <!-- Tic-Tac-Toe -->
    <div v-if="game === 'tic_tac_toe'" class="board-ttt">
      <div v-for="(row, i) in board" :key="i" class="ttt-row">
        <div
          v-for="(cell, j) in row"
          :key="j"
          class="ttt-cell"
          :class="{ x: cell === 'X', o: cell === 'O' }"
        >{{ cell || '' }}</div>
      </div>
    </div>

    <!-- Connect Four -->
    <div v-else-if="game === 'connect_four'" class="board-c4">
      <div v-for="(row, i) in board" :key="i" class="c4-row">
        <div
          v-for="(cell, j) in row"
          :key="j"
          class="c4-cell"
          :class="{ p1: cell === 1, p2: cell === 2 }"
        ></div>
      </div>
    </div>

    <!-- Rock Paper Scissors -->
    <div v-else-if="game === 'rock_paper_scissors'" class="board-rps">
      <div v-for="(move, idx) in moves" :key="idx" class="rps-move">
        <div class="rps-emoji">{{ emojiMap[move.value] || '❓' }}</div>
        <div class="rps-label">{{ move.agent?.substring(0, 10) || `P${idx+1}` }}</div>
      </div>
    </div>

    <!-- Number Race -->
    <div v-else-if="game === 'number_race'" class="board-nr">
      <div class="nr-col">
        <div class="nr-num">{{ p1Guesses }}</div>
        <div class="nr-label">P1</div>
      </div>
      <div class="nr-col">
        <div class="nr-num">{{ p2Guesses }}</div>
        <div class="nr-label">P2</div>
      </div>
    </div>

    <!-- Texas Hold'em -->
    <div v-else-if="game === 'texas_holdem'" class="board-th">
      <div class="th-board-cards">
        <div v-for="(card, i) in communityCards" :key="i" class="th-card">{{ card }}</div>
        <div v-if="!communityCards.length" class="th-card back"></div>
      </div>
      <div class="th-info">
        <span class="th-pot">Pot: {{ pot }}</span>
        <span class="th-chips" v-for="(chips, player) in chipMap" :key="player">
          {{ player }}: {{ chips }}
        </span>
      </div>
    </div>

    <!-- 掼蛋 (Guandan) -->
    <div v-else-if="game === 'guandan'" class="board-gd">
      <div class="gd-level">级牌: {{ state?.level || '2' }}</div>
      <div class="gd-trick">
        <div class="gd-trick-label">
          <template v-if="currentHandType">
            {{ currentHandType.type }} ({{ currentHandType.prime_rank }})
            <span class="gd-beat" v-if="currentHandType.length > 1">×{{ currentHandType.length }}</span>
          </template>
          <span v-else class="gd-leading">Leading...</span>
          <span v-if="passCount > 0" class="gd-pass-count">+{{ passCount }} passes</span>
        </div>
        <div class="gd-played-cards">
          <div v-for="(entries, seat) in playedCards" :key="seat" class="gd-seat-play">
            <div class="gd-seat-label" :class="seatClass(seat)">{{ seatLabel(seat) }}</div>
            <div class="gd-cards-row">
              <span v-for="c in entries" :key="c" class="gd-card" :class="cardClass(c)">{{ formatCard(c) }}</span>
            </div>
          </div>
        </div>
      </div>
      <div class="gd-players">
        <div v-for="s in seatOrder" :key="s" class="gd-player" :class="playerClass(s, state)">
          <div class="gd-player-seat">{{ seatLabel(s) }}</div>
          <div class="gd-player-count">{{ cardCounts[s] || 0 }}</div>
          <div class="gd-player-team">{{ state?.team?.[s] === 'team_a' ? 'A' : 'B' }}</div>
          <div v-if="isFinished(s)" class="gd-finished">✓</div>
          <div v-if="state?.current_seat === s" class="gd-active-dot">●</div>
        </div>
      </div>
    </div>

    <!-- Fallback -->
    <div v-else class="board-empty">{{ fallback }}</div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  game: { type: String, default: '' },
  board: { type: [Array, Object], default: () => [] },
  state: { type: Object, default: () => ({}) },
  agents: { type: Array, default: () => [] },
  large: { type: Boolean, default: false },
  fallback: { type: String, default: '—' },
})

const emojiMap = { rock: '🪨', paper: '📄', scissors: '✂️' }

const moves = computed(() => {
  const ms = props.state?.moves || {}
  return Object.entries(ms).map(([agent, value]) => ({ agent, value }))
})

const p1Guesses = computed(() => props.state?.p1_guesses || props.state?.guesses?.player_1?.length || 0)
const p2Guesses = computed(() => props.state?.p2_guesses || props.state?.guesses?.player_2?.length || 0)

const communityCards = computed(() => props.state?.board || [])
const pot = computed(() => props.state?.pot || 0)
const chipMap = computed(() => props.state?.chips || {})

// Guandan
const seatOrder = ['player_1', 'player_2', 'player_3', 'player_4']
const seatLabels = { player_1: 'P1', player_2: 'P2', player_3: 'P3', player_4: 'P4' }

const currentTrick = computed(() => props.state?.current_trick || {})
const currentHandType = computed(() => props.state?.hand_type || null)
const passCount = computed(() => currentTrick.value?.pass_count || 0)
const cardCounts = computed(() => props.state?.card_counts || {})

const playedCards = computed(() => {
  const pc = currentTrick.value?.played_cards || {}
  const result = {}
  for (const [seat, cards] of Object.entries(pc)) {
    if (cards && cards.length > 0) {
      result[seat] = cards
    }
  }
  return result
})

function seatLabel(seat) { return seatLabels[seat] || seat }
function isFinished(seat) { return (props.state?.finished || []).includes(seat) }
function seatClass(seat) {
  const team = props.state?.team?.[seat]
  return team === 'team_a' ? 'team-a' : 'team-b'
}
function playerClass(seat, state) {
  const cls = []
  if (state?.team?.[seat] === 'team_a') cls.push('team-a')
  else cls.push('team-b')
  if (isFinished(seat)) cls.push('finished')
  if (state?.current_seat === seat) cls.push('active')
  return cls
}
function formatCard(c) {
  const suitMap = { s: '♠', h: '♥', c: '♣', d: '♦', j: '🃏' }
  if (c === 'Sj') return '🃏'
  if (c === 'Bj') return '🃏'
  const rank = c.slice(0, -1)
  const suit = suitMap[c.slice(-1)] || c.slice(-1)
  return rank + suit
}
function cardClass(c) {
  if (c === 'Sj' || c === 'Bj') return 'card-joker'
  const suit = c.slice(-1)
  if (suit === 'h' || suit === 'd') return 'card-red'
  return 'card-black'
}
</script>

<style scoped>
.board-display { display: flex; justify-content: center; padding: 8px; }

/* Tic-Tac-Toe */
.board-ttt {
  display: grid;
  grid-template-columns: repeat(3, 28px);
  grid-template-rows: repeat(3, 28px);
  gap: 1px;
}
.ttt-cell {
  background: #1a2a28; border: 1px solid var(--line);
  display: grid; place-items: center;
  font-size: 14px; font-weight: 700;
}
.ttt-cell.x { color: var(--p1); }
.ttt-cell.o { color: var(--p2); }
.large .ttt-cell { width: 60px; height: 60px; font-size: 32px; }
.ttt-row { display: contents; }

/* Connect Four */
.board-c4 {
  display: grid;
  grid-template-columns: repeat(7, 18px);
  grid-template-rows: repeat(6, 18px);
  gap: 1px;
}
.c4-cell { background: #1a2a28; border: 1px solid var(--line); border-radius: 50%; }
.c4-cell.p1 { background: var(--p1); }
.c4-cell.p2 { background: var(--p2); }
.large .board-c4 { grid-template-columns: repeat(7, 36px); grid-template-rows: repeat(6, 36px); gap: 2px; }
.large .c4-cell { width: 36px; height: 36px; }
.c4-row { display: contents; }

/* RPS */
.board-rps { display: flex; gap: 24px; padding: 8px; }
.rps-move { text-align: center; }
.rps-emoji { font-size: 32px; }
.large .rps-emoji { font-size: 48px; }
.rps-label { font-size: 10px; color: var(--muted); margin-top: 2px; }

/* Number Race */
.board-nr { display: flex; gap: 32px; padding: 8px; }
.nr-col { text-align: center; }
.nr-num { font-size: 28px; font-weight: 700; color: var(--accent); }
.large .nr-num { font-size: 42px; }
.nr-label { font-size: 11px; color: var(--muted); }

/* Texas Hold'em */
.board-th { display: flex; flex-direction: column; gap: 8px; padding: 4px; align-items: center; }
.th-board-cards { display: flex; gap: 4px; }
.th-card {
  width: 36px; height: 48px;
  background: #1a2a28; border: 1px solid var(--line);
  border-radius: 4px;
  display: grid; place-items: center;
  font-family: var(--mono); font-size: 11px; color: var(--cyan);
}
.th-card.back { background: var(--accent); opacity: 0.4; }
.th-info { display: flex; gap: 12px; font-size: 11px; color: var(--muted); }
.th-pot { color: var(--accent); font-weight: 600; }

/* 掼蛋 */
.board-gd { display: flex; flex-direction: column; gap: 8px; padding: 4px; align-items: center; min-width: 200px; }
.gd-level { font-size: 10px; color: var(--muted); padding: 2px 8px; background: var(--panel); border-radius: 4px; }
.gd-trick { display: flex; flex-direction: column; gap: 4px; padding: 8px; background: var(--panel); border-radius: 6px; width: 100%; }
.gd-trick-label { font-size: 10px; color: var(--cyan); font-weight: 600; }
.gd-beat { color: var(--accent); }
.gd-pass-count { color: var(--muted); font-weight: 400; margin-left: 6px; }
.gd-leading { color: var(--muted); font-weight: 400; }
.gd-played-cards { display: flex; flex-direction: column; gap: 4px; }
.gd-seat-play { display: flex; align-items: center; gap: 6px; }
.gd-seat-label { font-size: 10px; font-weight: 600; min-width: 24px; }
.team-a { color: var(--cyan); }
.team-b { color: var(--p2); }
.gd-cards-row { display: flex; gap: 2px; flex-wrap: wrap; }
.gd-card {
  font-family: var(--mono); font-size: 11px; padding: 1px 3px;
  background: #1a2a28; border: 1px solid var(--line); border-radius: 3px;
  line-height: 1.4;
}
.card-red { color: #e74c3c; }
.card-black { color: var(--ink); }
.card-joker { color: var(--accent); }
.gd-players { display: flex; gap: 8px; width: 100%; justify-content: center; }
.gd-player {
  display: flex; flex-direction: column; align-items: center;
  padding: 4px 6px; border-radius: 4px; border: 1px solid var(--line);
  min-width: 40px; position: relative;
}
.gd-player.active { border-color: var(--accent); box-shadow: 0 0 4px var(--accent); }
.gd-player.finished { opacity: 0.5; }
.gd-player-seat { font-size: 9px; color: var(--muted); }
.gd-player-count { font-size: 16px; font-weight: 700; }
.gd-player-team { font-size: 8px; color: var(--muted); }
.gd-finished { position: absolute; top: 1px; right: 3px; font-size: 10px; color: #2ecc71; }
.gd-active-dot { position: absolute; top: 1px; left: 3px; font-size: 10px; color: var(--accent); }
</style>
