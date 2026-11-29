#!/usr/bin/env python3
"""chess_game8.py — Bot cờ vua game8 chess-online (Stockfish).
- Session lưu sẵn (profile + game8_session.json) → login tức thì.
- quickPlay → match → theo dõi WS: START_MATCH (reset board), MOVE (0x0211 from,to),
  SET_TURN (0x01a4, byte=01 → lượt mình) → stockfish → gửi MOVE qua connection.send.
- Tự dò perspective: nước đầu tiên của đối thủ — thử chuẩn trước, sai thì mirror dọc.
"""
import time, sys, argparse, threading, subprocess
import chess
import chess.engine
from playwright.sync_api import sync_playwright

GAME8_URL = 'https://game8.io/game/chess-online'
PROFILE = '/tmp/kilo/gvh_profile_game8email'

JS_CLAIM = """(timeoutMs) => new Promise((resolve) => {
    try {
        if (!window.connection || !connection.ws || connection.ws.readyState !== 1) {
            resolve({success:false, error:'ws not connected'}); return;
        }
        const msg = new OutboundMessage("VIDEO_REWARD");
        msg.writeByte(1);
        let resolved = false;
        connection.send(msg, function(response, success) {
            if (resolved) return; resolved = true;
            if (success) { try { resolve({success:true, amount:response.readLong()}); }
                catch(e) { resolve({success:true, amount:0}); } }
            else resolve({success:false, error:'no response'});
        });
        setTimeout(() => { if (!resolved) { resolved = true; resolve({success:false, error:'timeout'}); } }, timeoutMs);
    } catch(e) { resolve({success:false, error:e.toString()}); }
})"""

JS_CLOSE = """() => { try { document.querySelectorAll('.msgBoxBackGround,.msgBox').forEach(el => el.remove()); } catch(e) {} }"""
JS_BAL = """() => { const cb = document.querySelector('.chipBalance,[class*="chipBalance"]'); if (cb) { const m = cb.textContent.replace(/[^0-9]/g,''); if (m) return m; } const t = document.body.innerText.match(/^(\\d{3,})/m); return t ? t[1] : '0'; }"""


def log(m): print(f'[{time.strftime("%H:%M:%S")}] {m}', flush=True)


def mirror(sq):
    """Lật dọc: hàng 0 <-> 7 (giữ cột)."""
    return (7 - (sq >> 3)) * 8 + (sq & 7)


def sq_name(sq):
    return chr(ord('a') + (sq & 7)) + str(8 - (sq >> 3))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', type=int, default=3)
    ap.add_argument('--movetime', type=int, default=800)
    ap.add_argument('--claim-first', action='store_true')
    args = ap.parse_args()

    engine = chess.engine.SimpleEngine.popen_uci('/usr/games/stockfish')
    engine.configure({'Skill Level': 15})

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=PROFILE, headless=True,
            args=['--no-sandbox', '--disable-dev-shm-usage',
                  '--disable-blink-features=AutomationControlled'],
            viewport={'width': 1280, 'height': 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        if args.claim_first:
            try:
                pg.goto(GAME8_URL, wait_until='domcontentloaded', timeout=60000)
                pg.wait_for_timeout(5000)
                pg.evaluate("(() => { const b = document.getElementById('g8plugin__splash-button'); if (b) b.click(); })()")
                pg.wait_for_timeout(10000)
                gf0 = next((f for f in pg.frames if 'revision.game8.io' in f.url), None)
                if gf0:
                    r = gf0.evaluate(JS_CLAIM, 15000)
                    log(f'[claim] {r}')
                    time.sleep(2)
            except Exception as e:
                log(f'[claim] lỗi: {e}')

        log('Mở game8 chess-online ...')
        try:
            pg.goto(GAME8_URL, wait_until='networkidle', timeout=60000)
        except Exception:
            pg.goto(GAME8_URL, wait_until='domcontentloaded', timeout=60000)
        pg.wait_for_timeout(5000)
        pg.evaluate("(() => { const b = document.getElementById('g8plugin__splash-button'); if (b) b.click(); })()")
        pg.wait_for_timeout(12000)

        gf = next((f for f in pg.frames if 'revision.game8.io' in f.url), None)
        if not gf:
            log('X Khong tim thay game frame')
            sys.exit(1)

        # Hook raw WS + gửi move helper
        gf.evaluate("""
          (() => {
            window.__ev = [];
            window.__myTurn = false;
            if (window.connection && connection.ws) {
              connection.ws.addEventListener('message', (e) => {
                try {
                  const d = e.data;
                  let arr = null;
                  if (d instanceof ArrayBuffer) arr = new Uint8Array(d);
                  else if (d && d.buffer) arr = new Uint8Array(d.buffer, d.byteOffset || 0);
                  if (!arr || arr.length < 2) return;
                  const cmd = (arr[0] << 8) | arr[1];
                  if (cmd === 417) window.__ev.push({t: 'START', hex: Array.from(arr.slice(0, 200)).map(x=>x.toString(16).padStart(2,'0')).join('')});
                  else if (cmd === 529 && arr.length >= 4) window.__ev.push({t: 'MOVE', from: arr[2], to: arr[3]});
                  else if (cmd === 420 && arr.length >= 3) window.__ev.push({t: 'TURN', turn: arr[2]});
                  else if (cmd === 418) window.__ev.push({t: 'GAMEOVER', hex: Array.from(arr.slice(0, 60)).map(x=>x.toString(16).padStart(2,'0')).join('')});
                } catch(err) {}
              });
            }
          })()
        """)

        log('quickPlay — chờ match ...')
        gf.evaluate("(() => { try { place.quickPlay(); } catch(e) {} })()")

        board = None
        my_turn = False
        mirror_mode = False   # True: nước đối thủ đến ở góc nhìn họ → mirror
        first_move_seen = False
        games_done = 0
        t0 = time.time()
        stale = 0

        while time.time() - t0 < 600 and games_done < args.games:
            pg.wait_for_timeout(300)
            evs = gf.evaluate("window.__ev ? window.__ev.splice(0, 50) : []")
            for ev in evs:
                if ev['t'] == 'START':
                    board = chess.Board()
                    my_turn = False
                    first_move_seen = False
                    mirror_mode = False
                    stale = 0
                    log('=== VÁN MỚI (standard start) ===')
                elif ev['t'] == 'MOVE' and board is not None:
                    frm, to = ev['from'], ev['to']
                    # thử apply: chuẩn trước, rồi mirror
                    mv_std = chess.Move(frm, to)
                    mv_mir = chess.Move(mirror(frm), mirror(to))
                    applied = None
                    if not first_move_seen:
                        # nước đầu của đối thủ → xác định mirror mode
                        if mv_std in board.legal_moves:
                            applied = mv_std; mirror_mode = False
                        elif mv_mir in board.legal_moves:
                            applied = mv_mir; mirror_mode = True
                        if applied:
                            first_move_seen = True
                            log(f'[perspective] mirror_mode={mirror_mode} (đối thủ: {sq_name(frm)}→{sq_name(to)})')
                    else:
                        f2, t2 = (mirror(frm), mirror(to)) if mirror_mode else (frm, to)
                        mv = chess.Move(f2, t2)
                        if mv in board.legal_moves:
                            applied = mv
                    if applied:
                        san = board.san(applied)
                        board.push(applied)
                        log(f'  đối thủ: {san} (raw {frm}→{to})')
                        # nước đối thủ xong → đến lượt mình
                        if not board.is_game_over():
                            my_turn = True
                    else:
                        log(f'  ? MOVE không hợp lệ raw {frm}→{to} (std={mv_std.uci()}/{mv_std in board.legal_moves}, mir={mv_mir.uci()}/{mv_mir in board.legal_moves})')
                elif ev['t'] == 'TURN':
                    if ev['turn'] == 1 and board is not None and my_turn is False:
                        pass  # xử lý dưới
                    if ev['turn'] == 1:
                        my_turn = True
                    elif ev['turn'] == 0:
                        my_turn = False

            # lượt mình → stockfish → move
            if my_turn and board is not None and not board.is_game_over():
                my_turn = False
                try:
                    r = engine.play(board, chess.engine.Limit(time=args.movetime / 1000))
                    mv = r.move
                    san = board.san(mv)
                    frm, to = mv.from_square, mv.to_square
                    # gửi ở góc nhìn của mình: nếu mirror_mode → mirror lại
                    sf, st = (mirror(frm), mirror(to)) if mirror_mode else (frm, to)
                    if mv.promotion:
                        pr = gf.evaluate(f"""
                          (() => {{ try {{
                            const msg = new OutboundMessage('MOVE');
                            msg.writeByte({sf}); msg.writeByte({st}); msg.writeByte({mv.promotion});
                            connection.send(msg); return 'sent+promo';
                          }} catch(e) {{ return 'err: ' + e.message; }} }})()
                        """)
                    else:
                        pr = gf.evaluate(f"""
                          (() => {{ try {{
                            const msg = new OutboundMessage('MOVE');
                            msg.writeByte({sf}); msg.writeByte({st});
                            connection.send(msg); return 'sent';
                          }} catch(e) {{ return 'err: ' + e.message; }} }})()
                        """)
                    board.push(mv)
                    log(f'  MÌNH: {san} (gửi raw {sf}→{st}) [{pr}]')
                except Exception as e:
                    log(f'[engine] lỗi: {e}')

            # game over?
            if board is not None and board.is_game_over():
                log(f'=== VÁN KẾT THÚC: {board.result()} ===')
                games_done += 1
                board = None
                gf.evaluate("(() => { try { place.quitGame(); } catch(e) {} })()")
                time.sleep(3)
                gf.evaluate("(() => { try { place.quickPlay(); } catch(e) {} })()")
                log('quickPlay — ván mới ...')
                time.sleep(10)

        bal = gf.evaluate(JS_BAL)
        log(f'Kết thúc — balance: {bal} coin | {games_done} ván')
        engine.quit()
        ctx.close()


if __name__ == '__main__':
    main()
