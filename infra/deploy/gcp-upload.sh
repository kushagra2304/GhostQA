#!/usr/bin/env bash
# Copy the last commit of this repository to the server's /opt/GhostQA (keeps the server's .env).
#   infra/deploy/gcp-upload.sh                       # just copy
#   RESTART=1 infra/deploy/gcp-upload.sh             # copy, rebuild and restart (an update)
set -euo pipefail
ZONE=${ZONE:-us-central1-a}
NAME=${NAME:-ghostqa}
cd "$(git rev-parse --show-toplevel)"
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: do not rewrite the server-side /tmp paths
archive=.ghostqa-upload.tar.gz  # relative, so gcloud finds it on Windows too
trap 'rm -f "$archive"' EXIT
git archive --format=tar.gz -o "$archive" HEAD
gcloud compute scp "$archive" "$NAME":/tmp/ghostqa.tar.gz --zone="$ZONE"
cmd="sudo mkdir -p /opt/GhostQA && sudo chown -R \$(id -u) /opt/GhostQA && tar -xzf /tmp/ghostqa.tar.gz -C /opt/GhostQA && rm /tmp/ghostqa.tar.gz"
if [ "${RESTART:-0}" = 1 ]; then
  cmd="$cmd && cd /opt/GhostQA/infra/deploy && sudo docker compose -f docker-compose.prod.yml up -d --build"
fi
gcloud compute ssh "$NAME" --zone="$ZONE" --command="$cmd"
echo "Uploaded $(git rev-parse --short HEAD) to $NAME."
