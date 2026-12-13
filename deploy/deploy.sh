#!/usr/bin/env bash
# Deploy OmniClip's Python stack to the VPS.
# Run from the repo's python/ directory: bash deploy/deploy.sh
set -euo pipefail

HOST="${OMNICLIP_HOST:-ubuntu@43.173.53.207}"
KEY="${OMNICLIP_KEY:-$HOME/.ssh/omniclip_vps}"
TARGET="/opt/omniclip"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new "$HOST")

echo "==> syncing source to $HOST:$TARGET"
tar czf /tmp/omniclip-py.tgz \
  --exclude='.venv' --exclude='__pycache__' --exclude='data' --exclude='.pytest_cache' \
  omniclip requirements.txt pytest.ini tests scripts deploy
scp -i "$KEY" -o StrictHostKeyChecking=accept-new /tmp/omniclip-py.tgz "$HOST:/tmp/omniclip-py.tgz"

"${SSH[@]}" bash -s <<'REMOTE'
set -euo pipefail
sudo mkdir -p /opt/omniclip
sudo tar xzf /tmp/omniclip-py.tgz -C /opt/omniclip
sudo chown -R omniclip:omniclip /opt/omniclip
sudo -u omniclip mkdir -p /opt/omniclip/data/{clips,temp,campaigns/sources}

if [ ! -d /opt/omniclip/.venv ]; then
  sudo -u omniclip python3 -m venv /opt/omniclip/.venv
fi
sudo -u omniclip /opt/omniclip/.venv/bin/pip install --quiet --upgrade pip
sudo -u omniclip /opt/omniclip/.venv/bin/pip install --quiet -r /opt/omniclip/requirements.txt

sudo cp /opt/omniclip/deploy/omniclip-web.service /etc/systemd/system/
sudo cp /opt/omniclip/deploy/omniclip-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
REMOTE

echo "==> done. restart with: ssh ... 'sudo systemctl restart omniclip-web omniclip-worker'"
