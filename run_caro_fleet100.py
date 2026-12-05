#!/usr/bin/env python3
"""Fleet Caro 100xu — chạy 6 tài khoản gamevh song song trên Cloud Shell.

Mỗi tài khoản = 1 worker run_caro_nguyen066.py riêng (Chromium + embryo riêng,
profile riêng /tmp/kilo/gvh_profile_<user>), starts staggered để không dội login
cùng lúc. Worker chết/lỗi mất kết nối kéo dài → supervisor khởi động lại với
backoff tăng dần (5s → 300s). Log từng tài khoản: logs/caro_<user>.log.

Tiền cược 100xu nằm trong gamvh.user.js (betIdDefault=2, autoScale=false).

Dùng trên Cloud Shell:
  cd ~/caro-ws-bot && nohup python3 -u run_caro_fleet100.py > /tmp/caro_fleet.log 2>&1 &
  # hoặc tmux: tmux new -s caro 'python3 -u run_caro_fleet100.py'
Dừng: pkill -f run_caro_fleet100.py   (supervisor tắt cả các worker con)
"""
import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / 'logs'
PY = sys.executable or 'python3'

# 6 tài khoản user yêu cầu (pass giống nhau). Profile mặc định của worker
# (run_caro_nguyen066.py không --user) = thanhd_5707 = tài khoản đầu tiên ở đây.
ACCOUNTS = [
    ('thanhd_5707', 'tuanh123'),
    ('vietdu_36638', 'tuanh123'),
    ('khanhl_41965', 'tuanh123'),
    ('vietdu27093', 'tuanh123'),
    ('haidan_54753', 'tuanh123'),
    ('tuanhu3519', 'tuanh123'),
]

BACKOFF = [5, 15, 30, 60, 120, 300]
STAGGER_S = 20          # cách nhau bao nhiêu giây khi khởi động lần đầu
MIN_RUN_RESET_S = 600   # worker sống >10 phút không crash → reset backoff

stop_requested = False


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] [fleet] {msg}', flush=True)


def _on_term(signum, frame):
    global stop_requested
    stop_requested = True


class Worker:
    def __init__(self, user, password, runtime):
        self.user = user
        self.password = password
        self.runtime = runtime
        self.proc = None
        self.started_at = 0.0
        self.next_start = 0.0
        self.crashes = 0
        self.log_path = LOG_DIR / f'caro_{user}.log'

    def start(self):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        Path('/tmp/kilo').mkdir(parents=True, exist_ok=True)
        logf = open(self.log_path, 'ab', buffering=0)
        cmd = [PY, '-u', str(ROOT / 'run_caro_nguyen066.py'),
               '--user', self.user, '--pass', self.password,
               '--profile', f'/tmp/kilo/gvh_profile_{self.user}',
               '--runtime', str(self.runtime)]
        try:
            self.proc = subprocess.Popen(
                cmd, cwd=str(ROOT), stdout=logf, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            log(f'{self.user}: không khởi động được ({e})')
            self.proc = None
            self._schedule_restart()
            return
        finally:
            logf.close()
        self.started_at = time.time()
        log(f'{self.user}: đã chạy (pid {self.proc.pid}) → {self.log_path}')

    def _schedule_restart(self):
        delay = BACKOFF[min(self.crashes, len(BACKOFF) - 1)]
        self.crashes += 1
        self.next_start = time.time() + delay
        log(f'{self.user}: restart sau {delay}s (lần {self.crashes})')

    def poll(self):
        if self.proc is None:
            if time.time() >= self.next_start:
                self.start()
            return
        rc = self.proc.poll()
        if rc is None:
            return
        lived = time.time() - self.started_at
        log(f'{self.user}: worker exited rc={rc} sau {int(lived)}s')
        self.proc = None
        if lived >= MIN_RUN_RESET_S:
            self.crashes = 0
        if not stop_requested:
            self._schedule_restart()

    def stop(self):
        if not self.proc or self.proc.poll() is not None:
            return
        pid = self.proc.pid
        log(f'{self.user}: dừng worker (pid {pid})')
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except OSError:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                return
        try:
            self.proc.wait(timeout=10)
        except Exception:
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except OSError:
                pass
        self.proc = None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runtime', type=float, default=8 * 3600,
                    help='giây cho mỗi worker (mặc định 8h như bản đơn)')
    ap.add_argument('--stagger', type=int, default=STAGGER_S,
                    help='giây giãn cách khởi động giữa các tài khoản')
    ap.add_argument('--accounts', nargs='*', default=None,
                    help='chỉ chạy các user này (mặc định: cả 6)')
    args = ap.parse_args()

    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)

    wanted = set(args.accounts) if args.accounts else None
    workers = [Worker(u, p, args.runtime) for u, p in ACCOUNTS
               if wanted is None or u in wanted]
    if not workers:
        log('không có tài khoản nào khớp --accounts')
        return 1
    log(f'fleet {len(workers)} tài khoản, cược 100xu, runtime/worker={int(args.runtime)}s')

    # khởi động đầu: giãn cách để login không dội cùng lúc + RAM tăng từ từ
    for i, w in enumerate(workers):
        if stop_requested:
            break
        w.start()
        if i < len(workers) - 1 and args.stagger > 0:
            time.sleep(args.stagger)

    try:
        while not stop_requested:
            for w in workers:
                w.poll()
            time.sleep(2)
    finally:
        log('đang tắt các worker ...')
        for w in workers:
            w.stop()
    log('fleet đã dừng.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
