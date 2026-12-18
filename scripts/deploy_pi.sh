#!/usr/bin/env bash
#
# Deploy flathunt (Dagster only) to the Raspberry Pi, fully containerised.
#
# The Pi builds the image natively on its own four ARM cores; nothing is
# cross-built. Playwright's chromium-headless-shell ships a linux-arm64 build,
# so the image needs no ARM-specific changes.
#
# Runtime state lives in Docker-managed named volumes (flathunt_cache,
# flathunt_dagster_home), not host directories. The container runs the code
# baked into the image -- there is no ./src or ./scripts bind mount. See
# docker-compose.pi.yml.
#
# Two modes:
#
#   deploy_pi.sh              Ship code, rebuild, restart Dagster. Ordinary
#                             redeploy. Refuses if the Pi has no state volume
#                             yet (that is what --cutover is for).
#
#   deploy_pi.sh --cutover    Initial migration. Stops the local stack, loads
#                             the local cache/ into the flathunt_cache volume,
#                             and makes the Pi the only host. Run once.
#
# Why --cutover stops the local stack first: cache/ holds live SQLite files.
# Copying them while Dagster is mid-write yields a torn database, and one of
# them -- notified_properties.db -- is what stops the pipeline emailing you
# about a property twice. Lose it and the first run on the Pi re-notifies every
# property it has ever matched.
#
set -euo pipefail

PI_HOST="${PI_HOST:-cemlyn@raspberrypi.local}"
PI_DIR="${PI_DIR:-/home/cemlyn/flathunt}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_DIR="greater-london-251126-free"
COMPOSE="docker-compose.pi.yml"
CACHE_VOL="flathunt_cache"
# Small, reliable image for one-shot volume operations (guard check + cache
# load). It is the build base, so it is present after any build and cheap to
# pull otherwise.
VOL_IMAGE="python:3.12-slim"

CUTOVER=0
[[ "${1:-}" == "--cutover" ]] && CUTOVER=1

log() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
pi()  { ssh -o BatchMode=yes "$PI_HOST" "$@"; }
refuse() {
    echo
    echo "REFUSING TO DEPLOY: $1."
    echo "Starting Dagster now would re-notify every property already matched."
    echo "Run the initial migration instead:  task deploy-pi -- --cutover"
    exit 1
}
ensure_vol_image() {
    pi "docker image inspect $VOL_IMAGE >/dev/null 2>&1 || docker pull $VOL_IMAGE"
}

cd "$REPO_ROOT"

log "Preflight"
pi 'command -v docker >/dev/null' || { echo "docker missing on $PI_HOST"; exit 1; }
for f in .env resources.yaml; do
    [[ -f "$f" ]] || { echo "missing $f -- it is gitignored, so it must exist locally"; exit 1; }
done
[[ -d "$DATA_DIR" ]] || { echo "missing $DATA_DIR"; exit 1; }

if (( ! CUTOVER )); then
    # Checked before anything is shipped. A redeploy is only safe once the Pi
    # already holds pipeline state, i.e. the flathunt_cache volume exists and
    # carries the de-dupe ledger.
    pi "docker volume inspect $CACHE_VOL >/dev/null 2>&1" \
        || refuse "the Pi has no $CACHE_VOL volume"
    ensure_vol_image
    pi "docker run --rm -v $CACHE_VOL:/c $VOL_IMAGE sh -c 'test -s /c/notified_properties.db'" \
        || refuse "$CACHE_VOL has no notified_properties.db"
fi

echo "ok: $PI_HOST reachable, local secrets and road data present"

if (( CUTOVER )); then
    # Quiesce the writers before copying their databases.
    log "Cutover: stopping the local stack so cache/ can be copied consistently"
    docker compose down
else
    if docker compose ps --status running --quiet 2>/dev/null | grep -q .; then
        echo "note: local stack still running. Code will deploy, but the Pi keeps"
        echo "      the state already in its volumes -- cache/ is not re-copied."
    fi
fi

log "Shipping build context"
# Only what the image build needs. src, scripts, crates and deploy are the build context
# (the Dockerfile COPYs them into the image); they are not runtime-mounted. .dockerignore
# must ride along or the Pi build would ship the 674MB road dir to the daemon.
# README.md is not documentation here -- the Dockerfile COPYs it and the build
# fails without it. Only the Pi compose file is shipped, so a bare `docker
# compose` on the Pi fails rather than falling back to the dev config.
rsync -az --info=stats1 \
    Dockerfile .dockerignore "$COMPOSE" pyproject.toml uv.lock README.md \
    Cargo.toml Cargo.lock \
    "$PI_HOST:$PI_DIR/"
# --delete prunes code deleted since the last deploy. It is scoped to the
# directories named here (src, scripts, crates, deploy); the named volumes are not on
# the host filesystem at all, so nothing of value is in reach of it.
# *.so is excluded because src/flathunt/ holds the locally built Rust extension,
# compiled for this machine's architecture; the Pi builds its own in the image.
rsync -az --delete --info=stats1 \
    --exclude='__pycache__' --exclude='*.egg-info' --exclude='*.so' \
    src scripts crates deploy "$PI_HOST:$PI_DIR/"

log "Shipping secrets and config (0600)"
# Never committed; they only exist on a developer machine.
rsync -a --chmod=F600 .env resources.yaml "$PI_HOST:$PI_DIR/"

log "Shipping road data (~674MB, incremental)"
rsync -az --info=progress2 "$DATA_DIR" "$PI_HOST:$PI_DIR/"

log "Preparing the Pi"
# Containers are restart:unless-stopped, but that is worthless if the daemon
# itself never starts. It ships disabled on this Pi.
pi 'sudo systemctl enable --now docker >/dev/null 2>&1 || true'
pi 'systemctl is-enabled docker' | sed 's/^/docker at boot: /'

log "Building image on the Pi (native arm64 -- slow first time)"
pi "cd '$PI_DIR' && docker compose -f '$COMPOSE' build code"

if (( CUTOVER )); then
    log "Loading pipeline state into the $CACHE_VOL volume"
    # Stage on the host, then copy into the volume from a throwaway container --
    # a named volume is not a host path, so it cannot be rsynced into directly.
    rsync -az --info=stats1 cache/ "$PI_HOST:$PI_DIR/cache-incoming/"
    ensure_vol_image
    pi "docker run --rm -v $CACHE_VOL:/dest -v '$PI_DIR/cache-incoming':/src:ro \
        $VOL_IMAGE sh -c 'cp -a /src/. /dest/'"
    pi "rm -rf '$PI_DIR/cache-incoming'"
    pi "docker run --rm -v $CACHE_VOL:/c $VOL_IMAGE \
        sh -c 'ls -1 /c | sed \"s/^/  loaded: /\"'"
fi

log "Starting Dagster"
# A fresh flathunt_dagster_home volume is fine: every sensor is
# default_status=RUNNING, so they self-start. Only cache/ carries real state.
# --remove-orphans clears containers of services this file no longer defines,
# which would otherwise keep running and hold port 3000.
pi "cd '$PI_DIR' && docker compose -f '$COMPOSE' up -d --remove-orphans"
pi "cd '$PI_DIR' && docker compose -f '$COMPOSE' ps --format '  {{.Name}}  {{.Status}}'"

log "Deployed"
echo "  Dagster UI: http://$(pi hostname -I | awk '{print $1}'):3000"
echo "  Manage on the Pi with:  docker compose -f $COMPOSE <cmd>"
echo "  Clear the Zoopla cache after a parser fix:"
echo "    docker run --rm -v $CACHE_VOL:/c $VOL_IMAGE rm -f /c/zoopla_detail_cache.db"
if (( CUTOVER )); then
    echo "  The local stack is stopped. The Pi is now the only host."
    echo "  Do NOT 'task docker-up' here again, or both hosts will email you"
    echo "  and both will hit Zoopla from the same IP."
fi
