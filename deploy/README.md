# JAE deploy runbook (single EC2 box)

End-to-end steps to stand up JAE on AWS from a clean `infra/` apply through the one-time
SQLite→Postgres data migration and verification. See `docs/superpowers/specs/2026-07-25-aws-deploy-design.md`
for the design and `docs/superpowers/plans/2026-07-30-aws-deploy.md` (Task 4/5) for how these
pieces were built.

## Conventions this runbook assumes

- Repo on the box: `/opt/jae`. Runtime user: `jae`. Secrets file: `/etc/jae/jae.env` (mode 600,
  owned by `jae:jae`), loaded by `jae-web.service`, `jae-scheduler.service`, and Caddy.
- SSM params `fetch-secrets.sh` reads: SecureStrings `/jae/ENCRYPTION_KEY`, `/jae/JWT_SECRET`,
  `/jae/SECRET_KEY`, `/jae/DATABASE_URL`. (`/jae/JWT_SECRET` maps to the app's `JWT_SECRET_KEY`
  env var — `fetch-secrets.sh` handles that rename.) The **domain** is not read from SSM —
  `fetch-secrets.sh` takes it as a CLI arg / the `JAE_DOMAIN` env var, which `bootstrap.sh` and
  Terraform's `user_data` pass through directly.
- **Terraform (`infra/`) only manages `/jae/DATABASE_URL`** (composed from the real RDS endpoint
  + a generated password) **and `/jae/DOMAIN`** (informational only — not read by any script).
  It does **not** create `/jae/ENCRYPTION_KEY`, `/jae/JWT_SECRET`, or `/jae/SECRET_KEY` — no
  placeholders, nothing. Those three must exist in SSM **before bootstrap.sh runs**, because
  bootstrap.sh calls `fetch-secrets.sh`, which fails on a missing parameter. So step 2 below
  (creating them) comes **before** step 3 (running bootstrap), not after.
- By default (`github_token` unset in `infra/terraform.tfvars`), `user_data` stops after
  installing base packages — it does **not** auto-clone or auto-bootstrap. You do that by hand
  in step 3. If `terraform.tfvars` sets `github_token`, `user_data` clones the repo and runs
  `bootstrap.sh` automatically on first boot instead — make sure the three secrets (step 2) exist
  in SSM *before* `terraform apply` in that case, or the automatic bootstrap will fail the same
  way.
- No SSH port open — access is via SSM Session Manager.

## 1. Provision the infra

    cd infra
    terraform init
    terraform apply

This stands up EC2 (Ubuntu 24.04 ARM, `t4g.small`) + EIP + RDS Postgres + security groups + the
IAM instance role + the `/jae/DATABASE_URL` and `/jae/DOMAIN` SSM params + (optionally) a
Route 53 A record. `user_data` installs base packages (git, uv, Node 24, Caddy, the AWS CLI),
creates the `jae` user and `/opt/jae`, and then — with the default `github_token = ""` — stops.
The box is up but not yet running JAE.

Note the outputs: the instance id, the Elastic IP, the RDS endpoint, and the SSM connect command.

## 2. Generate the real app secrets and push them to SSM

Do this **before** bootstrapping the box, since `bootstrap.sh` needs all four SSM params to
exist. Run these **locally** (they need your AWS credentials, not the box's):

    ENCRYPTION_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
    JWT_SECRET=$(openssl rand -hex 32)
    SECRET_KEY=$(openssl rand -hex 32)

    aws ssm put-parameter --name /jae/ENCRYPTION_KEY --type SecureString --overwrite --value "$ENCRYPTION_KEY"
    aws ssm put-parameter --name /jae/JWT_SECRET     --type SecureString --overwrite --value "$JWT_SECRET"
    aws ssm put-parameter --name /jae/SECRET_KEY     --type SecureString --overwrite --value "$SECRET_KEY"

(`/jae/DATABASE_URL` is already correct — Terraform composed it from the real RDS endpoint and
a generated password. No need to touch it.)

**Save `$ENCRYPTION_KEY` somewhere safe** — it's the prod key everything gets re-encrypted under
in step 5, and losing it after data is migrated means losing access to the three encrypted
secrets (Anthropic key, IMAP password, Slack webhook).

## 3. Connect to the box, clone the repo, and bootstrap

    aws ssm start-session --target <instance-id>

(No SSH key, no open port 22 — IAM/SSM handles auth.) Then, in the SSM session, as root:

    git clone --branch main https://github.com/boomer199/jae.git /opt/jae
    chown -R jae:jae /opt/jae
    JAE_DOMAIN=<your-domain> /opt/jae/deploy/bootstrap.sh

(Private repo: use an authenticated URL, e.g. `https://x-access-token:<token>@github.com/...`.)
`bootstrap.sh` fetches the four secrets into `/etc/jae/jae.env`, runs `uv sync` + `pnpm install`
+ `make build`, runs `flask db upgrade` against the real RDS instance, and installs + starts
`jae-web` / `jae-scheduler` / `caddy`.

If `infra/terraform.tfvars` set `github_token`, `user_data` already did this automatically during
`terraform apply` (step 1) — skip straight to step 4.

## 4. Upload the dev SQLite DB

No SSH port is open, so `scp` needs to tunnel through SSM. Add to `~/.ssh/config` locally:

    Host jae-box
      HostName <instance-id>
      User ubuntu
      ProxyCommand sh -c "aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters 'portNumber=%p'"

Then, from the repo root on your laptop:

    scp instance/jae.sqlite3 jae-box:/tmp/jae.sqlite3

## 5. Run the data migration

Back in the SSM session (step 3), as the `jae` user, with the prod env loaded:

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
from that dev key to the box's real `ENCRYPTION_KEY` (from step 2), and resets every Postgres
sequence past `max(id)`. It's one-shot — rerunning against a non-empty DB needs `--force` and
isn't the intended path. Clean up the upload afterwards: `rm /tmp/jae.sqlite3`.

## 6. Verify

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
