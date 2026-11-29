#!/usr/bin/env python3
"""bot_supervisor.py — giám sát các bot caro trong sandbox KAI (proot/Android).

Vì sao cần:
  Android bị hết RAM sẽ SIGKILL (exit 137) tiến trình nặng nhất trong nhóm app —
  thường là chính shell/kilo của KAI. Mỗi bot cào = 1 Chromium + 1 engine qemu
  (~300MB), chạy 2 bot là nén hết RAM của máy.

Coi:
  - Tự khởi động lại bot khi bot chết (backoff).
  - Canh MemAvailable: RAM thấp thì dừng bot ít quan trọng trước, RAM cao thì bật lại
    → shell KAI không bị oom-kill nữa.
  - Dọn core dump qemu (*.core) và xoay log.
  - Bot chạy start_new_session=True nên không bị kéo theo khi shell KAI đóng.

Dùng:
  python3 bot_supervisor.py daemon     # chạy nền (tự tách khỏi shell)
  python3 bot_supervisor.py start      # chạy foreground (Ctrl-C để dừng)
  python3 bot_supervisor.py status
  python3 bot_supervisor.py stop
"""
import argparse
import json
import os
import resource
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / 'logs'
PID_FILE = ROOT / '.supervisor.pid'
STATE_FILE = ROOT / '.supervisor_state.json'
PY = sys.executable or 'python3'

MEM_LOW_MB = int(os.environ.get('CARO_MEM_LOW_MB', '450'))
MEM_HIGH_MB = int(os.environ.get('CARO_MEM_HIGH_MB', '800'))
MEM_CRITICAL_MB = int(os.environ.get('CARO_MEM_CRITICAL_MB', '220'))
CHECK_INTERVAL = 5
RESTART_BACKOFF = [5, 15, 30, 60]

BOTS = [
    {
        'name': 'bot1',
        'priority': 2,
        'match': 'caro_game8.py',
        'cmd': [PY, '-u', 'caro_game8.py',
                '--g8-session', 'game8_session.json',
                '--vh-session', 'gamevh_session.json',
                '--profile', '/tmp/kilo/gvh_profile_gamevh_bot1'],
    },
    {
        'name': 'bot2',
        'priority': 1,
        'match': 'run_caro_nguyen066.py',
        'cmd': [PY, '-u', 'run_caro_nguyen066.py',
                '--profile', '/tmp/kilo/gvh_profile_nguyen066'],
    },
]


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] [sup] {msg}', flush=True)


def child_limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def mem_available_mb():
    try:
        with open('/proc/meminfo') as f:
            for line in f:
                if line.startswith('MemAvailable:'):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 99999


def proc_cmdline(pid):
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as f:
            return f.read().replace(b'\0', b' ').decode(errors='replace')
    except OSError:
        return ''


def proc_rss_mb(pid):
    try:
        with open(f'/proc/{pid}/status') as f:
            for line in f:
                if line.startswith('VmRSS:'):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 0


def kill_tree(pid, grace=10):
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            return
    deadline = time.time() + grace
    while time.time() < deadline:
        if not os.path.exists(f'/proc/{pid}'):
            return
        time.sleep(0.5)
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except OSError:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def cleanup_cores():
    removed = 0
    for base in (ROOT, Path('/tmp/kilo')):
        if not base.exists():
            continue
        for p in base.rglob('*.core'):
            try:
                size = p.stat().st_size
                p.unlink()
                removed += size
            except OSError:
                pass
    if removed:
        log(f'dọn core dump: giải phóng {removed / 1024 / 1024:.0f}MB')


def rotate_logs():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    for p in LOG_DIR.glob('*.log'):
        try:
            if p.stat().st_size > 64 * 1024 * 1024:
                tail = p.read_bytes()[-4 * 1024 * 1024:]
                p.write_bytes(tail)
                log(f'xoay log {p.name}')
        except OSError:
            pass


class Bot:
    def __init__(self, spec):
        self.name = spec['name']
        self.priority = spec.get('priority', 1)
        self.match = spec.get('match', '')
        self.cmd = spec['cmd']
        self.proc = None
        self.paused = False
        self.restarts = 0
        self.next_start = 0.0
        self.started_at = 0.0
        self.last_rc = None

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        logf = open(LOG_DIR / f'{self.name}.log', 'ab', buffering=0)
        try:
            self.proc = subprocess.Popen(
                self.cmd, cwd=str(ROOT), stdout=logf, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True,
                preexec_fn=child_limits)
        except OSError as e:
            log(f'{self.name}: không khởi động được ({e})')
            self.proc = None
            self.next_start = time.time() + 30
            return
        finally:
            logf.close()
        self.started_at = time.time()
        self.paused = False
        log(f'{self.name}: đã chạy (pid {self.proc.pid}) — {" ".join(self.cmd[1:])}')

    def stop(self, reason=''):
        if not self.running():
            self.proc = None
            return
        pid = self.proc.pid
        log(f'{self.name}: dừng (pid {pid}) {reason}')
        kill_tree(pid)
        try:
            self.proc.wait(5)
        except Exception:
            pass
        self.proc = None

    def pause(self, reason):
        if self.paused or not self.running():
            return
        self.stop(reason)
        self.paused = True

    def resume(self):
        if not self.paused:
            return
        self.paused = False
        self.next_start = 0
        self.start()


def takeover(bots):
    me = os.getpid()
    killed = 0
    for bot in bots:
        if not bot.match:
            continue
        for entry in os.listdir('/proc'):
            if not entry.isdigit():
                continue
            pid = int(entry)
            if pid == me:
                continue
            cmd = proc_cmdline(pid)
            if bot.match in cmd and 'bot_supervisor.py' not in cmd:
                try:
                    kill_tree(pid, grace=5)
                    killed += 1
                except OSError:
                    pass
    if killed:
        log(f'takeover: dừng {killed} tiến trình bot cũ')
        time.sleep(3)


def cleanup_orphans():
    live = set()
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f'/proc/{pid}/status') as f:
                for line in f:
                    if line.startswith('PPid:'):
                        live.add((pid, int(line.split()[1])))
                        break
        except OSError:
            continue
    parents = {ppid for _, ppid in live}
    orphans = []
    for pid, ppid in live:
        if ppid == 1 and 'qemu-x86_64-static' in proc_cmdline(pid):
            orphans.append(pid)
    for pid in orphans:
        log(f'dọn engine qemu mồ côi (pid {pid})')
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return len(orphans)


def save_state(bots):
    data = {b.name: {'pid': b.proc.pid if b.running() else None,
                      'paused': b.paused,
                      'rss_mb': proc_rss_mb(b.proc.pid) if b.running() else 0,
                      'restarts': b.restarts} for b in bots}
    try:
        STATE_FILE.write_text(json.dumps(data, indent=1))
    except OSError:
        pass


def run(bots, takeover_bots=False):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()))
    bots = [b if isinstance(b, Bot) else Bot(b) for b in bots]
    if takeover_bots:
        takeover(bots)

    stopping = {'v': False}

    def on_signal(signum, frame):
        stopping['v'] = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    log(f'RAM: mem_available<{MEM_LOW_MB}MB → dừng bot ít quan trọng; '
        f'> {MEM_HIGH_MB}MB → bật lại (hiện {mem_available_mb()}MB)')

    last_cleanup = 0
    last_rotate = 0
    last_orphan = 0
    while not stopping['v']:
        now = time.time()
        for bot in bots:
            if bot.paused:
                continue
            if bot.running():
                rc = bot.proc.poll()
                if rc is not None:
                    bot.last_rc = rc
                    uptime = now - bot.started_at
                    bot.restarts += 1
                    if uptime > 300:
                        bot.restarts = 0
                    delay = RESTART_BACKOFF[min(bot.restarts - 1, len(RESTART_BACKOFF) - 1)]
                    bot.next_start = now + delay
                    bot.proc = None
                    log(f'{bot.name}: chết (rc={rc}, chạy {uptime:.0f}s) — khởi động lại sau {delay}s')
            elif bot.next_start <= now:
                bot.start()

        avail = mem_available_mb()
        if avail < MEM_CRITICAL_MB:
            for bot in sorted(bots, key=lambda b: -b.priority):
                bot.pause(f'RAM rất thấp ({avail}MB)')
            if all(b.paused or not b.running() for b in bots):
                log(f'RAM {avail}MB — đã dừng toàn bộ bot để cứu shell KAI')
        elif avail < MEM_LOW_MB:
            for bot in sorted(bots, key=lambda b: -b.priority):
                if bot.running():
                    bot.pause(f'RAM thấp ({avail}MB)')
                    break
        elif avail > MEM_HIGH_MB:
            for bot in sorted(bots, key=lambda b: b.priority):
                if bot.paused:
                    bot.resume()
                    break

        if now - last_cleanup > 300:
            cleanup_cores()
            last_cleanup = now
        if now - last_rotate > 900:
            rotate_logs()
            last_rotate = now
        if now - last_orphan > 60:
            cleanup_orphans()
            last_orphan = now
        save_state(bots)
        time.sleep(CHECK_INTERVAL)

    log('dừng supervisor')
    for bot in bots:
        bot.stop('shutdown')
    try:
        PID_FILE.unlink()
    except OSError:
        pass


def read_pid():
    try:
        pid = int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return None
    if os.path.exists(f'/proc/{pid}'):
        return pid
    return None


def cmd_status():
    pid = read_pid()
    avail = mem_available_mb()
    print(f'supervisor: {"đang chạy (pid %s)" % pid if pid else "không chạy"} | MemAvailable {avail}MB')
    try:
        state = json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        state = {}
    for name, info in state.items():
        print(f'  {name}: pid={info.get("pid")} paused={info.get("paused")} '
              f'rss={info.get("rss_mb")}MB restarts={info.get("restarts")}')
    for spec in BOTS:
        for entry in os.listdir('/proc'):
            if not entry.isdigit():
                continue
            cmd = proc_cmdline(entry)
            if spec['match'] in cmd and 'bot_supervisor.py' not in cmd:
                print(f'  {spec["name"]}: proc {entry} rss={proc_rss_mb(int(entry))}MB :: {cmd.strip()[:110]}')


def cmd_stop():
    pid = read_pid()
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
            log(f'đã gửi SIGTERM cho supervisor pid {pid}')
        except OSError as e:
            log(f'không dừng được supervisor: {e}')
    else:
        log('supervisor không chạy')
    for bot in BOTS:
        for entry in os.listdir('/proc'):
            if not entry.isdigit():
                continue
            cmd = proc_cmdline(entry)
            if bot['match'] in cmd and 'bot_supervisor.py' not in cmd:
                try:
                    os.kill(int(entry), signal.SIGTERM)
                    log(f'dừng {bot["name"]} (pid {entry})')
                except OSError:
                    pass


def daemonize():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if os.fork() > 0:
        return
    os.setsid()
    if os.fork() > 0:
        os._exit(0)
    fd = os.open(os.devnull, os.O_RDWR)
    os.dup2(fd, 0)
    out = open(LOG_DIR / 'supervisor.log', 'ab', buffering=0)
    os.dup2(out.fileno(), 1)
    os.dup2(out.fileno(), 2)
    os.close(fd)
    run(BOTS, takeover_bots=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', nargs='?', default='status',
                    choices=['start', 'daemon', 'status', 'stop'])
    ap.add_argument('--no-takeover', action='store_true')
    args = ap.parse_args()
    if args.mode == 'status':
        cmd_status()
    elif args.mode == 'stop':
        cmd_stop()
    elif args.mode == 'daemon':
        daemonize()
    else:
        run(BOTS, takeover_bots=not args.no_takeover)


if __name__ == '__main__':
    main()
