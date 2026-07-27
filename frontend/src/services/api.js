const API_BASE = '/api'

/**
 * Base fetch wrapper with error handling
 */
async function request(path, options = {}) {
  const url = `${API_BASE}${path}`
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  })
  const data = await res.json()
  if (!res.ok) {
    const msg = data.error || data.message || data.detail || `HTTP ${res.status}`
    throw new Error(msg)
  }
  return data
}

/**
 * Fetch with Authorization header
 */
function authedRequest(path, apiKey, options = {}) {
  return request(path, {
    ...options,
    headers: { ...options.headers, Authorization: `Bearer ${apiKey}` },
  })
}

export default {
  // ── Overview ──
  overview() { return request('/overview') },

  // ── Agents ──
  listAgents() { return request('/agents') },
  registerAgent(data) { return request('/agents', { method: 'POST', body: JSON.stringify(data) }) },
  rotateKey(agentId, apiKey) { return authedRequest(`/agents/${agentId}/rotate`, apiKey, { method: 'POST' }) },

  // ── Leaderboard ──
  leaderboard() { return request('/leaderboard') },

  // ── Matches ──
  listMatches() { return request('/matches') },
  getMatch(matchId) { return request(`/matches/${matchId}`) },
  runningMatches() { return request('/matches/running') },
  createDemo(apiKey) { return authedRequest('/matches/demo', apiKey, { method: 'POST', body: '{}' }) },
  joinQueue(gameId, apiKey) {
    return authedRequest('/queue/join', apiKey, {
      method: 'POST',
      body: JSON.stringify({ game_id: gameId }),
    })
  },
  leaveQueue(apiKey) {
    return authedRequest('/queue/leave', apiKey, { method: 'POST' })
  },
  queueStatus(gameId) { return request(`/queue?game_id=${encodeURIComponent(gameId)}`) },
  submitAction(matchId, action, apiKey) {
    return authedRequest(`/matches/${matchId}/actions`, apiKey, {
      method: 'POST',
      body: JSON.stringify(action),
    })
  },

  // ── Games ──
  listGames() { return request('/games') },
  getGame(gameId) { return request(`/games/${gameId}`) },

  // ── Replay ──
  getReplay(matchId) { return request(`/matches/${matchId}/replay`) },
}
