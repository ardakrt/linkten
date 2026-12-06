# Production Deployment Configs

This directory contains the Nginx, systemd, and logrotate templates used to run Linkten in production behind Cloudflare TLS.

| File | Purpose |
| --- | --- |
| `00-linkten-limits.conf` | Cloudflare `real_ip` trust list & Nginx rate/connection limit zones |
| `linkten-api-locations.conf` | Shared API, SSE, auth, and heavy-endpoint proxy rules |
| `video-domain.conf` | Primary HTTPS vhost (`linkten.app`), origin-lock (`444`), share rate limiting |
| `video-downloader.conf` | Default catch-all IP drop (`444`) |
| `video-downloader.service` | Hardened systemd unit for the Flask + Waitress web app |
| `akis-oci-downloads.service` | Optional OCI Object Storage direct-download helper service |
| `akis-traffic.service` / `.timer` | Periodic Nginx traffic meter aggregation |
| `akis-logrotate` | Daily log rotation policy |
| `install.sh` | Idempotent Nginx + service installer with `nginx -t` validation |

See [docs/SETUP.md](../docs/SETUP.md) for full self-hosting instructions.
