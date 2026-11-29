#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""caro_game8.py — Bot cờ caro trên gamevh.net bằng SESSION GAME8 (bridge JWT) + embryo caro6.

Luồng:
 1. Đọc session gamevh đã lưu (--vh-session, mặc định gamevh_session_bot2.json) — còn dùng được thì vào thẳng.
 2. Hết / chưa có → bridge: mở game8.io bằng session game8 (--g8-session, mặc định
    game8_session_bot2.json do signup_game8.py xuất) → Play now → bắt frame JWT
   (cmd 60236) → WS login vh9.me/ws/gameServer → CREATE_LOGIN_TOKEN (326) →
   token_login.jsp → JSESSIONID.
3. LƯU session gamevh (cookies + JSESSIONID) vào gamevh_session.json — dùng lại cho
   phiên sau; lưu lại định kỳ (JSESSIONID có thể xoay giữa phiên).
4. Mở trang caro (vh9.me/p/caro, fallback gamevh.net/p/caro), inject gamvh.user.js
   (add_init_script — như Tampermonkey), bật bot, bridge embryo caro6 như
   run_caro_nguyen066.py. Watchdog: WS chết → reload; session chết → bridge lại.

Dùng: python3 caro_game8.py [--runtime 28800] [--force-bridge]
      python3 caro_game8.py --g8-session game8_session_bot2.json --vh-session gamevh_session_bot2.json --runtime 0
Dừng: pkill -f caro_game8.py
"""
import sys, time, json, argparse, asyncio, threading
from pathlib import Path
import websockets
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from embryo_carowe import EmbryoEngine  # noqa: E402

GAME8_URL = 'https://game8.io/game/chess-online'
PROFILE_VH = '/tmp/kilo/gvh_profile_gamevh_bot'
SESSION_VH_JSON = ROOT / 'gamevh_session.json'
SESSION_G8_JSON = ROOT / 'game8_session.json'
CARO_CANDIDATES = ['https://vh9.me/p/caro', 'https://vh9.me/wc/index.jsp?path=Lobby.caro',
                   'https://gamevh.net/p/caro', 'https://gamevh.net/wc/index.jsp?path=Lobby.caro']

CHROMIUM_ARGS = [
    '--no-sandbox', '--disable-dev-shm-usage',
    '--renderer-process-limit=1',
    '--disable-extensions', '--disable-background-networking', '--disable-sync',
    '--disable-default-apps', '--no-first-run', '--no-default-browser-check',
    '--disable-breakpad', '--disable-crash-reporter', '--disable-gpu', '--mute-audio',
    '--disable-features=Translate,BackForwardCache,OptimizationHints,MediaRouter,InterestFeedContentSuggestions',
    '--js-flags=--max-old-space-size=64',
]

script = (ROOT / 'gamvh.user.js').read_text()


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


# ---------- session gamevh: lưu / đọc ----------
def load_vh_session():
    try:
        d = json.loads(SESSION_VH_JSON.read_text())
        if d.get('cookies'):
            return d
    except Exception:
        pass
    return None


def save_vh_session(cookies, nick):
    try:
        SESSION_VH_JSON.write_text(json.dumps(
            {'nick': nick, 'saved_at': time.time(), 'cookies': cookies}, indent=1))
        log(f'[session] đã lưu {len(cookies)} cookie gamevh → {SESSION_VH_JSON.name} (nick {nick})')
    except Exception as e:
        log(f'[session] lưu lỗi: {e}')


def filter_vh_cookies(cookies):
    """Chỉ giữ cookie của vh9.me/gamevh.net; cookie phiên → đặt hạn xa để add lại được."""
    keep = []
    for c in cookies or []:
        dom = (c.get('domain') or '')
        if 'vh9.me' in dom or 'gamevh' in dom:
            c = dict(c)
            if not c.get('expires') or c.get('expires', -1) <= 0:
                c['expires'] = int(time.time()) + 90 * 86400
            keep.append(c)
    return keep


def mirror_jsid_to_gamevh(cookies):
    """Mirror JSESSIONID vh9.me sang .gamevh.net (cùng server, alias domain)."""
    jsid = next((c for c in cookies if c.get('name') == 'JSESSIONID'), None)
    if jsid and not any(c.get('name') == 'JSESSIONID' and 'gamevh.net' in (c.get('domain') or '')
                        for c in cookies):
        m = dict(jsid)
        m['domain'] = '.gamevh.net'
        cookies.append(m)
    return cookies


# ---------- bridge game8 → gamevh ----------
def fetch_game8_frame(p, tries=3):
    """Mở game8.io bằng session đã lưu (game8_session.json) → bắt frame WS cmd 60236 (JWT)."""
    holder = {}
    for attempt in range(tries):
        log(f'[g8] lần {attempt + 1}/{tries}: mở game8.io, chờ bắt JWT frame ...')
        browser = None
        try:
            browser = p.chromium.launch(headless=True, args=CHROMIUM_ARGS)
            kw = {'viewport': {'width': 1280, 'height': 900}}
            if SESSION_G8_JSON.exists():
                kw['storage_state'] = str(SESSION_G8_JSON)
            ctx = browser.new_context(**kw)
            pg = ctx.new_page()

            def on_ws(ws):
                url = ws.url or ''
                if not ('game8.io' in url or 'vh9.me' in url or 'gamevh' in url):
                    return

                def on_sent(data):
                    try:
                        if isinstance(data, (bytes, bytearray)) and len(data) > 100:
                            cmd = (data[0] << 8) | data[1]
                            if cmd == 60236 and 'frame' not in holder:
                                holder['frame'] = bytes(data)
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
                    log(f'[g8] goto lỗi: {e}')
            pg.wait_for_timeout(6000)
            try:
                pg.evaluate("(() => { const b = document.getElementById('g8plugin__splash-button'); if (b) b.click(); })()")
            except Exception:
                pass
            try:
                pg.get_by_role('button', name='Play now').first.click(timeout=5000)
            except Exception:
                pass
            t0 = time.time()
            while time.time() - t0 < 120 and 'frame' not in holder:
                pg.wait_for_timeout(1000)
            ctx.close()
        except Exception as e:
            log(f'[g8] lỗi: {e}')
        finally:
            if browser:
                try:
                    browser.close()
                except Exception:
                    pass
        if 'frame' in holder:
            f = holder['frame']
            log(f'[g8] OK bắt được JWT frame ({len(f)} bytes)')
            return f
        log('[g8] không bắt được frame — thử lại ...')
        time.sleep(3)
    return None


def bridge_to_web(frame_bytes):
    """Gửi frame JWT vào vh9.me/ws/gameServer → (nick, loginToken).

    QUAN TRỌNG: giữ WS mở ~90s trong thread nền — token_login chỉ hợp lệ khi
    phiên WS còn sống (đóng WS trước = token chết, login.jsp đẩy ra).
    """
    res = {'nick': None, 'token': None}

    async def do():
        async with websockets.connect('wss://vh9.me/ws/gameServer',
                                      max_size=2 ** 23, open_timeout=15) as ws:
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
                if cmd == 301:  # PONG cho PING từ server giữ WS sống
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
                            if len(cur) >= 5:
                                aruns.append(cur.decode('ascii', 'replace'))
                            cur = b''
                    if len(cur) >= 5:
                        aruns.append(cur.decode('ascii', 'replace'))
                    for r in aruns:
                        if '.' in r and not r.startswith('http') and 'gamevh' not in r and 'LOGIN' not in r:
                            res['nick'] = r
                            break
                    break
            # CREATE_LOGIN_TOKEN (326)
            await ws.send(bytes([0x01, 0x46]))
            t0 = time.time()
            last_ping = 0
            while time.time() - t0 < 6 and not res['token']:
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
                    res['token'] = m[4:4 + m[3]].decode()
            # giữ WS sống để token_login phía trên dùng được
            t0 = time.time()
            last_ping = 0
            while time.time() - t0 < 90:
                try:
                    m = await asyncio.wait_for(ws.recv(), timeout=2.0)
                except Exception:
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
        except Exception as e:
            log(f'[bridge] lỗi WS: {e}')
        finally:
            loop.close()

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    # đợi token (không join cả 90s — WS tự giữ trong nền)
    t0 = time.time()
    while time.time() - t0 < 15 and not res['token']:
        time.sleep(0.2)
    return res['nick'], res['token']


def token_login(p, nick, token):
    """token_login.jsp → cookies (vh9.me + gamevh.net nếu được)."""
    cookies = []
    browser = p.chromium.launch(headless=True, args=CHROMIUM_ARGS)
    try:
        ctx = browser.new_context()
        pg = ctx.new_page()
        try:
            pg.goto(f'https://vh9.me/token_login.jsp?nick={nick}&token={token}&rd=/p/caro',
                    wait_until='domcontentloaded', timeout=30000)
            pg.wait_for_timeout(3000)
            log(f'[login] token_login vh9.me → {pg.url[:90]}')
        except Exception as e:
            log(f'[login] token_login vh9.me lỗi: {e}')
        try:
            cookies += ctx.cookies('https://vh9.me')
        except Exception:
            pass
        ctx.close()
        # thử token_login trên gamevh.net
        got_gv = False
        try:
            ctx2 = browser.new_context()
            pg2 = ctx2.new_page()
            pg2.goto(f'https://gamevh.net/token_login.jsp?nick={nick}&token={token}&rd=/p/caro',
                     wait_until='domcontentloaded', timeout=30000)
            pg2.wait_for_timeout(2000)
            c2 = ctx2.cookies('https://gamevh.net')
            if any(c.get('name') == 'JSESSIONID' for c in c2):
                log('[login] token_login gamevh.net OK')
                cookies += c2
                got_gv = True
            ctx2.close()
        except Exception:
            pass
        if not got_gv:
            mirror_jsid_to_gamevh(cookies)
    finally:
        browser.close()
    return filter_vh_cookies(cookies)


def verify_session(p, cookies):
    """Session gamevh còn dùng được không (không bị đẩy sang login)."""
    browser = p.chromium.launch(headless=True, args=CHROMIUM_ARGS)
    try:
        ctx = browser.new_context()
        ctx.add_cookies(cookies)
        pg = ctx.new_page()
        pg.goto('https://vh9.me/p/caro', wait_until='domcontentloaded', timeout=30000)
        pg.wait_for_timeout(3000)
        if 'login.jsp' in (pg.url or ''):
            return False
        try:
            if pg.locator('#USER_NAME').count() > 0:
                return False
        except Exception:
            pass
        return True
    except Exception as e:
        log(f'[session] verify lỗi: {e}')
        return False
    finally:
        browser.close()


# ---------- bot caro (như run_caro_nguyen066.py) ----------
def find_bot_frame(pg, key='__gvBotWS'):
    for f in pg.frames:
        try:
            if key == '__gvBotWS':
                if f.evaluate(f"typeof window.{key} !== 'undefined' && window.{key} !== null"):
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
        return pg.evaluate(
            "Array.from(document.querySelectorAll('a'))"
            ".map(a => a.getAttribute('href') || '')"
            ".filter(h => /caro/i.test(h) && !/facebook\\.jsp|google\\.jsp|login/i.test(h)).slice(0, 5)")
    except Exception:
        return []


def main():
    global SESSION_VH_JSON, SESSION_G8_JSON, PROFILE_VH
    ap = argparse.ArgumentParser(description='Bot caro gamevh.net bằng session game8')
    ap.add_argument('--runtime', type=float, default=8 * 3600, help='giây (0 = chạy vô hạn, default 28800 = 8h)')
    ap.add_argument('--print-every', type=int, default=60)
    ap.add_argument('--force-bridge', action='store_true', help='bỏ qua session đã lưu, bridge lại')
    ap.add_argument('--g8-session', default=str(ROOT / 'game8_session_bot2.json'),
                    help='storage_state game8 dùng để bridge')
    ap.add_argument('--vh-session', default=str(ROOT / 'gamevh_session_bot2.json'),
                    help='file lưu cookie gamevh của bot này')
    ap.add_argument('--profile', default=PROFILE_VH,
                    help='thư mục profile chromium cho gamevh (phải khác nhau giữa các bot)')
    args = ap.parse_args()
    SESSION_VH_JSON = Path(args.vh_session)
    SESSION_G8_JSON = Path(args.g8_session)
    PROFILE_VH = args.profile
    log(f'[alias] bot=CaroViệt | bàn=Bàn Caro Việt | g8={SESSION_G8_JSON.name} vh={SESSION_VH_JSON.name}')

    with sync_playwright() as p:
        # ---------- 1. session gamevh ----------
        cookies, nick = None, None
        if not args.force_bridge:
            saved = load_vh_session()
            if saved:
                when = time.strftime('%H:%M %d/%m', time.localtime(saved.get('saved_at') or 0))
                log(f'[session] session đã lưu: nick {saved.get("nick")} (lưu {when}) — kiểm tra ...')
                if verify_session(p, saved['cookies']):
                    cookies, nick = saved['cookies'], saved.get('nick')
                    log('[session] session cũ còn dùng được ✓')
                else:
                    log('[session] session cũ đã hết hạn → bridge lại')

        if not cookies:
            log('[bridge] lấy JWT từ game8 ...')
            frame = fetch_game8_frame(p)
            if not frame:
                log('X Không bắt được JWT từ game8 — kiểm tra game8_session.json '
                    '(chạy chess_game8.py để nó làm mới session)')
                sys.exit(1)
            nick, token = bridge_to_web(frame)
            if not token:
                log('X Không lấy được loginToken từ vh9.me')
                sys.exit(1)
            log(f'OK nick={nick} token={token[:24]}...')
            cookies = token_login(p, nick, token)
            if not any(c.get('name') == 'JSESSIONID' for c in cookies):
                log('X Không lấy được JSESSIONID sau token_login')
                sys.exit(1)
            save_vh_session(cookies, nick)

        # ---------- 2. mở caro + bật bot ----------
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=PROFILE_VH, headless=True,
            args=CHROMIUM_ARGS + ['--disable-blink-features=AutomationControlled'],
            viewport={'width': 1280, 'height': 900})
        try:
            ctx.add_cookies(cookies)
        except Exception as e:
            log(f'[session] nạp cookie lỗi: {e}')
        ctx.add_init_script(script)
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.on('console', lambda m: print('  LOG:', m.text[:220], flush=True)
              if 'GVBOT' in m.text else None)
        pg.on('pageerror', lambda e: print('  PAGEERR:', str(e)[:220], flush=True))

        def enter_caro_and_enable():
            for url in CARO_CANDIDATES:
                log(f'Thử vào {url} ...')
                try:
                    pg.goto(url, wait_until='domcontentloaded', timeout=30000)
                except Exception as e:
                    log(f'  goto lỗi: {e}')
                    continue
                f = wait_bot_frame(pg, 25)
                if not f:
                    links = caro_link(pg)
                    if links:
                        log(f'Thấy link caro trên trang: {links}')
                        try:
                            pg.goto(links[0] if links[0].startswith('http')
                                    else f'https://vh9.me/{links[0].lstrip("/")}',
                                    wait_until='domcontentloaded', timeout=30000)
                        except Exception:
                            continue
                        f = wait_bot_frame(pg, 25)
                if f:
                    log(f'✓ WS bot đã kết nối (frame {f.url})')
                    bf2 = wait_bot_frame(pg, 30, key='__gvBotEnable')
                    if not bf2:
                        log('✗ Không thấy __gvBotEnable (userscript chưa boot?)')
                        return None
                    bf2.evaluate('window.__gvBotEnable()')
                    log('✓ Bot caro đã bật')
                    return bf2
            try:
                pg.screenshot(path='/tmp/kilo/caro_game8_no_ws.png')
            except Exception:
                pass
            log('✗ Không bắt được WS game — xem /tmp/kilo/caro_game8_no_ws.png')
            return None

        bf = enter_caro_and_enable()
        if not bf:
            sys.exit(1)

        def login_dead():
            try:
                if 'login.jsp' in (pg.url or ''):
                    return True
                return pg.locator('#USER_NAME').count() > 0
            except Exception:
                return False

        def relogin():
            log('[watchdog] session gamevh chết → bridge lại ...')
            frame = fetch_game8_frame(p)
            if not frame:
                log('[watchdog] bridge: không bắt được JWT')
                return False
            nick2, token2 = bridge_to_web(frame)
            if not token2:
                log('[watchdog] bridge: không lấy được token')
                return False
            cookies2 = token_login(p, nick2 or nick, token2)
            if not any(c.get('name') == 'JSESSIONID' for c in cookies2):
                log('[watchdog] bridge: không có JSESSIONID')
                return False
            save_vh_session(cookies2, nick2 or nick)
            if nick2:
                nick = nick2
            try:
                ctx.add_cookies(cookies2)
            except Exception:
                pass
            return True

        # ---------- 3. bridge embryo + watchdog ----------
        t0 = time.time()
        last = 0
        engine = None
        last_game_no = None
        last_start_try = 0
        last_ws_check = 0
        last_save = time.time()
        ws_down_since = None

        def ws_alive():
            try:
                f = find_bot_frame(pg, key='__gvBotWS')
                if not f:
                    return False
                return bool(f.evaluate('window.__gvBotWS ? window.__gvBotWS.readyState === 1 : false'))
            except Exception:
                return False

        def bot_frame():
            try:
                bf.evaluate('1')
                return bf
            except Exception:
                pass
            return find_bot_frame(pg, key='__gvBotBridgePoll')

        while args.runtime <= 0 or time.time() - t0 < args.runtime:
            pg.wait_for_timeout(150)
            now = time.time() - t0
            # --- bridge embryo ---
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

            # --- watchdog: WS mất kết nối quá lâu → reload / bridge lại ---
            if now - last_ws_check >= 5:
                last_ws_check = now
                if ws_alive():
                    ws_down_since = None
                elif ws_down_since is None:
                    ws_down_since = time.time()
                    log('[watchdog] WS mất — chờ trang tự kết nối lại (tối đa 90s)')
                elif time.time() - ws_down_since > 90:
                    ws_down_since = time.time()
                    last_game_no = None
                    try:
                        if login_dead():
                            relogin()
                        nbf = enter_caro_and_enable()
                        if nbf:
                            bf = nbf
                            ws_down_since = None
                        else:
                            log('[watchdog] reload không thành công — thử lại vòng sau')
                    except Exception as e:
                        log(f'[watchdog] reload lỗi: {e}')

            # --- lưu lại session định kỳ (JSESSIONID xoay giữa phiên) ---
            if time.time() - last_save > 600:
                last_save = time.time()
                try:
                    cs = filter_vh_cookies(ctx.cookies(['https://vh9.me', 'https://gamevh.net']))
                    if any(c.get('name') == 'JSESSIONID' for c in cs):
                        save_vh_session(cs, nick)
                except Exception:
                    pass

            # --- status định kỳ ---
            if now - last < args.print_every:
                continue
            last = now
            try:
                f = find_bot_frame(pg, key='__gvBotStatus') or bot_frame()
                if f is None:
                    continue
                st = f.evaluate('window.__gvBotStatus()')
                hist = f.evaluate("(window.__gvHist||[]).slice(-4).join(' | ')")
                log(f'[{int(now)}s] status={st} | {hist}')
            except Exception as e:
                log(f'[monitor] {e}')

        if engine:
            engine.stop()
        # lưu session lần cuối
        try:
            cs = filter_vh_cookies(ctx.cookies(['https://vh9.me', 'https://gamevh.net']))
            if any(c.get('name') == 'JSESSIONID' for c in cs):
                save_vh_session(cs, nick)
        except Exception:
            pass
        log(f'Hết runtime {int(args.runtime)}s — đóng.')
        ctx.close()


if __name__ == '__main__':
    main()
