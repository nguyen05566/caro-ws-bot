#!/bin/bash
# Deploy fleet Caro 100xu (6 tài khoản) lên Cloud Shell VM — chạy ngay trên VM:
#   bash deploy_caro_cloudshell.sh
# Script idempotent: đã clone rồi thì git pull, đã cài deps rồi vẫn chạy lại được.
set -e
cd "$HOME"

REPO_URL="https://github.com/nguyen05566/caro-ws-bot.git"
DIR="$HOME/caro-ws-bot"

if [ -d "$DIR/.git" ]; then
  echo "== git pull =="
  git -C "$DIR" pull --ff-only || git -C "$DIR" pull
else
  echo "== git clone (repo private cần GITHUB_TOKEN trong env nếu chưa có credential) =="
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    git clone "https://x-access-token:${GITHUB_TOKEN}@github.com/nguyen05566/caro-ws-bot.git" "$DIR"
  else
    git clone "$REPO_URL" "$DIR"
  fi
fi
cd "$DIR"
chmod +x embryo-engine/pbrain-embryo embryo-engine/pbrain-embryo.x86_64 2>/dev/null || true
mkdir -p /tmp/kilo logs

echo "== python deps =="
python3 -c "import playwright" 2>/dev/null || pip install -q playwright websockets
python3 - <<'PY'
import subprocess, sys
# cài chromium kèm deps hệ thống nếu thiếu (Cloud Shell có quyền sudo)
r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], capture_output=True, text=True)
print(r.stdout[-500:], r.stderr[-500:])
PY

echo "== dừng fleet cũ (nếu có) =="
pkill -f run_caro_fleet100.py 2>/dev/null || true
pkill -f run_caro_nguyen066.py 2>/dev/null || true
sleep 3
tmux kill-session -t caro 2>/dev/null || true

echo "== chạy fleet trong tmux session 'caro' (6 acc, 100xu) =="
tmux new-session -d -s caro "python3 -u run_caro_fleet100.py --runtime ${CARO_RUNTIME:-28800} 2>&1 | tee /tmp/caro_fleet.log"

sleep 8
echo "== tmux sessions =="; tmux ls || true
echo "== fleet log =="; tail -n 30 /tmp/caro_fleet.log || true
echo "== theo dõi: tmux attach -t caro   |   tail -f /tmp/caro_fleet.log logs/caro_*.log"
echo "== dừng: pkill -f run_caro_fleet100.py"
