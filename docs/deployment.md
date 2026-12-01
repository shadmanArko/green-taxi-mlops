# Deployment (home lab)

Everything runs on one Linux server (`homelab`, amd64) reachable over Tailscale. Architecture and measurements: [ADR-0010](adr/0010-home-lab-scale-to-zero-deployment.md).

```text
visitor ──https──> Tailscale Funnel :10000 ──> 127.0.0.1:8095  Caddy + Sablier  ──(wakes)──> web (nginx) ──> api
                                                always on (~80 MB)                   stopped when idle for 15 min
```

## Release flow

1. Merge a PR to `main`. **CI** lints, type-checks, tests, retrains from scratch (MLflow tracked), gates the model against the previous commit,
   builds the images, smoke-tests them together and scans them.
2. **CD** publishes `ghcr.io/<owner>/green-taxi-{api,web,monitor,gateway}:<commit-sha>` (SBOM + signed provenance).
3. On the server (one command, safe to repeat; rollback = previous SHA):

   ```bash
   cd /srv/apps/green-taxi && git pull --ff-only
   IMAGE_TAG=<commit-sha> infra/server/deploy.sh
   ```

   It pulls the images, starts the stack once, sends a real prediction through the public path, then stops it and starts the gateway.

## One-time server setup

```bash
git clone https://github.com/<owner>/<repo>.git /srv/apps/green-taxi
mkdir -p /srv/data/green-taxi/data                 # request log + drift output (deploy.sh fixes ownership)
# Public link (needs the operator's OK and sudo: it exposes the site to the internet):
sudo tailscale funnel --bg --https=10000 http://127.0.0.1:8095
# Scheduled drift job and weekly image clean-up (user units, no root needed):
mkdir -p ~/.config/systemd/user && cp /srv/apps/green-taxi/infra/server/systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now green-taxi-drift.timer green-taxi-image-prune.timer
sudo loginctl enable-linger "$USER"                # keep user timers running when logged out
```

The packages must be public (or the server logged in to GHCR): GitHub -> Packages -> each `green-taxi-*` package -> Package settings.

## Operations

| Task | Command |
|---|---|
| Is it asleep? | `docker ps --filter name=green-taxi` (only the three `green-taxi-gateway-*` containers when idle) |
| Wake it by hand | `curl -s http://127.0.0.1:8095/api/ready` |
| Sleep it now | `docker compose -f infra/server/compose.yaml stop` |
| Run drift now | `infra/server/run-drift.sh` |
| Stay awake longer | `SABLIER_SESSION_DURATION=1h docker compose -f infra/gateway/compose.yaml up -d` |
| Take the link down | `sudo tailscale funnel --https=10000 off` |
| Roll back | `IMAGE_TAG=<previous sha> infra/server/deploy.sh` |

## Container rules

Pinned base images (tag + digest); ports on `127.0.0.1` only; non-root, `cap_drop: ALL`, `no-new-privileges`, read-only root filesystem with a small `tmpfs`;
CPU/memory/PID limits; log rotation; own compose projects and networks; the Docker socket is reachable only through a proxy that allows list/inspect/start/stop.
