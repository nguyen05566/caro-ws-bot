#!/usr/bin/env python3
"""claim_game8.py — Claim VIDEO_REWARD trên game8 chess-online đến 50k coin.
Logic từ ck2.py (jieqi-core): createTable + bet cao → VIDEO_REWARD qua connection.send.
Claim cho amount tăng dần, lặp đến claim_min. Server từ chối bằng 'no response'.
"""
import time, sys, argparse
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
            if (success) {
                try {
                    const amount = response.readLong();
                    resolve({success:true, amount:amount});
                } catch(e) { resolve({success:true, amount:0, error:e.toString()}); }
            } else {
                resolve({success:false, error:'no response'});
            }
        });
        setTimeout(() => { if (!resolved) { resolved = true;
            resolve({success:false, error:'timeout'}); } }, timeoutMs);
    } catch(e) { resolve({success:false, error:e.toString()}); }
})"""

JS_CLOSE_DIALOGS = """() => {
    try { document.querySelectorAll('.msgBoxBackGround,.msgBox').forEach(el => el.remove()); return true; }
    catch(e) { return false; }
}"""

JS_BALANCE = """() => {
    const cb = document.querySelector('.chipBalance, [class*="chipBalance"], [class*="balance"]');
    if (cb && cb.textContent) { const m = cb.textContent.replace(/[^0-9]/g, ''); if (m) return m; }
    const t = document.body.innerText.match(/^(\\d{3,})/m);
    return t ? t[1] : '0';
}"""


def log(m): print(f'[{time.strftime("%H:%M:%S")}] {m}', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--claim-min', type=int, default=50000)
    ap.add_argument('--max-claims', type=int, default=300)
    ap.add_argument('--cooldown', type=float, default=4.0)
    ap.add_argument('--profile', default=PROFILE)
    args = ap.parse_args()

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=args.profile, headless=True,
            args=['--no-sandbox', '--disable-dev-shm-usage',
                  '--disable-blink-features=AutomationControlled'],
            viewport={'width': 1280, 'height': 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        log('Mở game8 chess-online ...')
        try:
            pg.goto(GAME8_URL, wait_until='networkidle', timeout=60000)
        except Exception:
            pg.goto(GAME8_URL, wait_until='domcontentloaded', timeout=60000)
        pg.wait_for_timeout(5000)
        pg.evaluate("(() => { const b = document.getElementById('g8plugin__splash-button'); if (b) b.click(); })()")
        pg.wait_for_timeout(12000)

        gf = None
        for f in pg.frames:
            if 'revision.game8.io' in f.url:
                gf = f
                break
        if not gf:
            log('X Khong tim thay game frame')
            sys.exit(1)

        bal0 = int(gf.evaluate(JS_BALANCE) or 0)
        log(f'Balance bat dau: {bal0:,} coin — muc tieu [{args.claim_min:,}]')

        ok, fail, consec_fail, total = 0, 0, 0, 0
        for i in range(args.max_claims):
            if consec_fail >= 6:
                log('[stop] 6 fail lien tiep — co the het quota')
                break
            gf.evaluate(JS_CLOSE_DIALOGS)
            time.sleep(0.3)
            r = gf.evaluate(JS_CLAIM, 15000)
            if isinstance(r, dict) and r.get('success') and r.get('amount', 0) > 0:
                amt = r['amount']
                ok += 1
                total += amt
                consec_fail = 0
                time.sleep(1)
                bal = int(gf.evaluate(JS_BALANCE) or 0)
                log(f'[{i+1}] +{amt:,} | total +{total:,} | balance {bal:,}')
                if bal >= args.claim_min:
                    log(f'>>> DAT MUC TIEU {args.claim_min:,} coin!')
                    break
            else:
                fail += 1
                consec_fail += 1
                err = (r or {}).get('error', '?')
                # createTable để kích hoạt lại điều kiện claim (như ck2)
                gf.evaluate("() => { try { createTable(); } catch(e) {} }")
                time.sleep(1)
                gf.evaluate(JS_CLOSE_DIALOGS)
                log(f'[{i+1}] fail ({err}) consec={consec_fail} — createTable để reset')
            time.sleep(args.cooldown)

        bal = int(gf.evaluate(JS_BALANCE) or 0)
        log(f'==== CLAIM DONE: {ok} OK / {fail} fail | balance cuoi: {bal:,} coin ====')
        ctx.close()


if __name__ == '__main__':
    main()
