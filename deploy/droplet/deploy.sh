#!/usr/bin/env bash
# Ship the Sir Jee backend to the droplet and restart it. Run from a repo
# checkout on your own machine, NOT on the droplet:
#
#   bash deploy/droplet/deploy.sh
#
# Ships committed HEAD via `git archive` — uncommitted work is not deployed.
# The droplet has no checkout and no GitHub credentials (the repo is private,
# and the box's existing github_deploy key is scoped to another repo), which is
# why this pushes code rather than pulling it. Most of the droplet's other apps
# are deployed the same way.
#
# First run also needs, on the droplet:
#   - /opt/sirjee-backend/.env      (scp it over; CORS_ORIGINS must list the
#                                    Vercel origin, and drop the VITE_* keys —
#                                    those are frontend build-time vars)
#   - sirjee-backend.service        -> /etc/systemd/system/
#   - websocket_upgrade.conf        -> /etc/nginx/conf.d/
#   - sirjee-api.nginx.conf         -> /etc/nginx/sites-available/sirjee-api
#                                      + symlink into sites-enabled
#   - certbot --nginx -d sirjee.duckdns.org
set -euo pipefail

DROPLET="${DROPLET:-root@64.227.153.36}"
APP_DIR="/opt/sirjee-backend"
SERVICE=sirjee-backend

echo "==> shipping committed HEAD ($(git rev-parse --short HEAD)) to $DROPLET:$APP_DIR"
git archive --format=tar HEAD backend pyproject.toml \
  | ssh "$DROPLET" "mkdir -p $APP_DIR && tar -x -C $APP_DIR"

echo "==> syncing deps"
ssh "$DROPLET" "cd $APP_DIR && .venv/bin/pip install . --quiet"

echo "==> restarting $SERVICE"
ssh "$DROPLET" "systemctl restart $SERVICE && sleep 5 && systemctl is-active $SERVICE"

echo "==> health check"
ssh "$DROPLET" "curl -fsS -m 10 http://127.0.0.1:8001/api/health && echo"

echo "==> done"
