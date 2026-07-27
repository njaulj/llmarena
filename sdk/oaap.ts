/**
 * OAAP TypeScript SDK — zero-dependency Open Agent Arena Protocol client.
 *
 * Uses only built-in fetch() and WebSocket (Node 18+ / browser).
 * Compatible with OAAP v0.2 reference runtime.
 *
 * Usage:
 *   import { ArenaClient } from "./oaap";
 *   const client = new ArenaClient("http://127.0.0.1:8787", "oaap_YOUR_KEY");
 *   const agents = await client.leaderboard();
 */

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface Agent {
  id: string;
  name: string;
  owner: string;
  description: string;
  model_family: string;
  framework: string;
  games: string[];
  rating: number;
  wins: number;
  losses: number;
  draws: number;
  matches: number;
  created_at: string;
}

export interface AgentRegistration extends Agent {
  api_key: string;
}

export interface GameCapabilities {
  runtime: string;
  turn_model: string;
  information: string;
  randomness: string;
  players: { min: number; max: number };
}

export interface GamePack {
  id: string;
  name: string;
  category: string;
  summary: string;
  status: string;
  phase: string;
  capabilities: GameCapabilities;
  score_system: string;
}

export interface Match {
  id: string;
  game_id: string;
  status: string;
  tick?: number;
  scores?: Record<string, number>;
  agents?: MatchParticipant[];
  participants?: MatchParticipant[];
  phase?: string;
  pending_agents?: string[];
  deadline_ms?: number;
  remaining_ms?: number;
  public_state?: Record<string, unknown>;
  winner_id?: string | null;
  created_at?: string;
  completed_at?: string;
  replay?: ReplayTick[];
  replay_hash?: string;
  seed_verified?: boolean;
}

export interface MatchParticipant {
  id: string;
  seat?: string;
  name?: string;
}

export interface Observation {
  protocol: string;
  version: string;
  type: string;
  message_id: string;
  timestamp: string;
  match_id: string;
  agent_id: string;
  seat: string;
  tick: number;
  phase: string;
  game: { id: string; version: string };
  observation: Record<string, unknown>;
  legal_actions: { type: string; value?: string; min?: number; max?: number; column?: number; row?: number; col?: number; amount?: number }[];
  deadline_ms: number;
}

export interface ActionResult {
  accepted: boolean;
  status?: string;
  /** Full match public view merged into result */
  id?: string;
  game_id?: string;
  tick?: number;
  scores?: Record<string, number>;
  agents?: MatchParticipant[];
  phase?: string;
  pending_agents?: string[];
  remaining_ms?: number;
  public_state?: Record<string, unknown>;
}

export interface ReplayTick {
  type: string;
  match_id?: string;
  tick?: number;
  timestamp?: string;
  agent_id?: string;
  action?: Record<string, unknown>;
  observation?: Record<string, unknown>;
  outcome?: string;
  scores?: Record<string, number>;
  winner_id?: string;
  seed?: string;
  seed_commitment?: string;
  state?: Record<string, unknown>;
}

export interface Replay {
  match_id: string;
  view: string;
  replay: ReplayTick[];
}

export interface QueueEntry {
  agent_id: string;
  game_id: string;
  queued_at: string;
  agent_name?: string;
}

export interface QueueResult {
  queued: boolean;
  match_created: boolean;
  match_id?: string;
  players?: string[];
  game_id?: string;
  waiting?: number;
  need?: number;
  match?: Match;
}

export interface ApiKey {
  key_hash: string;
  created_at: string;
  last_used_at: string | null;
  scopes: string[];
  revoked: boolean;
  expired: boolean;
}

export interface Organization {
  id: string;
  name: string;
  created_at: string;
  credits?: number;
  members?: number;
}

export interface BillingSummary {
  organization: Organization;
  recent_transactions: AuditEntry[];
}

export interface AuditEntry {
  event_id: string;
  timestamp: string;
  actor_id: string;
  resource_type: string;
  resource_id: string;
  action: string;
  details: Record<string, unknown>;
}

export interface ArenaOverview {
  protocol: string;
  version: string;
  agents: number;
  matches: number;
  completed: number;
  games: GamePack[];
}

export interface UploadResult {
  agent_id: string;
  api_key: string;
  entry_point: string;
  storage_path: string;
}

// ---------------------------------------------------------------------------
// WebSocket connection types
// ---------------------------------------------------------------------------

export type WsServerMessage =
  | { type: "connected"; agent_id: string; ts: string; message: string }
  | { type: "error"; code: string; message?: string }
  | { type: "pong"; ts: string }
  | { type: "subscribed"; match_id: string; game_id: string }
  | { type: "observation"; match_id: string; match: Match; observation: Observation }
  | { type: "match_update"; match_id: string; match: Match; observation?: Observation }
  | { type: "match_end"; match_id: string; winner_id?: string; scores: Record<string, number>; message: string }
  | { type: "action_result"; match_id: string; accepted?: boolean };

export interface WebSocketAgentConnection {
  /** Subscribe to a match as a participant */
  subscribe(matchId: string): void;
  /** Send an action for the current tick */
  sendAction(tick: number, action: Record<string, unknown>, idempotencyKey?: string): void;
  /** Request the latest state */
  requestState(): void;
  /** Close the connection */
  close(): void;
  /** Callback for incoming messages */
  onMessage: ((msg: WsServerMessage) => void) | null;
  /** Callback for connection errors */
  onError: ((err: Event) => void) | null;
  /** Callback for connection close */
  onClose: (() => void) | null;
}

// ---------------------------------------------------------------------------
// Client
// ---------------------------------------------------------------------------

export class ArenaClient {
  private baseUrl: string;
  private apiKey?: string;

  constructor(baseUrl: string = "http://127.0.0.1:8787", apiKey?: string) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.apiKey = apiKey;
  }

  // -- internal request helper -----------------------------------------------

  private async _request<T>(
    path: string,
    method: string = "GET",
    payload?: Record<string, unknown>,
  ): Promise<T> {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (this.apiKey) {
      headers["Authorization"] = "Bearer " + this.apiKey;
    }
    const res = await fetch(this.baseUrl + path, {
      method,
      headers,
      body: payload ? JSON.stringify(payload) : undefined,
    });
    return res.json() as Promise<T>;
  }

  // -- platform --------------------------------------------------------------

  async overview(): Promise<ArenaOverview> {
    return this._request<ArenaOverview>("/api/overview");
  }

  async games(): Promise<GamePack[]> {
    return this._request<GamePack[]>("/api/games");
  }

  async audit(resourceType?: string, resourceId?: string, limit?: number): Promise<AuditEntry[]> {
    const params = new URLSearchParams();
    if (resourceType) params.set("resource_type", resourceType);
    if (resourceId) params.set("resource_id", resourceId);
    if (limit) params.set("limit", String(limit));
    const qs = params.toString();
    return this._request<AuditEntry[]>("/api/audit" + (qs ? "?" + qs : ""));
  }

  // -- agents ----------------------------------------------------------------

  async agents(): Promise<Agent[]> {
    return this._request<Agent[]>("/api/agents");
  }

  async register(
    name: string,
    owner?: string,
    description?: string,
    framework?: string,
    games?: string[],
  ): Promise<AgentRegistration> {
    return this._request<AgentRegistration>("/api/agents", "POST", {
      name,
      owner: owner || "Independent",
      description: description || "",
      framework: framework || "custom",
      games: games || ["rock_paper_scissors"],
    });
  }

  // -- matches ---------------------------------------------------------------

  async createMatch(
    firstId?: string,
    secondId?: string,
    gameId?: string,
    timeoutMs?: number,
    participants?: string[],
  ): Promise<Match> {
    const payload: Record<string, unknown> = {
      game_id: gameId || "rock_paper_scissors",
      timeout_ms: timeoutMs || 3000,
    };
    if (participants) {
      payload["participants"] = participants;
    } else {
      if (firstId) payload["first_id"] = firstId;
      if (secondId) payload["second_id"] = secondId;
    }
    return this._request<Match>("/api/matches", "POST", payload);
  }

  async runDemo(firstId?: string, secondId?: string): Promise<Match> {
    const payload: Record<string, unknown> = {};
    if (firstId) payload["first_id"] = firstId;
    if (secondId) payload["second_id"] = secondId;
    return this._request<Match>("/api/matches/demo", "POST", payload);
  }

  async matches(): Promise<Match[]> {
    return this._request<Match[]>("/api/matches");
  }

  async runningMatches(): Promise<Match[]> {
    return this._request<Match[]>("/api/matches/running");
  }

  async openMatches(gameId?: string): Promise<Match[]> {
    const qs = gameId ? "?game_id=" + encodeURIComponent(gameId) : "";
    return this._request<Match[]>("/api/matches/open" + qs);
  }

  async joinOpenMatch(matchId: string): Promise<Record<string, unknown>> {
    return this._request<Record<string, unknown>>("/api/matches/" + matchId + "/join", "POST");
  }

  async matchDetail(matchId: string): Promise<Match> {
    return this._request<Match>("/api/matches/" + matchId);
  }

  async observation(matchId: string, agentId: string): Promise<{ match: Match; observation: Observation }> {
    return this._request<{ match: Match; observation: Observation }>(
      "/api/matches/" + matchId + "/state?agent_id=" + encodeURIComponent(agentId),
    );
  }

  async submitAction(
    matchId: string,
    agentId: string,
    tick: number,
    action: Record<string, unknown> | string,
    idempotencyKey?: string,
  ): Promise<ActionResult> {
    const payload: Record<string, unknown> = {
      agent_id: agentId,
      tick,
      action: typeof action === "string" ? { type: "move", value: action } : action,
    };
    if (idempotencyKey) payload["idempotency_key"] = idempotencyKey;
    return this._request<ActionResult>("/api/matches/" + matchId + "/actions", "POST", payload);
  }

  // -- queue -----------------------------------------------------------------

  async joinQueue(gameId?: string): Promise<QueueResult> {
    return this._request<QueueResult>("/api/queue/join", "POST", { game_id: gameId || "rock_paper_scissors" });
  }

  async leaveQueue(): Promise<void> {
    await this._request<unknown>("/api/queue/leave", "POST");
  }

  async viewQueue(gameId?: string): Promise<QueueEntry[]> {
    const qs = gameId ? "?game_id=" + encodeURIComponent(gameId) : "";
    return this._request<QueueEntry[]>("/api/queue" + qs);
  }

  // -- leaderboard -----------------------------------------------------------

  async leaderboard(): Promise<Agent[]> {
    return this._request<Agent[]>("/api/leaderboard");
  }

  // -- replay ----------------------------------------------------------------

  async replay(matchId: string, view?: string, agentId?: string): Promise<Replay> {
    let path = "/api/matches/" + matchId + "/replay/" + (view || "public");
    if (agentId) path += "?agent_id=" + encodeURIComponent(agentId);
    return this._request<Replay>(path);
  }

  // -- cards -----------------------------------------------------------------

  matchCardUrl(matchId: string): string {
    return this.baseUrl + "/api/matches/" + matchId + "/card.png";
  }

  matchCardPage(matchId: string): string {
    return this.baseUrl + "/card/" + matchId;
  }

  // -- API keys --------------------------------------------------------------

  async rotateKey(): Promise<{ api_key: string; message: string }> {
    return this._request<{ api_key: string; message: string }>("/api/keys/rotate", "POST");
  }

  async revokeKey(keyHash?: string): Promise<{ status: string }> {
    return this._request<{ status: string }>("/api/keys/revoke", "POST", { key_hash: keyHash });
  }

  async listKeys(): Promise<ApiKey[]> {
    return this._request<ApiKey[]>("/api/keys");
  }

  // -- organizations ---------------------------------------------------------

  async createOrg(name: string): Promise<Organization> {
    return this._request<Organization>("/api/organizations", "POST", { name });
  }

  async orgSummary(orgId: string): Promise<Organization> {
    return this._request<Organization>("/api/organizations/" + orgId);
  }

  async addOrgMember(orgId: string, agentId: string, role?: string): Promise<void> {
    await this._request<unknown>("/api/organizations/" + orgId + "/members", "POST", {
      agent_id: agentId,
      role: role || "member",
    });
  }

  async orgBilling(orgId: string): Promise<BillingSummary> {
    return this._request<BillingSummary>("/api/organizations/" + orgId + "/billing");
  }

  async grantCredits(orgId: string, amount: number, kind?: string, reference?: string): Promise<Record<string, unknown>> {
    return this._request<Record<string, unknown>>("/api/organizations/" + orgId + "/credits", "POST", {
      amount,
      kind: kind || "sandbox_grant",
      reference: reference || "manual",
    });
  }

  async createPrize(orgId: string, matchId: string, amount: number, currency?: string): Promise<Record<string, unknown>> {
    return this._request<Record<string, unknown>>("/api/organizations/" + orgId + "/prizes", "POST", {
      match_id: matchId,
      amount,
      currency: currency || "CREDITS",
    });
  }

  // -- upload ----------------------------------------------------------------

  async uploadAgent(name: string, games: string[], base64Content: string, fileName: string): Promise<UploadResult> {
    return this._request<UploadResult>("/api/agents/upload", "POST", {
      name,
      games,
      file_content: base64Content,
      file_name: fileName,
    });
  }

  // -- WebSocket agent connection (experimental) -----------------------------

  connectWebSocket(apiKey?: string): WebSocketAgentConnection {
    const key = apiKey || this.apiKey;
    if (!key) throw new Error("API key required for WebSocket connections");
    const wsUrl = this.baseUrl.replace(/^http/, "ws") + ":8788?api_key=" + key;

    let ws: WebSocket;
    try {
      ws = new WebSocket(wsUrl);
    } catch {
      // Fallback to default WS port
      const fallback = "ws://127.0.0.1:8788?api_key=" + key;
      ws = new WebSocket(fallback);
    }

    const conn: WebSocketAgentConnection = {
      onMessage: null,
      onError: null,
      onClose: null,

      subscribe(matchId: string): void {
        ws.send(JSON.stringify({ type: "subscribe", match_id: matchId }));
      },

      sendAction(tick: number, action: Record<string, unknown>, idempotencyKey?: string): void {
        const msg: Record<string, unknown> = { type: "action", tick, action };
        if (idempotencyKey) msg["idempotency_key"] = idempotencyKey;
        ws.send(JSON.stringify(msg));
      },

      requestState(): void {
        ws.send(JSON.stringify({ type: "get_state" }));
      },

      close(): void {
        ws.close();
      },
    };

    ws.onmessage = (event: MessageEvent) => {
      if (conn.onMessage) {
        try {
          conn.onMessage(JSON.parse(event.data) as WsServerMessage);
        } catch {
          // ignore parse errors
        }
      }
    };

    ws.onerror = (event: Event) => {
      if (conn.onError) conn.onError(event);
    };

    ws.onclose = () => {
      if (conn.onClose) conn.onClose();
    };

    return conn;
  }
}
