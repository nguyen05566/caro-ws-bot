#!/usr/bin/env python3
"""Chạy caro bot với tài khoản game8-bridged (max_schumm_phd.9281) trên gamevh.
Luồng:
  1. Mở game8.io/game/chess-online → bấm Play now → bắt JWT (cmd 60236 payload).
  2. WS login gamevh (vh9.me/ws/gameServer) bằng JWT (LOGIN_GAME8_SIGNATURE).
  3. CREATE_LOGIN_TOKEN (326) → token_login.jsp → JSESSIONID cookie.
  4. Playwright mở gamevh.net/p/caro với cookie đó → inject userscript → bật bot.
  5. Bridge embryo caro6 như run_caro_nguyen066.py.
  6. Watchdog: WS chết → re-bridge (lặp lại 1-4).

Dùng: python3 run_caro_game8.py --runtime 28800
"""
import sys, time, argparse, threading, asyncio, os, json
from pathlib import Path
from playwright.sync_api import sync_playwright
import websockets

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from embryo_carowe import EmbryoEngine

PROFILE = '/tmp/kilo/gvh_profile_game8'
GAME8_URL = 'https://game8.io/game/chess-online'
CARO_CANDIDATES = ['https://gamevh.net/p/caro', 'https://gamevh.net/']

ap = argparse.ArgumentParser()
ap.add_argument('--runtime', type=float, default=8 * 3600)
ap.add_argument('--print-every', type=int, default=60)
args = ap.parse_args()

script = (ROOT / 'gamvh.user.js').read_text()


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


def find_bot_frame(pg, key='__gvBotWS'):
    for f in pg.frames:
        try:
            if key == '__gvBotWS':
                if f.evaluate("typeof window.__gvBotWS !== 'undefined' && window.__gvBotWS !== null"):
                    return f
            else:
                if f.evaluate(f"typeof window.{key} === 'function'"):
                    return f
        except Exception:
            pass
    return None


def wait_bot_frame(pg, timeout, key='__gvBotWS'):
    t0 = time.time()
    while time.time() - t0 < timeout:
        f = find_bot_frame(pg, key)
        if f:
            return f
        pg.wait_for_timeout(1000)
    return None


def caro_link(pg):
    try:
        links = pg.evaluate(
            "Array.from(document.querySelectorAll('a'))"
            ".map(a => a.getAttribute('href') || '')"
            ".filter(h => /caro/i.test(h)).slice(0, 5)")
        return links
    except Exception:
        return []


# ---------- 1. Lấy JWT từ game8.io ----------
def fetch_game8_frame():
    """Mở game8.io, bấm Play now, bắt toàn bộ frame cmd 60236 (chứa JWT)."""
    frame_holder = {}

    for attempt in range(3):
        log(f'fetch_game8_frame attempt {attempt + 1}/3')
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=PROFILE, headless=True,
                args=['--no-sandbox', '--disable-dev-shm-usage',
                      '--disable-blink-features=AutomationControlled'],
                viewport={'width': 1280, 'height': 900})
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()

            def on_ws(ws):
                url = ws.url
                if not ('game8.io' in url or 'vh9.me' in url or 'gamevh.me' in url):
                    return
                def on_sent(data):
                    try:
                        if isinstance(data, (bytes, bytearray)) and len(data) > 100:
                            cmd = (data[0] << 8) | data[1]
                            if cmd == 60236 and 'frame' not in frame_holder:
                                frame_holder['frame'] = bytes(data)
                    except Exception:
                        pass
                ws.on('framesent', on_sent)
            pg.on('websocket', on_ws)

            try:
                pg.goto(GAME8_URL, wait_until='networkidle', timeout=60000)
            except Exception:
                try:
                    pg.goto(GAME8_URL, wait_until='domcontentloaded', timeout=60000)
                except Exception as e:
                    log(f'  goto lỗi: {e}')
            pg.wait_for_timeout(6000)
            try:
                pg.evaluate("(() => { const b = document.getElementById('g8plugin__splash-button'); if (b) b.click(); })()")
            except Exception:
                pass
            # also try clicking by text
            try:
                pg.get_by_role('button', name='Play now').first.click(timeout=5000)
            except Exception:
                pass
            t0 = time.time()
            while time.time() - t0 < 120 and 'frame' not in frame_holder:
                pg.wait_for_timeout(1000)
            ctx.close()

        if 'frame' in frame_holder:
            f = frame_holder['frame']
            log(f'  OK frame cmd 60236 bắt được ({len(f)} bytes)')
            return f
        log('  không bắt được frame, thử lại...')

    log('X Không bắt được frame cmd 60236 từ game8.io sau 3 lần')
    sys.exit(1)

def claim_daily_bonus():
    """Mở game8 chess-online, collect daily bonus (+ double via ad nếu được)."""
    log('Claim daily bonus trên game8...')
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=PROFILE, headless=True,
            args=['--no-sandbox', '--disable-dev-shm-usage',
                  '--disable-blink-features=AutomationControlled'],
            viewport={'width': 1280, 'height': 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            pg.goto(GAME8_URL, wait_until='networkidle', timeout=60000)
        except Exception:
            pg.goto(GAME8_URL, wait_until='domcontentloaded', timeout=60000)
        pg.wait_for_timeout(5000)
        try:
            pg.evaluate("(() => { const b = document.getElementById('g8plugin__splash-button'); if (b) b.click(); })()")
        except Exception:
            pass
        pg.wait_for_timeout(10000)
        gf = None
        for f in pg.frames:
            if 'revision.game8.io' in f.url:
                gf = f
                break
        if not gf:
            log('  [claim] không tìm thấy game frame')
            ctx.close()
            return
        # collect daily bonus (claim false)
        try:
            gf.evaluate("(() => { try { dailyReward.claim(false); return 'ok'; } catch(e) { return 'err: ' + e.message; } })()")
            log('  [claim] dailyReward.claim(false) đã gọi')
        except Exception as e:
            log(f'  [claim] lỗi claim(false): {e}')
        pg.wait_for_timeout(3000)
        # try double via ad
        try:
            gf.evaluate("(() => { try { dailyReward.claim(true); return 'ok'; } catch(e) { return 'err: ' + e.message; } })()")
            log('  [claim] dailyReward.claim(true) (double) đã gọi')
        except Exception as e:
            log(f'  [claim] lỗi claim(true): {e}')
        pg.wait_for_timeout(5000)
        bal = gf.evaluate("document.body.innerText.match(/^(\\d+)/)?.[1] || '0'")
        log(f'  [claim] balance sau claim: {bal} coin')
        ctx.close()


def bridge_to_web(frame_bytes):
    """WS login gamevh bằng frame game8 -> (nick, token, ws_thread). WS giữ mở 60s."""
    import re, threading
    nick_holder = {'nick': None, 'token': None}

    async def do():
        async with websockets.connect('wss://vh9.me/ws/gameServer', max_size=2**23, open_timeout=15) as ws:
            await ws.send(frame_bytes)
            t0 = time.time()
            last_ping = 0
            while time.time() - t0 < 8:
                try:
                    m = await asyncio.wait_for(ws.recv(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                if not isinstance(m, (bytes, bytearray)) or len(m) < 2:
                    continue
                cmd = (m[0] << 8) | m[1]
                if cmd == 301:
                    try:
                        await ws.send(bytes([0x01, 0x2C]))
                    except Exception:
                        pass
                    continue
                if time.time() - last_ping > 15:
                    try:
                        await ws.send(bytes([0x01, 0x2D]))
                    except Exception:
                        pass
                    last_ping = time.time()
                if cmd == 60236:
                    aruns = []
                    cur = b''
                    for b in m:
                        if 32 <= b < 127:
                            cur += bytes([b])
                        else:
                            if len(cur) >= 5: aruns.append(cur.decode('ascii', 'replace'))
                            cur = b''
                    if len(cur) >= 5: aruns.append(cur.decode('ascii', 'replace'))
                    for r in aruns:
                        if '.' in r and not r.startswith('http') and 'gamevh' not in r and 'LOGIN' not in r:
                            nick_holder['nick'] = r
                            break
                    break
            await ws.send(bytes([0x01, 0x46]))
            t0 = time.time()
            last_ping = 0
            while time.time() - t0 < 6 and not nick_holder['token']:
                try:
                    m = await asyncio.wait_for(ws.recv(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                if not isinstance(m, (bytes, bytearray)) or len(m) < 2:
                    continue
                if (m[0] << 8) | m[1] == 301:
                    try:
                        await ws.send(bytes([0x01, 0x2C]))
                    except Exception:
                        pass
                    continue
                if time.time() - last_ping > 15:
                    try:
                        await ws.send(bytes([0x01, 0x2D]))
                    except Exception:
                        pass
                    last_ping = time.time()
                if len(m) > 4 and (m[0] << 8) | m[1] == 326:
                    nick_holder['token'] = m[4:4 + m[3]].decode()
            t0 = time.time()
            last_ping = 0
            while time.time() - t0 < 60:
                try:
                    m = await asyncio.wait_for(ws.recv(), timeout=2.0)
                except asyncio.TimeoutError:
                    continue
                if not isinstance(m, (bytes, bytearray)) or len(m) < 2:
                    continue
                if (m[0] << 8) | m[1] == 301:
                    try:
                        await ws.send(bytes([0x01, 0x2C]))
                    except Exception:
                        pass
                if time.time() - last_ping > 15:
                    try:
                        await ws.send(bytes([0x01, 0x2D]))
                    except Exception:
                        pass
                    last_ping = time.time()

    def _run():
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(do())
        except Exception:
            pass
    th = threading.Thread(target=_run, daemon=True)
    th.start()
    t0 = time.time()
    while time.time() - t0 < 15 and not nick_holder['token']:
        time.sleep(0.3)
    nick = nick_holder['nick'] or 'max_schumm_phd.9281'
    token = nick_holder['token']
    if not token:
        log('X Khong lay duoc loginToken')
        return None, None, None
    log('OK loginToken=%s nick=%s' % (token, nick))
    return nick, token, th

# ---------- main ----------
# 0. claim daily bonus trên game8
claim_daily_bonus()

# 1. lấy frame từ game8 (sync_playwright riêng)
frame = fetch_game8_frame()

# 2. bridge → (nick, token)
nick, token, ws_thread = bridge_to_web(frame)
if not token:
    sys.exit(1)

with sync_playwright() as p:
    # 3. browser gọi token_login.jsp (set cookie trong context)
    ctx0 = p.chromium.launch_persistent_context(
        user_data_dir=PROFILE, headless=True,
        args=['--no-sandbox', '--disable-dev-shm-usage'],
        viewport={'width': 1280, 'height': 900})
    pg0 = ctx0.pages[0] if ctx0.pages else ctx0.new_page()
    pg0.goto(f'https://vh9.me/token_login.jsp?nick={nick}&token={token}&rd=/p/caro',
             wait_until='domcontentloaded', timeout=30000)
    pg0.wait_for_timeout(4000)
    log(f'URL sau token_login: {pg0.url[:80]}')
    # lấy cookie
    cookies = ctx0.cookies('https://vh9.me')
    jsid = None
    for c in cookies:
        if c['name'] == 'JSESSIONID':
            jsid = c['value']
    ctx0.close()
    if not jsid:
        log('✗ Không lấy được JSESSIONID từ browser')
        sys.exit(1)
    log(f'✓ JSESSIONID: {jsid[:30]}...')
    sess_out = os.environ.get('FLEET_SESSION_OUT', '')
    if sess_out:
        try:
            Path(sess_out).write_text(json.dumps(
                {'nick': nick, 'saved_at': time.time(), 'cookies': cookies}, indent=1))
            log(f'✓ Đã lưu session đầy đủ → {sess_out}')
        except Exception as e:
            log(f'✗ Lưu session lỗi: {e}')

    # 4. mở gamevh với cookie
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=PROFILE, headless=True,
        args=['--no-sandbox', '--disable-dev-shm-usage'],
        viewport={'width': 1280, 'height': 900})
    ctx.add_cookies([{'name': 'JSESSIONID', 'value': jsid, 'domain': '.vh9.me', 'path': '/'}])
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    ctx.add_init_script(script)
    pg.on('console', lambda m: print('  LOG:', m.text[:220], flush=True)
          if 'GVBOT' in m.text else None)
    pg.on('pageerror', lambda e: print('  PAGEERR:', str(e)[:220], flush=True))

    log('Vào vh9.me/p/caro với session game8-bridged ...')
    pg.goto('https://vh9.me/p/caro', wait_until='domcontentloaded', timeout=30000)
    pg.wait_for_timeout(8000)
    f = wait_bot_frame(pg, 25)
    if not f:
        # thử gamevh.net
        pg.goto('https://gamevh.net/p/caro', wait_until='domcontentloaded', timeout=30000)
        f = wait_bot_frame(pg, 25)
    if not f:
        log('✗ Không bắt được WS game — kiểm tra session')
        pg.screenshot(path='/tmp/kilo/game8_no_ws.png')
        sys.exit(1)
    log(f'✓ WS đã kết nối (frame {f.url})')
    bf2 = wait_bot_frame(pg, 30, key='__gvBotEnable')
    if not bf2:
        log('✗ Không thấy __gvBotEnable')
        sys.exit(1)
    bf2.evaluate('window.__gvBotEnable()')
    log('✓ Bot đã bật')

    # ---------- BRIDGE EMBRYO CARO6 ----------
    t0 = time.time()
    last = 0
    engine = None
    last_game_no = None
    last_start_try = 0
    last_ws_check = 0
    ws_down_since = None

    def ws_alive():
        try:
            fr = find_bot_frame(pg, key='__gvBotWS')
            if not fr:
                return False
            return bool(fr.evaluate('window.__gvBotWS ? window.__gvBotWS.readyState === 1 : false'))
        except Exception:
            return False

    def bot_frame():
        try:
            bf.evaluate('1')
            return bf
        except Exception:
            pass
        return find_bot_frame(pg, key='__gvBotBridgePoll')

    bf = bf2
    while time.time() - t0 < args.runtime:
        pg.wait_for_timeout(150)
        now = time.time() - t0
        try:
            f = bot_frame()
            if f is not None:
                req = f.evaluate('window.__gvBotBridgePoll ? window.__gvBotBridgePoll() : null')
                if req:
                    if engine is None:
                        engine = EmbryoEngine()
                        log(f'[embryo] binary={engine.binary}')
                    need_start = (last_game_no != req['gameNo']
                                  or not engine._initialized
                                  or (engine.proc and engine.proc.poll() is not None))
                    if need_start and time.time() - last_start_try > 10:
                        last_start_try = time.time()
                        if engine.start_game(my_symbol=req['mySymbol']):
                            log(f'[embryo] ván mới gameNo={req["gameNo"]} sym={req["mySymbol"]}')
                        else:
                            log('[embryo] start lỗi → fallback JS')
                    t1 = time.time()
                    mv = engine.get_move(req['history'], req['mySymbol'])
                    dt = int((time.time() - t1) * 1000)
                    if mv:
                        ok = f.evaluate(f'window.__gvBotBridgeAnswer({req["reqId"]}, {mv[0]}, {mv[1]})')
                        log(f'[embryo] req{req["reqId"]} → ({mv[0]},{mv[1]}) {dt}ms ok={ok}')
                    else:
                        f.evaluate(f'window.__gvBotBridgeAnswer({req["reqId"]}, -1, -1)')
                        log(f'[embryo] req{req["reqId"]} không tính được ({dt}ms) → fallback JS')
                    last_game_no = req['gameNo']
        except Exception as e:
            log(f'[bridge] {e}')

        if now - last_ws_check >= 5:
            last_ws_check = now
            if ws_alive():
                ws_down_since = None
            elif ws_down_since is None:
                ws_down_since = time.time()
                log('[watchdog] WS mất — chờ reconnect (max 90s)')
            elif time.time() - ws_down_since > 90:
                log('[watchdog] WS down >90s → restart process')
                if engine:
                    engine.stop()
                ctx.close()
                os.execv(sys.executable, [sys.executable] + sys.argv)

        if now - last < args.print_every:
            continue
        last = now
        try:
            fr = find_bot_frame(pg, key='__gvBotStatus') or bot_frame()
            if fr is None:
                continue
            st = fr.evaluate('window.__gvBotStatus()')
            hist = fr.evaluate("(window.__gvHist||[]).slice(-4).join(' | ')")
            log(f'[{int(now)}s] status={st} | {hist}')
        except Exception as e:
            log(f'[monitor] {e}')

    if engine:
        engine.stop()
    log(f'Hết runtime {int(args.runtime)}s — đóng.')
    ctx.close()
