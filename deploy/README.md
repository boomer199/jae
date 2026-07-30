# JAE deploy runbook (single EC2 box)

End-to-end steps to stand up JAE on AWS from a clean `infra/` apply through the one-time
SQLite→Postgres data migration and verification. See `docs/superpowers/specs/2026-07-25-aws-deploy-design.md`
for the design and `docs/superpowers/plans/2026-07-30-aws-deploy.md` (Task 4/5) for how these
pieces were built.

## Conventions this runbook assumes

- Repo on the box: `/opt/jae`. Runtime user: `jae`. Secrets file: `/etc/jae/jae.env` (mode 600,
  owned by `jae:jae`), loaded by `jae-web.service`, `jae-scheduler.service`, and Caddy.
- SSM SecureString params: `/jae/ENCRYPTION_KEY`, `/jae/JWT_SECRET`, `/jae/SECRET_KEY`,
  `/jae/DATABASE_URL`. (`/jae/JWT_SECRET` maps to the app's `JWT_SECRET_KEY` env var —
  `fetch-secrets.sh` handles that rename.)
- No SSH port open — access is via SSM Session Manager.

## 1. Provision the infra

    cd infra
    terraform init
    terraform apply

This stands up EC2 (Ubuntu 24.04 ARM, `t4g.small`) + EIP + RDS Postgres + security groups + the
IAM instance role + the four SSM SecureString params (the three app secrets start as
Terraform-generated **placeholders** — real values come from step 3) + (optionally) a Route 53
A record. `user_data` clones the repo to `/opt/jae` and runs `deploy/bootstrap.sh`, which
installs everything, fetches secrets (the placeholders, for now), builds the app, runs
`flask db upgrade` against the real RDS instance, and starts `jae-web` / `jae-scheduler` / `caddy`.

Note the outputs: the instance id, the Elastic IP, the RDS endpoint, and the SSM connect command.

## 2. Connect to the box

    aws ssm start-session --target <instance-id>

(No SSH key, no open port 22 — IAM/SSM handles auth.)

## 3. Generate the real app secrets and push them to SSM

Placeholders were fine to get the box booted; now replace them with real values. Run these
**locally** (they need your AWS credentials, not the box's):

    ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
    JWT_SECRET=$(openssl rand -hex 32)
    SECRET_KEY=$(openssl rand -hex 32)

    aws ssm put-parameter --name /jae/ENCRYPTION_KEY --type SecureString --overwrite --value "$ENCRYPTION_KEY"
    aws ssm put-parameter --name /jae/JWT_SECRET     --type SecureString --overwrite --value "$JWT_SECRET"
    aws ssm put-parameter --name /jae/SECRET_KEY     --type SecureString --overwrite --value "$SECRET_KEY"

(`/jae/DATABASE_URL` is already correct — Terraform composed it from the real RDS endpoint and
a generated password. No need to touch it.)

**Save `$ENCRYPTION_KEY` somewhere safe** — it's the prod key everything gets re-encrypted under
in step 6, and losing it after data is migrated means losing access to the three encrypted
secrets (Anthropic key, IMAP password, Slack webhook).

## 4. Re-fetch secrets on the box and restart

Back in the SSM session from step 2:

    sudo /opt/jae/deploy/fetch-secrets.sh "$JAE_DOMAIN"   # or whatever domain you used
    sudo systemctl restart jae-web jae-scheduler

(`flask db upgrade` already ran during bootstrap — schema changes aren't affected by rotating
these three secrets, so it doesn't need to run again here.)

## 5. Upload the dev SQLite DB

No SSH port is open, so `scp` needs to tunnel through SSM. Add to `~/.ssh/config` locally:

    Host jae-box
      HostName <instance-id>
      User ubuntu
      ProxyCommand sh -c "aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters 'portNumber=%p'"

Then, from the repo root on your laptop:

    scp instance/jae.sqlite3 jae-box:/tmp/jae.sqlite3

## 6. Run the data migration

Back in the SSM session (step 2), as the `jae` user, with the prod env loaded:

    sudo -u jae bash -c '
      set -a; source /etc/jae/jae.env; set +a
      cd /opt/jae
      uv run flask --app jae:create_app migrate-sqlite /tmp/jae.sqlite3 \
        --source-encryption-key xwk9Zwt7cFssfUUOTOYrgbhDzDQfTPQFOOmwgagluiA=
    '

`xwk9Zwt7cFssfUUOTOYrgbhDzDQfTPQFOOmwgagluiA=` is the dev-only `ENCRYPTION_KEY` default baked
into `config.py` (`_DEV_ONLY_ENCRYPTION_KEY`) — the key your local `instance/jae.sqlite3` data
is actually encrypted under, unless you overrode `ENCRYPTION_KEY` locally. This copies every
table (FK order, batched, primary keys preserved), re-encrypts the three Fernet secret columns
from that dev key to the box's real `ENCRYPTION_KEY` (from step 3), and resets every Postgres
sequence past `max(id)`. It's one-shot — rerunning against a non-empty DB needs `--force` and
isn't the intended path. Clean up the upload afterwards: `rm /tmp/jae.sqlite3`.

## 7. Verify

    curl https://<domain>/api/health
    # -> {"version": "...", "db_ok": true, "migration_head": "<a real revision id>"}

    sudo systemctl status jae-scheduler     # active, exactly one instance
    sudo systemctl status jae-web           # active
    sudo systemctl status caddy             # active

    # Only the scheduler should ever tick — confirm the web workers never do:
    sudo journalctl -u jae-scheduler --since "-10min" | grep email_poll_tick   # present
    sudo journalctl -u jae-web       --since "-10min" | grep email_poll_tick  # nothing

Then open `https://<domain>` in a browser and log in with your migrated account — favorites,
watch rules, applications, tags, and settings should all be there.

Reboot check (optional but recommended once): `sudo reboot`, wait, reconnect via SSM, confirm
all three `systemctl status` calls above are active again with no manual intervention.

## Ongoing deploys

    sudo -u jae /opt/jae/deploy/deploy.sh

Pulls `main`, `uv sync`s, `pnpm install`s, runs `flask db upgrade`, rebuilds the SPA
(`make codegen && ng build`), and restarts `jae-web` + `jae-scheduler`. Caddy isn't restarted —
only needed if `deploy/Caddyfile` itself changed (`sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
&& sudo systemctl reload caddy`).

## Rotating a secret later

    aws ssm put-parameter --name /jae/<NAME> --type SecureString --overwrite --value "<new value>"
    # on the box:
    sudo /opt/jae/deploy/fetch-secrets.sh "$JAE_DOMAIN"
    sudo systemctl restart jae-web jae-scheduler
