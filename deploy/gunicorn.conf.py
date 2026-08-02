"""Gunicorn config for jae-web.service — binds the loopback socket Caddy reverse-proxies to.
ENABLE_SCHEDULER is set by the systemd unit's Environment=, not here."""

bind = "127.0.0.1:8000"
worker_class = "gthread"
# 2 workers (not 3) on the 2GB box — each holds a full app copy (no preload). With gthread's
# 2 threads that's still 4 concurrent requests, plenty for this workload.
workers = 2
threads = 2
# 60s (not 30s) so a heavy read-only aggregate (e.g. the insights dashboard over a large job
# corpus) has headroom on this slow box + RDS round-trips before the worker is killed.
timeout = 60
graceful_timeout = 30
keepalive = 5
# Recycle each worker after ~800 requests (+jitter) so gradual memory growth can't accumulate
# into an OOM that takes down the box (and the SSM agent) — which is what happened once.
max_requests = 800
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
