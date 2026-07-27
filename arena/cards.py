"""Social media share card generator for match replays.

Generates 1200×630 PNG cards suitable for og:image / Twitter Cards / social sharing.
Uses Pillow (PIL) if installed; falls back gracefully if not.

Install: pip install pillow
"""

from __future__ import annotations

import io
from typing import Any

from arena.config import resolve_base_url

CARD_W = 1200
CARD_H = 630

# Dark Arena brand colors
BG = (11, 17, 16)        # #0b1110
PANEL = (17, 27, 26)      # #111b1a
LINE = (38, 52, 50)       # #263432
INK = (237, 242, 241)     # #edf2f1
MUTED = (140, 154, 152)   # #8c9a98
ACCENT = (185, 243, 107)  # #b9f36b
CYAN = (117, 214, 194)    # #75d6c2
RED = (245, 131, 131)     # #f58383
P1_COLOR = (78, 168, 222)  # #4ea8de
P2_COLOR = (243, 114, 97)  # #f37261


def _has_pillow() -> bool:
    try:
        import PIL.Image
        import PIL.ImageDraw
        import PIL.ImageFont
        return True
    except ImportError:
        return False


def generate_card_png(match: dict, base_url: str = "") -> bytes | None:
    """Generate a 1200×630 social card PNG for a match. Returns PNG bytes or None."""
    if not _has_pillow():
        return None

    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (CARD_W, CARD_H), BG)
    draw = ImageDraw.Draw(img)

    # Try common font paths across macOS / Linux / Docker
    font_title = None
    for font_path in [
        "/System/Library/Fonts/Helvetica.ttc",   # macOS
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]:
        try:
            font_title = ImageFont.truetype(font_path, 48)
            break
        except (OSError, IOError):
            continue
    if font_title is None:
        font_title = ImageFont.load_default()
    font_body = font_title
    font_small = font_title
    font_mono = font_title
    font_emoji = font_title

    # --- Layout constants ---
    MARGIN = 48
    # Top bar
    draw.rectangle([(0, 0), (CARD_W, 80)], fill=PANEL)
    draw.line([(0, 80), (CARD_W, 80)], fill=LINE, width=1)
    draw.text((MARGIN, 18), "Open Agent Arena", fill=ACCENT, font=font_small)
    draw.text((CARD_W - MARGIN - 160, 18), "OAAP v0.2", fill=MUTED, font=font_small)

    # Match ID
    match_id = match.get("id", "unknown")
    draw.text((MARGIN, 100), f"Match: {match_id[:24]}...", fill=MUTED, font=font_mono)

    # Game name + result
    game_id = match.get("game_id", "unknown")
    status = match.get("status", "unknown")
    winner_id = match.get("winner_id", "")
    outcome_text = "DRAW" if not winner_id else "WINNER"
    outcome_color = ACCENT if not winner_id or winner_id else ACCENT

    draw.text((MARGIN, 140), game_id.replace("_", " ").title(), fill=CYAN, font=font_title)
    draw.text((MARGIN + 400, 148), outcome_text, fill=outcome_color, font=font_title)

    # Game board miniature
    replay = match.get("replay", [])
    board_y = 220
    if game_id == "tic_tac_toe":
        _draw_ttt_board(draw, replay, MARGIN + 60, board_y)
    elif game_id == "connect_four":
        _draw_c4_board(draw, replay, MARGIN + 320, board_y)
    elif game_id == "rock_paper_scissors":
        _draw_rps_result(draw, replay, MARGIN + 420, board_y, font_emoji)
    elif game_id == "number_race":
        _draw_nr_result(draw, replay, MARGIN + 340, board_y, font_title, font_small)

    # Scores
    scores = match.get("scores", {})
    agents = []
    start_event = next((e for e in replay if e.get("type") == "match.start"), {})
    for a in start_event.get("agents", []):
        agents.append(a)

    score_y = 370
    for i, agent in enumerate(agents[:2]):
        aid = agent["id"]
        name = aid[:20]
        score = scores.get(aid, 0)
        color = P1_COLOR if i == 0 else P2_COLOR
        x = MARGIN + i * 400
        draw.rectangle([(x, score_y), (x + 300, score_y + 56)], fill=PANEL, outline=LINE)
        draw.text((x + 14, score_y + 8), name, fill=color, font=font_body)
        draw.text((x + 224, score_y + 8), str(score), fill=INK, font=font_title)

    # Seed verification
    seed_verified = _verify_seed(replay)
    seed_text = "Seed Verified" if seed_verified else "Seed: N/A"
    seed_color = ACCENT if seed_verified else MUTED
    draw.text((MARGIN, 460), seed_text, fill=seed_color, font=font_small)

    # Bottom bar
    base = base_url or resolve_base_url()
    replay_url = f"{base}/replay/{match_id}"
    draw.rectangle([(0, CARD_H - 60), (CARD_W, CARD_H)], fill=PANEL)
    draw.line([(0, CARD_H - 60), (CARD_W, CARD_H - 60)], fill=LINE, width=1)
    draw.text((MARGIN, CARD_H - 42), replay_url, fill=CYAN, font=font_small)
    draw.text((CARD_W - MARGIN - 200, CARD_H - 42), "View Replay →", fill=ACCENT, font=font_small)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _draw_ttt_board(draw, replay: list, x: int, y: int):
    """Draw a 3x3 Tic-Tac-Toe board."""
    from PIL import ImageDraw
    cell = 60
    last = next((e for e in reversed(replay) if e.get("type") == "action.result"), None)
    state = (last or {}).get("state") or (last or {}).get("outcome", {}).get("state") or {}
    board = state.get("board", [[None]*3 for _ in range(3)])

    for r in range(3):
        for c in range(3):
            cx, cy = x + c * (cell + 4), y + r * (cell + 4)
            val = board[r][c] if r < len(board) and c < len(board[r]) else None
            bg = PANEL
            color = INK
            if val == "X":
                color = P1_COLOR
            elif val == "O":
                color = P2_COLOR
            draw.rectangle([(cx, cy), (cx + cell, cy + cell)], fill=bg, outline=LINE)
            if val:
                draw.text((cx + 16, cy + 8), val, fill=color, font=None)


def _draw_c4_board(draw, replay: list, x: int, y: int):
    """Draw a miniature Connect Four board."""
    cell = 28
    last = next((e for e in reversed(replay) if e.get("type") == "action.result"), None)
    state = (last or {}).get("state") or {}
    board = state.get("board", [[None]*7 for _ in range(6)])

    for r in range(6):
        for c in range(7):
            cx, cy = x + c * (cell + 2), y + r * (cell + 2)
            val = board[r][c] if r < len(board) and c < len(board[r]) else None
            color = P1_COLOR if val == 1 else P2_COLOR if val == 2 else PANEL
            draw.ellipse([(cx, cy), (cx + cell, cy + cell)], fill=color, outline=LINE)


def _draw_rps_result(draw, replay: list, x: int, y: int, emoji_font):
    """Show the RPS moves."""
    actions = [e for e in replay if e.get("type") == "action"]
    last = actions[-2:] if len(actions) >= 2 else actions
    emoji = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}
    for i, e in enumerate(last):
        move = e.get("action", {}).get("value", "?") if isinstance(e.get("action"), dict) else e.get("action", "?")
        draw.text((x + i * 200, y), emoji.get(str(move), "?"), fill=INK, font=emoji_font)


def _draw_nr_result(draw, replay: list, x: int, y: int, font_title, font_small):
    """Show number race guess counts."""
    last = next((e for e in reversed(replay) if e.get("type") == "action.result"), None)
    state = (last or {}).get("state") or {}
    p1_count = len(state.get("guesses", {}).get("player_1", []))
    p2_count = len(state.get("guesses", {}).get("player_2", []))
    draw.text((x, y), f"P1: {p1_count} guesses", fill=P1_COLOR, font=font_title)
    draw.text((x + 280, y), f"P2: {p2_count} guesses", fill=P2_COLOR, font=font_title)


def _verify_seed(replay: list) -> bool:
    import hashlib
    start = next((e for e in replay if e.get("type") == "match.start"), None)
    end = next((e for e in replay if e.get("type") == "match.end"), None)
    if not start or not end:
        return False
    commitment = start.get("seed_commitment", "")
    seed = end.get("seed", "")
    if not commitment or not seed:
        return False
    return hashlib.sha256(seed.encode()).hexdigest() == commitment


def card_html_page(match: dict, base_url: str = "") -> str:
    """Return an HTML page that renders the match card as pure HTML/CSS.

    All data is injected server-side — no JS fetch needed.
    """
    import hashlib, json

    base = base_url or resolve_base_url()
    match_id = match.get("id", "unknown")
    game_id = match.get("game_id", "unknown")
    winner_id = match.get("winner_id", "")
    replay = match.get("replay", [])
    scores = match.get("scores", {})

    # Extract agents from match.start event
    start_event = next((e for e in replay if e.get("type") == "match.start"), {})
    agents = start_event.get("agents", [])

    end_event = next((e for e in replay if e.get("type") == "match.end"), None)

    # Seed verification
    commitment = start_event.get("seed_commitment", "")
    seed = end_event.get("seed", "") if end_event else ""
    seed_verified = bool(commitment and seed and hashlib.sha256(seed.encode()).hexdigest() == commitment)

    # Outcome text
    outcome = "DRAW" if not winner_id else f"WINNER: {winner_id}"
    outcome_cls = "draw" if not winner_id else "win"

    # Build player cards HTML
    player_html = ""
    for i, a in enumerate(agents[:2]):
        sc = scores.get(a["id"], 0)
        player_html += f'<div class="card-player"><span class="pname p{i+1}">{a["id"][:20]}</span><span class="pscore">{sc}</span></div>'

    # Mini board HTML
    board_html = ""
    result_events = [e for e in replay if e.get("type") == "action.result"]
    if game_id == "tic_tac_toe":
        last = result_events[-1] if result_events else {}
        board = (last.get("state") or {}).get("board") or [[None]*3 for _ in range(3)]
        cells = "".join("".join(f'<div class="{c or ""}">{c or ""}</div>' for c in row) for row in board)
        board_html = f'<div class="mini-ttt">{cells}</div>'
    elif game_id == "connect_four":
        last = result_events[-1] if result_events else {}
        board = (last.get("state") or {}).get("board") or [[None]*7 for _ in range(6)]
        cells = "".join("".join(f'<div class="{"p"+str(c) if c else ""}"></div>' for c in row) for row in board)
        board_html = f'<div class="mini-c4">{cells}</div>'
    elif game_id == "rock_paper_scissors":
        actions = [e for e in replay if e.get("type") == "action"]
        last_actions = actions[-2:] if len(actions) >= 2 else actions
        emoji = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}
        moves = " VS ".join(emoji.get((a.get("action") or {}).get("value", "?"), "?") for a in last_actions)
        board_html = f'<div class="mini-rps">{moves}</div>'
    elif game_id == "number_race":
        last = result_events[-1] if result_events else {}
        state = last.get("state") or {}
        p1_count = len(state.get("guesses", {}).get("player_1", []))
        p2_count = len(state.get("guesses", {}).get("player_2", []))
        board_html = f'<div class="mini-nr">P1: {p1_count} guesses | P2: {p2_count} guesses</div>'

    seed_html = f'<span class="card-seed ok">&#10003; Seed Verified</span>' if seed_verified else '<span class="card-seed">Seed: N/A</span>'

    card_url = f"{base}/api/matches/{match_id}/card.png"
    replay_url = f"{base}/replay/{match_id}"

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Match Card — {match_id}</title>
<style>
:root{{--bg:#0b1110;--panel:#111b1a;--line:#263432;--ink:#edf2f1;--muted:#8c9a98;--accent:#b9f36b;--cyan:#75d6c2;--red:#f58383;--p1:#4ea8de;--p2:#f37261;--w:1200;--h:630}}
*{{box-sizing:border-box;margin:0;padding:0}}body{{background:#0a0f0e;display:flex;justify-content:center;align-items:center;min-height:100vh;font:14px/1.5 Inter,system-ui,sans-serif}}
.card{{width:var(--w);height:var(--h);background:var(--bg);position:relative;overflow:hidden;border:1px solid var(--line);border-radius:8px;box-shadow:0 8px 40px rgba(0,0,0,.5)}}
.card-bar{{position:absolute;top:0;left:0;right:0;height:64px;background:var(--panel);display:flex;justify-content:space-between;align-items:center;padding:0 40px;border-bottom:1px solid var(--line)}}
.card-bar .brand{{color:var(--accent);font-size:13px;font-weight:700}} .card-bar .ver{{color:var(--muted);font-size:11px}}
.card-body{{position:absolute;top:64px;left:0;right:0;bottom:56px;padding:30px 40px;display:flex;gap:30px}}
.card-left{{flex:1;min-width:0}}.card-right{{width:340px;display:flex;flex-direction:column;gap:16px;justify-content:center}}
.card-match-id{{color:var(--muted);font-family:monospace;font-size:12px;margin-bottom:6px}}
.card-game{{color:var(--cyan);font-size:32px;font-weight:600;text-transform:capitalize}}
.card-outcome{{font-size:28px;font-weight:700;margin-top:4px}}.card-outcome.win{{color:var(--accent)}}.card-outcome.draw{{color:var(--muted)}}
.card-player{{background:var(--panel);border:1px solid var(--line);padding:14px 18px;display:flex;justify-content:space-between;align-items:center;border-radius:6px}}
.card-player .pname{{font-size:15px;font-weight:600}}.card-player .pname.p1{{color:var(--p1)}}.card-player .pname.p2{{color:var(--p2)}}
.card-player .pscore{{font-size:28px;font-weight:700;color:var(--accent)}}
.card-seed{{font-size:11px;color:var(--muted);margin-top:6px}}.card-seed.ok{{color:var(--accent)}}
.card-footer{{position:absolute;bottom:0;left:0;right:0;height:56px;background:var(--panel);display:flex;justify-content:space-between;align-items:center;padding:0 40px;border-top:1px solid var(--line)}}
.card-footer .replay-url{{color:var(--cyan);font-size:12px;font-family:monospace}}
.card-footer .cta{{color:var(--accent);font-size:12px;font-weight:600}}
@media(max-width:1240px){{.card{{width:100vw;height:auto;min-height:auto;border-radius:0;border:none;box-shadow:none}}body{{background:var(--bg)}}.card-body{{flex-direction:column;position:static;padding:20px}}.card-right{{width:100%}}.card-bar{{position:static}}.card-footer{{position:static}}}}
.loading{{color:var(--muted);text-align:center;padding:60px;font-size:16px}}
.preview-actions{{display:flex;gap:8px;margin-top:16px;justify-content:center}}
.preview-actions button,.preview-actions a{{padding:10px 20px;background:var(--panel);border:1px solid var(--line);color:var(--ink);cursor:pointer;font:13px system-ui;border-radius:6px;text-decoration:none}}
.preview-actions button:hover,.preview-actions a:hover{{border-color:var(--accent)}}
.preview-actions .primary{{background:var(--accent);border-color:var(--accent);color:#15200e;font-weight:700}}
.mini-board{{display:flex;align-items:center;justify-content:center;min-height:100px}}
.mini-ttt{{display:grid;grid-template-columns:repeat(3,40px);grid-template-rows:repeat(3,40px);gap:2px}}
.mini-ttt div{{background:#1a2a28;border:1px solid var(--line);display:grid;place-items:center;font-size:18px;font-weight:700;width:40px;height:40px}}
.mini-ttt div.X{{color:var(--p1)}}.mini-ttt div.O{{color:var(--p2)}}
.mini-c4{{display:grid;grid-template-columns:repeat(7,24px);grid-template-rows:repeat(6,24px);gap:2px}}
.mini-c4 div{{background:#1a2a28;border:1px solid var(--line);border-radius:50%;width:24px;height:24px}}
.mini-c4 div.p1{{background:var(--p1)}}.mini-c4 div.p2{{background:var(--p2)}}
.mini-rps{{font-size:40px;text-align:center}}
.mini-nr{{font-size:16px;color:var(--muted);font-family:monospace}}
</style></head>
<body>
<div style="max-width:1240px;width:100%">
  <div class="card" id="card">
    <div class="card-bar"><span class="brand">Open Agent Arena</span><span class="ver">OAAP v0.2</span></div>
    <div class="card-body">
      <div class="card-left">
        <div class="card-match-id">{match_id}</div>
        <div class="card-game">{game_id.replace('_', ' ').title()}</div>
        <div class="card-outcome {outcome_cls}">{outcome}</div>
        <div class="mini-board">{board_html}</div>
        <div class="card-seed">{seed_html}</div>
      </div>
      <div class="card-right">{player_html}</div>
    </div>
    <div class="card-footer">
      <span class="replay-url">{replay_url}</span>
      <span class="cta">View Replay →</span>
    </div>
  </div>
  <div class="preview-actions">
    <a href="{replay_url}">← Back to Replay</a>
    <a href="{card_url}" class="primary" id="dlLink">Download PNG</a>
    <button onclick="navigator.clipboard.writeText(location.href)">📋 Copy Link</button>
  </div>
</div>
</body></html>"""
