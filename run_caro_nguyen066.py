#!/usr/bin/env python3
"""Chạy gamevh bot (gamvh.user.js v2.4.0 — AI JS thuần + BRIDGE EMBRYO CARO6, cược 100xu)
với MỘT tài khoản gamevh.net (đổi bằng --user/--pass/--profile).
- Inject userscript ở document-start (add_init_script — tương đương Tampermonkey).
- Login gamevh.net → vào trang caro → chờ WS → bật bot.
- Bridge embryo: userscript xin nước qua window.__gvBotBridgePoll(),
  runner hỏi pbrain-embryo (caro6, RECTSTART 15,19) rồi trả qua __gvBotBridgeAnswer().
  Embryo lỗi/timeout → userscript tự fallback engine JS nội bộ.
- Watchdog mất kết nối: WS down >30s → nếu session chết (form login) thì login lại,
  rồi reload trang caro + bật lại bot. (Bản cũ chờ 90s và không re-login nên kẹt ở
  trang login vô thời hạn khi JSESSIONID hết hạn.)

Fleet 6 tài khoản (tạo bàn 100xu): chạy run_caro_fleet100.py — nó spawn 1 worker
như file này cho mỗi tài khoản, profile/log riêng từng tài khoản.

Dùng đơn lẻ: python3 run_caro_nguyen066.py --user thanhd_5707 --pass tuanh123 --runtime 28800
Dừng: pkill -f run_caro_nguyen066.py
"""
import os, sys, time, argparse, signal, re
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from embryo_carowe import EmbryoEngine  # noqa: E402

# Mặc định khi chạy trực tiếp không --user: tài khoản đầu tiên của fleet.
# (fleet 6 tài khoản nằm ở run_caro_fleet100.py — đồng bộ giữ user này là ACCOUNTS[0])
USER = 'thanhd_5707'
PASS = 'tuanh123'

CARO_CANDIDATES = ['https://gamevh.net/p/caro', 'https://gamevh.net/']
WS_DOWN_RELOAD_S = 30          # WS mất >30s → reload/re-login (bản cũ 90s)
LOGIN_URL = 'https://gamevh.net/login.jsp'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runtime', type=float, default=8 * 3600)
    ap.add_argument('--print-every', type=int, default=60)
    ap.add_argument('--user', default=USER)
    ap.add_argument('--pass', dest='password', default=PASS)
    ap.add_argument('--profile', default=None,
                    help='mặc định /tmp/kilo/gvh_profile_<user> (riêng từng tài khoản)')
    args = ap.parse_args()

    user = args.user
    password = args.password
    profile = args.profile or f'/tmp/kilo/gvh_profile_{user}'
    Path('/tmp/kilo').mkdir(parents=True, exist_ok=True)
    script = (ROOT / 'gamvh.user.js').read_text()
    # Safety net: ép cược 100xu + không LEAVE/reload vì "nâng cược" ngay khi nạp
    # script, kể cả khi gamvh.user.js trên máy là bản cũ (400xu). Idempotent:
    # với bản v2.4.0 hiện tại (đã 100xu) các thay này là no-op.
    script = re.sub(r'betIdDefault:\s*\d+', 'betIdDefault: 7', script, count=1)
    script = script.replace('if (want > cur) {',
                            'if (CFG.autoScale && cur != null && want > cur) {', 1)

    def log(msg):
        print(f'[{time.strftime("%H:%M:%S")}] [{user}] {msg}', flush=True)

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
            return pg.evaluate(
                "Array.from(document.querySelectorAll('a'))"
                ".map(a => a.getAttribute('href') || '')"
                ".filter(h => /caro/i.test(h) && !/login/i.test(h)).slice(0, 5)")
        except Exception:
            return []

    # SIGTERM (fleet supervisor tắt worker) → thoát sạch để đóng engine/context
    def _on_term(signum, frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)

    log(f'bot={user} | profile={profile} | bet=4000xu (betIdDefault=7)')

    engine = None
    ctx = None
    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=profile, headless=True, ignore_https_errors=True, **({'proxy': {'server': os.environ['CARO_PROXY']}} if os.environ.get('CARO_PROXY') else {}),
                args=[
                    '--no-sandbox', '--disable-dev-shm-usage', '--ignore-certificate-errors',
                    '--renderer-process-limit=1',
                    '--disable-extensions', '--disable-background-networking', '--disable-sync',
                    '--disable-default-apps', '--no-first-run', '--no-default-browser-check',
                    '--disable-breakpad', '--disable-crash-reporter', '--disable-gpu', '--mute-audio',
                    # chống mất kết nối giả: headless bị throttl timer khi page "backgrounded"
                    '--disable-background-timer-throttling',
                    '--disable-backgrounding-occluded-windows',
                    '--disable-renderer-backgrounding',
                    '--disable-features=Translate,BackForwardCache,OptimizationHints,MediaRouter,InterestFeedContentSuggestions',
                    '--js-flags=--max-old-space-size=64',
                ],
                viewport={'width': 1280, 'height': 900})
            ctx.add_init_script(script)
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            pg.on('console', lambda m: print('  LOG:', m.text[:220], flush=True)
                  if 'GVBOT' in m.text else None)
            pg.on('pageerror', lambda e: print('  PAGEERR:', str(e)[:220], flush=True))

            # ---------- LOGIN (dùng lại được cho watchdog re-login) ----------
            def login_dead():
                try:
                    if 'login.jsp' in (pg.url or ''):
                        return True
                    return pg.locator('#USER_NAME').count() > 0
                except Exception:
                    return False

            def login_if_needed(tries=3):
                """Đã đăng nhập (profile cũ còn session) → True ngay. Chưa → điền form."""
                for attempt in range(1, tries + 1):
                    try:
                        pg.goto(LOGIN_URL, wait_until='domcontentloaded', timeout=30000)
                    except Exception as e:
                        log(f'login goto lỗi (lần {attempt}): {e}')
                        time.sleep(5)
                        continue
                    pg.wait_for_timeout(2000)
                    if not pg.locator('#USER_NAME').count():
                        log('đã có session — không cần login lại')
                        return True
                    pg.fill('#USER_NAME', user)
                    pg.fill('#PASSWORD', password)
                    pg.click('#LOGIN')
                    try:
                        pg.wait_for_load_state('domcontentloaded')
                    except Exception:
                        pass
                    pg.wait_for_timeout(3000)
                    if not pg.locator('#USER_NAME').count():
                        log(f'✓ login OK cho {user}')
                        return True
                    log(f'✗ login lần {attempt} chưa qua (còn form) — thử lại sau 5s')
                    time.sleep(5)
                try:
                    pg.screenshot(path=f'/tmp/kilo/gvh_login_fail_{user}.png')
                except Exception:
                    pass
                return False

            if not login_if_needed():
                log(f'✗ LOGIN THẤT BẠI {user} — xem /tmp/kilo/gvh_login_fail_{user}.png')
                return 1

            # ---------- VÀO TRANG CARO + BẬT BOT (dùng lại cho watchdog reload) ----------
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
                                        else f'https://gamevh.net/{links[0].lstrip("/")}',
                                        wait_until='domcontentloaded', timeout=30000)
                            except Exception:
                                continue
                            f = wait_bot_frame(pg, 25)
                    if f:
                        log(f'✓ WS đã kết nối (frame {f.url})')
                        bf2 = wait_bot_frame(pg, 30, key='__gvBotEnable')
                        if not bf2:
                            log('✗ Không thấy __gvBotEnable (userscript chưa boot?)')
                            return None
                        bf2.evaluate('window.__gvBotEnable()')
                        return bf2
                try:
                    pg.screenshot(path=f'/tmp/kilo/gvh_no_ws_{user}.png')
                except Exception:
                    pass
                log(f'✗ Không bắt được WS game — xem /tmp/kilo/gvh_no_ws_{user}.png')
                return None

            bf = enter_caro_and_enable()
            if not bf:
                return 1

            # ---------- BRIDGE EMBRYO CARO6 + THEO DÕI ----------
            t0 = time.time()
            last = 0
            last_game_no = None
            last_start_try = 0
            last_ws_check = 0
            ws_down_since = None

            def ws_ready_state():
                """readyState hiện tại (0=CONNECTING,1=OPEN,2=CLOSING,3=CLOSED) hoặc None."""
                try:
                    f = find_bot_frame(pg, key='__gvBotWS')
                    if not f:
                        return None
                    return f.evaluate('window.__gvBotWS ? window.__gvBotWS.readyState : null')
                except Exception:
                    return None

            def bot_frame():
                try:
                    bf.evaluate('1')
                    return bf
                except Exception:
                    pass
                return find_bot_frame(pg, key='__gvBotBridgePoll')

            while time.time() - t0 < args.runtime:
                if pg.is_closed():
                    log('[watchdog] page đã đóng → thoát để supervisor khởi động lại')
                    return 1
                pg.wait_for_timeout(200)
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

                # --- watchdog: WS mất kết nối → re-login nếu session chết → reload ---
                if now - last_ws_check >= 5:
                    last_ws_check = now
                    rs = ws_ready_state()
                    if rs == 1:
                        ws_down_since = None
                    elif ws_down_since is None:
                        ws_down_since = time.time()
                        log(f'[watchdog] WS mất (readyState={rs}, url={pg.url[:80]}) — chờ tự reconnect (max {WS_DOWN_RELOAD_S}s)')
                    elif time.time() - ws_down_since > WS_DOWN_RELOAD_S:
                        log(f'[watchdog] WS down >{WS_DOWN_RELOAD_S}s (readyState={rs}) → xử lý lại kết nối')
                        ws_down_since = time.time()
                        last_game_no = None
                        try:
                            if login_dead():
                                log('[watchdog] session chết (thấy form login) → login lại ...')
                                if not login_if_needed(tries=2):
                                    log('[watchdog] re-login thất bại — vòng sau thử lại')
                                    continue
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

            log(f'Hết runtime {int(args.runtime)}s — đóng.')
            return 0
    except SystemExit:
        log('nhận tín hiệu dừng — đóng.')
        return 0
    finally:
        if engine:
            try:
                engine.stop()
            except Exception:
                pass
        if ctx:
            try:
                ctx.close()
            except Exception:
                pass


if __name__ == '__main__':
    sys.exit(main())
