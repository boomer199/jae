#!/usr/bin/env bash
# Reads the 4 SSM SecureString app secrets (+ the domain) and writes /etc/jae/jae.env, the
# EnvironmentFile jae-web, jae-scheduler, and Caddy all load. Run as root (bootstrap.sh does,
# or re-run by hand after rotating a secret): `fetch-secrets.sh <domain>`.
set -euo pipefail

ENV_FILE=/etc/jae/jae.env
JAE_DOMAIN="${1:-${JAE_DOMAIN:-}}"

if [[ -z "$JAE_DOMAIN" ]]; then
  echo "usage: fetch-secrets.sh <domain>   (or export JAE_DOMAIN first)" >&2
  exit 1
fi

# Region: explicit override, else ask IMDSv2 — works unattended on the box, no aws config
# needed (the instance role supplies credentials automatically).
if [[ -z "${AWS_DEFAULT_REGION:-}" ]]; then
  token=$(curl -sS -X PUT "http://169.254.169.254/latest/api/token" \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
  AWS_DEFAULT_REGION=$(curl -sS -H "X-aws-ec2-metadata-token: $token" \
    "http://169.254.169.254/latest/meta-data/placement/region")
  export AWS_DEFAULT_REGION
fi

get_param() {
  aws ssm get-parameter --name "$1" --with-decryption --query "Parameter.Value" --output text
}

encryption_key=$(get_param /jae/ENCRYPTION_KEY)
# NOTE: config.py reads the env var JWT_SECRET_KEY (not JWT_SECRET) — the SSM param keeps the
# shorter /jae/JWT_SECRET name by convention, so map it to the app's real env var name here.
jwt_secret=$(get_param /jae/JWT_SECRET)
secret_key=$(get_param /jae/SECRET_KEY)
database_url=$(get_param /jae/DATABASE_URL)

install -d -m 0750 -o jae -g jae "$(dirname "$ENV_FILE")"

umask 077
cat > "$ENV_FILE" <<EOF
ENCRYPTION_KEY=$encryption_key
JWT_SECRET_KEY=$jwt_secret
SECRET_KEY=$secret_key
DATABASE_URL=$database_url
JAE_DOMAIN=$JAE_DOMAIN
EOF

chown jae:jae "$ENV_FILE"
chmod 600 "$ENV_FILE"

echo "Wrote $ENV_FILE"
