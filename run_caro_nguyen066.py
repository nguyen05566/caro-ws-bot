#!/usr/bin/env python3
"""Chạy game_vh bot (gamvh.user.js v2.2 — AI JS thuần + BRIDGE EMBRYO CARO6, cược 20xu)
với tài khoản nguyen066 trên gamevh.net (đổi tài khoản bằng --user/--pass/--profile).
- Inject userscript ở document-start (add_init_script — tương đương Tampermonkey).
- Login gamevh.net → vào trang caro → chờ WS → bật bot.
- Bridge embryo: userscript xin nước qua window.__gvBotBridgePoll(),
  runner hỏi pbrain-embryo (caro6, RECTSTART 15,19) rồi trả qua __gvBotBridgeAnswer().
  Embryo lỗi/timeout → userscript tự fallback engine JS nội bộ.

Dùng: python3 run_caro_nguyen066.py --runtime 28800   (giây, mặc định 8h)
Dừng: pkill -f run_caro_nguyen066.py
"""
import sys, time, argparse
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from embryo_carowe import EmbryoEngine  # noqa: E402

USER = 'nguyen066'
PASS = 'nhat123456'
PROFILE = '/tmp/kilo/gvh_profile_nguyen066'

CARO_CANDIDATES = ['https://gamevh.net/p/caro', 'https://gamevh.net/']

ap = argparse.ArgumentParser()
ap.add_argument('--runtime', type=float, default=8 * 3600)
ap.add_argument('--print-every', type=int, default=60)
ap.add_argument('--user', default=USER)
ap.add_argument('--pass', dest='password', default=PASS)
ap.add_argument('--profile', default=PROFILE)
args = ap.parse_args()

USER = args.user
PASS = args.password
PROFILE = args.profile

script = (ROOT / 'gamvh.user.js').read_text()


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


log(f'[alias] bot={USER} | profile={PROFILE}')


def find_bot_frame(pg, key='__gvBotWS'):
    for f in pg.frames:
        try:
            if f.evaluate(f"typeof window.{key} !== 'undefined' && window.{key} !== null"
                          if key == '__gvBotWS' else f"typeof window.{key} === 'function'"):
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


with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=PROFILE, headless=True,
        args=[
            '--no-sandbox', '--disable-dev-shm-usage',
            '--renderer-process-limit=1',
            '--disable-extensions', '--disable-background-networking', '--disable-sync',
            '--disable-default-apps', '--no-first-run', '--no-default-browser-check',
            '--disable-breakpad', '--disable-crash-reporter', '--disable-gpu', '--mute-audio',
            '--disable-features=Translate,BackForwardCache,OptimizationHints,MediaRouter,InterestFeedContentSuggestions',
            '--js-flags=--max-old-space-size=64',
        ],
        viewport={'width': 1280, 'height': 900})
    ctx.add_init_script(script)
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.on('console', lambda m: print('  LOG:', m.text[:220], flush=True)
          if 'GVBOT' in m.text else None)
    pg.on('pageerror', lambda e: print('  PAGEERR:', str(e)[:220], flush=True))

    # ---------- LOGIN ----------
    log('Mở gamevh.net/login.jsp ...')
    pg.goto('https://gamevh.net/login.jsp', wait_until='domcontentloaded', timeout=30000)
    pg.wait_for_timeout(2000)
    if pg.locator('#USER_NAME').count():
        pg.fill('#USER_NAME', USER)
        pg.fill('#PASSWORD', PASS)
        pg.click('#LOGIN')
        pg.wait_for_load_state('domcontentloaded')
        pg.wait_for_timeout(3000)
        log(f'Đã submit login cho {USER}')
    else:
        log('Không thấy form login (có thể đã đăng nhập sẵn)')

    if pg.locator('#USER_NAME').count():
        pg.screenshot(path='/tmp/kilo/gvh_login_fail.png')
        log('✗ LOGIN THẤT BẠI — vẫn còn form login (xem /tmp/kilo/gvh_login_fail.png)')
        sys.exit(1)

    # ---------- VÀO TRANG CARO + BẬT BOT (dùng lại cho watchdog reload) ----------
    def enter_caro_and_enable():
        for url in CARO_CANDIDATES:
            log(f'Thử vào {url} ...')
            pg.goto(url, wait_until='domcontentloaded', timeout=30000)
            f = wait_bot_frame(pg, 25)
            if not f:
                links = caro_link(pg)
                if links:
                    log(f'Thấy link caro trên trang: {links}')
                    pg.goto(links[0] if links[0].startswith('http') else f'https://gamevh.net/{links[0].lstrip("/")}',
                            wait_until='domcontentloaded', timeout=30000)
                    f = wait_bot_frame(pg, 25)
            if f:
                log(f'✓ WS đã kết nối (frame {f.url})')
                bf2 = wait_bot_frame(pg, 30, key='__gvBotEnable')
                if not bf2:
                    log('✗ Không thấy __gvBotEnable (userscript chưa boot?)')
                    return None
                bf2.evaluate('window.__gvBotEnable()')
                return bf2
        pg.screenshot(path='/tmp/kilo/gvh_no_ws.png')
        log('✗ Không bắt được WS game — xem /tmp/kilo/gvh_no_ws.png')
        return None

    bf = enter_caro_and_enable()
    if not bf:
        sys.exit(1)

    # ---------- BRIDGE EMBRYO CARO6 + THEO DÕI ----------
    t0 = time.time()
    last = 0
    engine = None
    last_game_no = None
    last_start_try = 0
    last_ws_check = 0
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
        # bf là biến module-level từ phần BẬT BOT ở trên
        try:
            bf.evaluate('1')
            return bf
        except Exception:
            pass
        return find_bot_frame(pg, key='__gvBotBridgePoll')

    while time.time() - t0 < args.runtime:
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
                            log('[embryo] start lỗi → để fallback JS')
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

        # --- watchdog: WS mất kết nối quá lâu → reload trang + bật lại bot ---
        if now - last_ws_check >= 5:
            last_ws_check = now
            if ws_alive():
                ws_down_since = None
            elif ws_down_since is None:
                ws_down_since = time.time()
                log('[watchdog] WS mất — chờ trang tự kết nối lại (tối đa 90s)')
            elif time.time() - ws_down_since > 90:
                log('[watchdog] WS down >90s → reload trang caro + bật lại bot')
                ws_down_since = time.time()
                last_game_no = None
                try:
                    nbf = enter_caro_and_enable()
                    if nbf:
                        bf = nbf
                        ws_down_since = None
                    else:
                        log('[watchdog] reload không thành công — thử lại vòng sau')
                except Exception as e:
                    log(f'[watchdog] reload lỗi: {e}')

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
    log(f'Hết runtime {int(args.runtime)}s — đóng.')
    ctx.close()
