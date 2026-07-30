"""Gunicorn config for jae-web.service — binds the loopback socket Caddy reverse-proxies to.
ENABLE_SCHEDULER is set by the systemd unit's Environment=, not here."""

bind = "127.0.0.1:8000"
worker_class = "gthread"
workers = 3
threads = 2
timeout = 30
graceful_timeout = 30
keepalive = 5
accesslog = "-"
errorlog = "-"
