#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""signup_game8.py — tạo tài khoản game8.io mới cho bot caro gamevh.

Dùng reCAPTCHA v2 image solver ONNX từ dự án CaptchaRaptor/captchaplugin
(type model + grid model), chạy CPU qua onnxruntime trong /tmp/opencode/captcha-venv.

Chạy:
  python3 signup_game8.py
  python3 signup_game8.py --email botcaro99@gmail.com --out game8_session_bot2.json

Kết quả:
  - storage_state → game8_session_bot2.json (dùng cho caro_game8.py)
  - email/password → game8_bot2_credentials.json (KHÔNG commit)
"""
import argparse
import json
import os
import random
import re
import string
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_SITE = Path('/tmp/opencode/captcha-venv/lib/python3.11/site-packages')
if VENV_SITE.exists():
    sys.path.insert(0, str(VENV_SITE))
BIN_DIR = Path('/tmp/opencode/bin')
os.environ['PATH'] = str(BIN_DIR) + os.pathsep + os.environ.get('PATH', '')

from playwright.sync_api import sync_playwright

SITE = 'https://game8.io'
CHROME_CANDIDATES = [
    os.environ.get('CHROME_PATH') or '',
    '/root/.cache/ms-playwright/chromium-1254/chrome-linux-arm64/chrome',
    '/root/.cache/ms-playwright/chromium_headless_shell-1254/chrome-headless-shell-linux-arm64/chrome-headless-shell',
]
MODEL_DIR = Path('/tmp/opencode/models/raptor')
GRID_MODEL_PATH = MODEL_DIR / 'grid.onnx'
GRID_META_PATH = MODEL_DIR / 'grid.meta.json'
TYPE_MODEL_PATH = MODEL_DIR / 'type.onnx'
FIRST = ['Caro', 'Bot', 'Gomoku', 'Nhat', 'Minh', 'Huy', 'Linh', 'Khoa']
LAST = ['Nguyen', 'Tran', 'Le', 'Pham', 'Vo', 'Dang', 'Bui']
ALIASES = {
    'fire': 'hydrants', 'hydrant': 'hydrants', 'fire_hydrant': 'hydrants', 'firehydrant': 'hydrants',
    'bicycle': 'bicycles', 'bikes': 'bicycles', 'bike': 'bicycles',
    'boat': 'boats', 'boats': 'boats',
    'bridge': 'bridges', 'bridges': 'bridges',
    'bus': 'buses',
    'car': 'cars',
    'chimney': 'chimney', 'chimneys': 'chimney',
    'crosswalk': 'crosswalks', 'zebra': 'crosswalks', 'pedestrian': 'crosswalks',
    'motorcycle': 'motorcycles',
    'mountain': 'mountains',
    'palm': 'palm', 'palms': 'palm',
    'parking': 'parkingmeter', 'parking_meter': 'parkingmeter', 'parkingmeters': 'parkingmeter',
    'stair': 'stairs',
    'taxis': 'taxi',
    'tractor': 'tractors',
    'traffic': 'trafficlights', 'traffic_light': 'trafficlights',
    'traffic_lights': 'trafficlights', 'trafficlight': 'trafficlights', 'lights': 'trafficlights',
}
TYPE_INDEX = {
    'boats': 0, 'motorcycles': 1, 'palm': 2, 'parkingmeter': 3, 'stairs': 4, 'taxi': 5,
    'tractors': 6, 'bicycles': 7, 'cars': 8, 'hydrants': 9, 'crosswalks': 10, 'buses': 11,
    'trafficlights': 12, 'bridges': 13, 'chimney': 14, 'mountains': 15,
}
THR_TYPE = {
    'default': 0.50, 'hydrants': 0.144, 'bridges': 0.629, 'boats': 0.13, 'cars': 0.205,
    'crosswalks': 0.61, 'taxi': 0.386, 'bicycles': 0.423, 'trafficlights': 0.331,
    'motorcycles': 0.273, 'stairs': 0.168, 'mountains': 0.25, 'tractors': 0.39,
    'buses': 0.535, 'palm': 0.446, 'parkingmeter': 0.126, 'chimney': 0.222,
}
GRID_META = json.loads(GRID_META_PATH.read_text()) if GRID_META_PATH.exists() else {}
GRID_TYPE_TO_INDEX = GRID_META.get('type_to_index') or {}
GRID_THRESHOLDS = dict(GRID_META.get('thresholds_by_type') or {})
KNOWN_TYPES = set(TYPE_INDEX.keys())


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


def chrome_path():
    for p in CHROME_CANDIDATES:
        if p and Path(p).exists():
            return p
    raise RuntimeError('Không tìm thấy Chromium — đặt CHROME_PATH=...')


def random_identity(email_domain):
    first = random.choice(FIRST)
    last = random.choice(LAST)
    num = random.randint(10000, 99999)
    password = ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(14))
    return {
        'firstName': first,
        'lastName': last,
        'phone': f'09{random.randint(10000000, 99999999)}',
        'birthDate': f'19{random.randint(80, 99)}-{random.randint(1, 12):02d}-{random.randint(1, 28):02d}',
        'email': f'{first.lower()}{last.lower()}{num}@{email_domain}',
        'password': password,
    }


def open_signup(page):
    page.get_by_role('button', name='Sign In').first.click(timeout=6000)
    page.wait_for_timeout(800)
    page.get_by_text('Sign Up now').first.click(timeout=6000)
    page.wait_for_timeout(1500)


def fill_identity(page, ident):
    for name in ('firstName', 'lastName', 'phone', 'birthDate', 'email', 'password'):
        page.fill(f'input[name={name}]', str(ident[name]))


class ImageCaptchaSolver:
    def __init__(self):
        import cv2
        import numpy as np
        import onnxruntime as ort
        self.cv2 = cv2
        self.np = np
        for path in (GRID_MODEL_PATH, GRID_META_PATH, TYPE_MODEL_PATH):
            if not path.exists():
                raise RuntimeError(f'Thiếu model ONNX: {path}')
        self.grid_meta = json.loads(GRID_META_PATH.read_text())
        self.grid_size = int(self.grid_meta.get('image_size') or 450)
        self.grid_type_to_index = GRID_TYPE_TO_INDEX
        self.grid_thresholds = GRID_THRESHOLDS
        providers = ['CPUExecutionProvider']
        self.grid_session = ort.InferenceSession(str(GRID_MODEL_PATH), providers=providers)
        self.type_session = ort.InferenceSession(str(TYPE_MODEL_PATH), providers=providers)

    def tensor(self, image_bytes, size):
        np = self.np
        img = self.cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), self.cv2.IMREAD_COLOR)
        if img is None:
            return None
        img = self.cv2.resize(img, (size, size), interpolation=self.cv2.INTER_AREA)
        img = self.cv2.cvtColor(img, self.cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        img = (img - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
        return np.transpose(img, (2, 0, 1))[None, ...]

    def normalize_label(self, prompt):
        text = (prompt or '').lower()
        match = re.search(r'\b(?:with|containing|contain|show|showing|depict|depicts|including|among)\s+(?:an?\s+)?([a-z_]+)', text)
        raw = match.group(1) if match else (text.split()[-1] if text.split() else '')
        label = ALIASES.get(raw, raw)
        if label in KNOWN_TYPES:
            return label
        if raw + 's' in KNOWN_TYPES:
            return raw + 's'
        return None

    def resolve_type_index(self, label):
        if label in TYPE_INDEX:
            return int(TYPE_INDEX[label])
        return None

    def type_threshold(self, label):
        return float(THR_TYPE.get(label, THR_TYPE['default']))

    def predict_grid(self, image_bytes):
        x = self.tensor(image_bytes, self.grid_size)
        if x is None:
            return None
        logits = self.grid_session.run(None, {'input': x})[0][0]
        return 1.0 / (1.0 + self.np.exp(-logits))

    def predict_type(self, image_bytes):
        x = self.tensor(image_bytes, 100)
        if x is None:
            return None
        logits = self.type_session.run(None, {'input': x})[0][0]
        return 1.0 / (1.0 + self.np.exp(-logits))

    def grab_tile_images(self, bframe, count):
        import io
        try:
            table_bytes = bframe.locator('#rc-imageselect-target').screenshot(timeout=20000)
        except Exception:
            table_bytes = None
        if table_bytes:
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(table_bytes)).convert('RGB')
                try:
                    im.save('/tmp/kilo/dbg_table.png')
                except Exception:
                    pass
                boxes = []
                try:
                    tbl_box = bframe.locator('#rc-imageselect-target').bounding_box()
                    if tbl_box:
                        for idx in range(count):
                            td_box = bframe.locator('#rc-imageselect-target td').nth(idx).bounding_box()
                            if not td_box:
                                boxes = []
                                break
                            boxes.append((
                                max(0, int(round(td_box['x'] - tbl_box['x']))),
                                max(0, int(round(td_box['y'] - tbl_box['y']))),
                                min(im.size[0], int(round(td_box['x'] - tbl_box['x'] + td_box['width']))),
                                min(im.size[1], int(round(td_box['y'] - tbl_box['y'] + td_box['height']))),
                            ))
                except Exception:
                    boxes = []
                if not boxes:
                    cols = 4 if count >= 16 else 3
                    rows = (count + cols - 1) // cols
                    w, h = im.size
                    tw, thh = w / cols, h / rows
                    boxes = []
                    for idx in range(count):
                        r, c = divmod(idx, cols)
                        boxes.append((int(round(c * tw)), int(round(r * thh)), int(round((c + 1) * tw)), int(round((r + 1) * thh))))
                out = []
                for box in boxes:
                    tile = im.crop(box)
                    if tile.size[0] < 8 or tile.size[1] < 8:
                        return None
                    buf = io.BytesIO()
                    tile.save(buf, format='PNG')
                    out.append(buf.getvalue())
                return out
            except Exception:
                pass
        out = []
        for idx in range(count):
            cell = bframe.locator('#rc-imageselect-target td').nth(idx)
            wrapper = cell.locator('.rc-image-tile-wrapper')
            image_bytes = None
            try:
                image_bytes = wrapper.screenshot(timeout=10000) if wrapper.count() else cell.screenshot(timeout=10000)
            except Exception:
                try:
                    image_bytes = cell.screenshot(timeout=10000)
                except Exception:
                    image_bytes = None
            if image_bytes is None:
                return None
            out.append(image_bytes)
        return out

    @staticmethod
    def find_frames(page):
        anchor = next((f for f in page.frames if '/recaptcha/api2/anchor?' in (f.url or '')), None)
        bframes = [f for f in page.frames if '/recaptcha/api2/bframe?' in (f.url or '')]
        bframe = None
        for bf in bframes:
            try:
                loc = bf.locator('#rc-imageselect-target')
                if loc.count() > 0 and loc.first.is_visible():
                    bframe = bf
                    break
            except Exception:
                continue
        if bframe is None:
            for bf in bframes:
                try:
                    if bf.locator('#rc-imageselect-target').count() > 0:
                        bframe = bf
                        break
                except Exception:
                    continue
        if bframe is None and bframes:
            bframe = bframes[0]
        return anchor, bframe

    def solve(self, page, rounds=4):
        anchor, _ = self.find_frames(page)
        deadline = time.time() + 15
        while anchor is None and time.time() < deadline:
            page.wait_for_timeout(500)
            anchor, _ = self.find_frames(page)
        if anchor is None:
            log('[captcha] không thấy anchor frame')
            return None

        try:
            anchor.locator('#recaptcha-anchor').click(timeout=6000)
        except Exception:
            pass

        fails_same = 0
        for attempt in range(1, rounds + 1):
            bframe = None
            deadline = time.time() + 15
            while time.time() < deadline:
                _, bframe = self.find_frames(page)
                if bframe and bframe.locator('#rc-imageselect-target img').count() >= 9:
                    break
                bframe = None
                page.wait_for_timeout(500)
            if bframe is None:
                log(f'[captcha] lần {attempt}/{rounds}: không thấy image challenge')
                return None

            prompt = ' '.join(bframe.locator('#rc-imageselect').inner_text().split())
            label = self.normalize_label(prompt)
            tiles = bframe.locator('#rc-imageselect-target img')
            count = tiles.count()
            log(f'[captcha] lần {attempt}/{rounds}: {count} tile — {prompt[:100]}')

            picks = []
            probs = []
            if not label:
                log('[captcha] không xác định được label — bấm skip/verify')
            elif count >= 16:
                class_idx = self.grid_type_to_index.get(label)
                thr16 = self.grid_thresholds.get(label) or []
                if class_idx is None or len(thr16) < 16:
                    log(f'[captcha] label "{label}" không có trong grid model — skip')
                else:
                    try:
                        table_bytes = bframe.locator('#rc-imageselect-target').screenshot(timeout=20000)
                    except Exception:
                        table_bytes = None
                    if table_bytes:
                        grid_probs = self.predict_grid(table_bytes)
                        if grid_probs is not None and len(grid_probs) > class_idx:
                            probs = [float(v) for v in grid_probs[class_idx]]
                            picks = [i for i in range(count) if i < len(probs) and probs[i] > float(thr16[i])]
                            log('[captcha] grid probs=' + ','.join(f'{p:.2f}' for p in probs))
                        else:
                            log('[captcha] grid predict thất bại — skip')
                    else:
                        log('[captcha] không chụp được bảng — skip')
            else:
                type_idx = self.resolve_type_index(label)
                thr = self.type_threshold(label)
                if type_idx is None:
                    log(f'[captcha] label "{label}" không có trong type model — skip')
                else:
                    tile_images = self.grab_tile_images(bframe, count)
                    if not tile_images or len(tile_images) < count:
                        log('[captcha] screenshot tile thất bại — bấm skip')
                        return None
                    for idx in range(count):
                        probs_tile = self.predict_type(tile_images[idx])
                        p = float(probs_tile[type_idx]) if probs_tile is not None and len(probs_tile) > type_idx else 0.0
                        probs.append(p)
                        if p > thr:
                            picks.append(idx)
                    log('[captcha] type probs=' + ','.join(f'{p:.2f}' for p in probs))

            log('[captcha] chọn ' + (','.join(str(i + 1) for i in picks) or '(none)')
                + ' conf=' + ','.join(f'{probs[i]:.2f}' for i in picks if i < len(probs)))
            if not picks:
                log('[captcha] không tile nào vượt threshold — reload challenge mới')
                try:
                    bframe.locator('#recaptcha-reload-button').click(timeout=5000)
                    page.wait_for_timeout(2500)
                except Exception:
                    pass
                continue
            for idx in picks:
                try:
                    bframe.evaluate(f"""(i) => {{
                        const tds = document.querySelectorAll('#rc-imageselect-target td');
                        const td = tds[i];
                        if (td) td.click();
                    }}""", idx)
                    page.wait_for_timeout(400)
                except Exception as e:
                    log(f'[captcha] click tile {idx} loi: {e}')

            try:
                sel_info = bframe.evaluate("""() => {
                    const tds = [...document.querySelectorAll('#rc-imageselect-target td')];
                    return tds.map((td, i) => ({i, cls: (td.className || '').slice(0, 60), text: (td.textContent || '').trim().slice(0, 30)}));
                }""")
                log(f'[captcha] debug tiles: {sel_info}')
            except Exception as e:
                log(f'[captcha] debug tiles loi: {e}')
            page.wait_for_timeout(1500)
            try:
                bframe.locator('#recaptcha-verify-button').click(timeout=8000)
            except Exception:
                try:
                    bframe.evaluate("() => { const b = document.querySelector('#recaptcha-verify-button'); if (b) b.click(); }")
                except Exception:
                    pass

            page.wait_for_timeout(6000)
            try:
                after = ' '.join(bframe.locator('#rc-imageselect').inner_text().split())
                log(f'[captcha] sau verify: {after[:110]}')
                low = after.lower()
                if 'please try again' in low or 'please select all' in low or 'multiple correct' in low:
                    fails_same += 1
                else:
                    fails_same = 0
                if fails_same >= 2 and count < 16:
                    log('[captcha] challenge lặp fail — reload challenge mới')
                    try:
                        bframe.locator('#recaptcha-reload-button').click(timeout=5000)
                        page.wait_for_timeout(2500)
                    except Exception:
                        pass
                    fails_same = 0
            except Exception:
                pass
            anchor, _ = self.find_frames(page)
            checked = False
            if anchor:
                try:
                    checked = anchor.locator('#recaptcha-anchor').get_attribute('aria-checked') == 'true'
                except Exception:
                    checked = False
            if checked:
                token = page.locator('[name=g-recaptcha-response]').first.evaluate('(e) => e.value')
                if token:
                    log(f'[captcha] OK token={len(token)} ký tự')
                    return token

        return None


def solve_captcha(page, ident, attempts=3):
    try:
        solver = ImageCaptchaSolver()
    except Exception as e:
        log(f'[captcha] X khởi tạo solver: {type(e).__name__}: {str(e)[:200]}')
        return None
    for i in range(1, attempts + 1):
        log(f'[captcha] lần {i}/{attempts} ...')
        token = solver.solve(page, rounds=12)
        if token:
            return token
        if i < attempts:
            try:
                page.reload(wait_until='domcontentloaded', timeout=45000)
                page.wait_for_timeout(1200)
                open_signup(page)
                fill_identity(page, ident)
            except Exception as e:
                log(f'[captcha] reload lỗi: {type(e).__name__}: {str(e)[:160]}')
                return None
    return None


def main():
    ap = argparse.ArgumentParser(description='Đăng ký account game8.io mới')
    ap.add_argument('--email', default=None)
    ap.add_argument('--email-domain', default='example.com')
    ap.add_argument('--out', default=str(ROOT / 'game8_session_bot2.json'))
    ap.add_argument('--credentials', default=str(ROOT / 'game8_bot2_credentials.json'))
    ap.add_argument('--captcha-attempts', type=int, default=3)
    args = ap.parse_args()

    ident = random_identity(args.email_domain)
    if args.email:
        ident['email'] = args.email
    log(f'[signup] email={ident["email"]} nick={ident["firstName"]} {ident["lastName"]}')

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True, executable_path=chrome_path(),
            args=['--no-sandbox', '--disable-dev-shm-usage',
                  '--disable-blink-features=AutomationControlled'])
        ctx = browser.new_context(viewport={'width': 1280, 'height': 900})
        page = ctx.new_page()
        response_box = {}

        def on_response(r):
            if '/api/auth/register' in r.url:
                try:
                    response_box['body'] = r.text()
                    response_box['status'] = r.status
                except Exception:
                    pass

        page.on('response', on_response)
        try:
            page.goto(SITE, wait_until='domcontentloaded', timeout=45000)
            page.wait_for_timeout(1500)
            open_signup(page)
            fill_identity(page, ident)

            token = solve_captcha(page, ident, args.captcha_attempts)
            if not token:
                log('X Không giải được captcha — thử lại sau')
                return 1

            page.evaluate("(t) => { const e = document.querySelector('[name=g-recaptcha-response]'); if (e) e.value = t; }", token)
            page.get_by_role('button', name='Sign Up').click(timeout=8000)
            page.wait_for_timeout(5000)
            body = response_box.get('body', '')
            log(f'[signup] register HTTP {response_box.get("status")}: {body[:220]}')
            compact = body.replace(' ', '')
            if response_box.get('status') in (200, 201) and '"success":true' in compact:
                log('[signup] đăng ký thành công')
            else:
                log('X Đăng ký không thành công')
                return 1

            cookies = ctx.cookies(SITE)
            names = [c['name'] for c in cookies]
            if not any('AccessToken' in n for n in names):
                log(f'[signup] chưa thấy AccessToken (cookies: {names}) — có thể cần verify email')
            ctx.storage_state(path=args.out)
            log(f'[signup] đã lưu session → {args.out}')

            Path(args.credentials).write_text(json.dumps(ident, indent=2))
            os.chmod(args.credentials, 0o600)
            log(f'[signup] đã lưu thông tin account → {args.credentials}')
            return 0
        except Exception as e:
            log(f'X lỗi: {type(e).__name__}: {str(e)[:300]}')
            return 1
        finally:
            browser.close()


if __name__ == '__main__':
    sys.exit(main())
