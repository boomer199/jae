#!/usr/bin/env bash
# One-time EC2 box setup (Terraform user_data runs this after cloning /opt/jae): installs
# uv/Node/Caddy/aws-cli, creates the jae user, fetches secrets, builds the app, applies
# migrations, and installs + starts the three systemd units. Idempotent where practical —
# safe to re-run by hand.
set -euo pipefail

JAE_HOME=/opt/jae
JAE_USER=jae
REPO_URL="${JAE_REPO_URL:-}"
BRANCH="${JAE_BRANCH:-main}"

log() { echo "[bootstrap] $*"; }

# --- prerequisites -------------------------------------------------------------------------
apt-get update
apt-get install -y curl unzip ca-certificates gnupg git make libreoffice-writer

# --- jae system user (home=/opt/jae so uv/pnpm/corepack caches land somewhere writable) ----
if ! id -u "$JAE_USER" &>/dev/null; then
  log "creating system user $JAE_USER"
  useradd --system --home-dir "$JAE_HOME" --no-create-home --shell /usr/sbin/nologin "$JAE_USER"
fi

# --- /opt/jae: Terraform user_data normally clones this before calling bootstrap.sh --------
if [[ ! -d "$JAE_HOME/.git" ]]; then
  : "${REPO_URL:?$JAE_HOME is not a git checkout and JAE_REPO_URL is unset — cannot clone}"
  log "cloning $REPO_URL ($BRANCH) into $JAE_HOME"
  git clone --branch "$BRANCH" "$REPO_URL" "$JAE_HOME"
fi

# --- uv --------------------------------------------------------------------------------------
if ! command -v uv &>/dev/null; then
  log "installing uv"
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
fi

# --- Node 24 (+ pnpm via corepack, pinned by client/package.json's packageManager field) ---
if ! command -v node &>/dev/null || [[ "$(node -v)" != v24.* ]]; then
  log "installing Node 24"
  curl -fsSL https://deb.nodesource.com/setup_24.x | bash -
  apt-get install -y nodejs
fi
corepack enable

# --- Caddy -----------------------------------------------------------------------------------
if ! command -v caddy &>/dev/null; then
  log "installing Caddy"
  apt-get install -y debian-keyring debian-archive-keyring apt-transport-https
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    | tee /etc/apt/sources.list.d/caddy-stable.list
  apt-get update
  apt-get install -y caddy
fi

# --- AWS CLI v2 (fetch-secrets.sh needs it; Ubuntu 24.04 ARM -> aarch64 build) --------------
if ! command -v aws &>/dev/null; then
  log "installing AWS CLI v2"
  tmp=$(mktemp -d)
  curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-aarch64.zip" -o "$tmp/awscliv2.zip"
  unzip -q "$tmp/awscliv2.zip" -d "$tmp"
  "$tmp/aws/install"
  rm -rf "$tmp"
fi

chown -R "$JAE_USER:$JAE_USER" "$JAE_HOME"

# --- secrets -> /etc/jae/jae.env ------------------------------------------------------------
"$JAE_HOME/deploy/fetch-secrets.sh" "${JAE_DOMAIN:?JAE_DOMAIN must be set in the environment}"

# --- app deps + frontend build, as the jae user --------------------------------------------
cd "$JAE_HOME"
sudo -u "$JAE_USER" -H uv sync
sudo -u "$JAE_USER" -H bash -c 'cd client && pnpm install --frozen-lockfile'
sudo -u "$JAE_USER" -H make build

# --- schema: create every table on the (empty) prod DB --------------------------------------
sudo -u "$JAE_USER" -H bash -c 'set -a; source /etc/jae/jae.env; set +a; make db-upgrade'

# --- a narrow passwordless-sudo rule so deploy.sh (run as jae) can restart the app units ----
cat > /etc/sudoers.d/jae-deploy <<EOF
$JAE_USER ALL=(root) NOPASSWD: /usr/bin/systemctl restart jae-web, /usr/bin/systemctl restart jae-scheduler
EOF
chmod 0440 /etc/sudoers.d/jae-deploy
visudo -cf /etc/sudoers.d/jae-deploy

# --- systemd units + Caddyfile --------------------------------------------------------------
install -m 0644 "$JAE_HOME/deploy/jae-web.service" /etc/systemd/system/jae-web.service
install -m 0644 "$JAE_HOME/deploy/jae-scheduler.service" /etc/systemd/system/jae-scheduler.service

install -d /etc/caddy
install -m 0644 "$JAE_HOME/deploy/Caddyfile" /etc/caddy/Caddyfile

# Caddy's stock unit doesn't load /etc/jae/jae.env; this override adds it so {$JAE_DOMAIN}
# resolves. systemd (root) reads the EnvironmentFile before dropping to the caddy user, so the
# 600/jae:jae permissions on the file don't block it.
install -d /etc/systemd/system/caddy.service.d
cat > /etc/systemd/system/caddy.service.d/override.conf <<'EOF'
[Service]
EnvironmentFile=/etc/jae/jae.env
EOF

systemctl daemon-reload
# `enable --now` starts a stopped unit but will NOT restart one already running (e.g. caddy,
# which the apt package auto-starts on install) — so a re-run wouldn't pick up a new Caddyfile
# or the jae.env override that supplies {$JAE_DOMAIN}, leaving caddy on HTTP-only/no-TLS.
# Enable for boot, then restart all three unconditionally so they run the current code + env.
systemctl enable jae-web jae-scheduler caddy
systemctl restart jae-web jae-scheduler caddy

log "bootstrap complete"
