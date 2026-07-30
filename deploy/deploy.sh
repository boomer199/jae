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

# Load prod env (DATABASE_URL etc.) so db-upgrade and build see RDS, not local SQLite.
set -a
# shellcheck disable=SC1091  # generated on the box by fetch-secrets.sh, not present in the repo
source /etc/jae/jae.env
set +a

make db-upgrade
make build

# Two separate calls: bootstrap.sh's sudoers rule grants exactly these two exact commands,
# not a single batched "restart jae-web jae-scheduler" invocation.
sudo systemctl restart jae-web
sudo systemctl restart jae-scheduler
