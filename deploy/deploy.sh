#!/usr/bin/env bash
# Ongoing deploy: pull latest main, sync deps, migrate the DB, rebuild the SPA, restart the
# app services. Run as the jae user (bootstrap.sh grants it a narrow passwordless-sudo rule
# for exactly the two restarts below): `sudo -u jae /opt/jae/deploy/deploy.sh`.
# Caddy is untouched — it only needs restarting if the Caddyfile itself changed.
set -euo pipefail

cd /opt/jae
git pull
uv sync
(cd client && pnpm install --frozen-lockfile)
make db-upgrade
make build
sudo systemctl restart jae-web jae-scheduler
