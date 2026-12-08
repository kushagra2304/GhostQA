#!/usr/bin/env bash
# Create the GhostQA server on Google Cloud (run on your own machine, from the repository, with gcloud signed in).
#   PROJECT=my-gcp-project DASHBOARD_URL=https://ghostqa.vercel.app infra/deploy/gcp-create-vm.sh
# e2-medium (2 vCPU, 4 GB) runs the API, 2 browser workers, Postgres, Redis and storage;
# about $25/month in us-central1 (less with a committed-use discount or the free trial credit).
# The code is copied from this machine (the last commit, via git archive), so the repository
# can stay private and the server needs no GitHub access. Uncommitted files and .env are not sent.
set -euo pipefail
: "${PROJECT:?set PROJECT to your Google Cloud project id}"
: "${DASHBOARD_URL:?set DASHBOARD_URL to the Vercel address of the dashboard}"
ZONE=${ZONE:-us-central1-a}
NAME=${NAME:-ghostqa}

gcloud config set project "$PROJECT"
gcloud services enable compute.googleapis.com
gcloud compute firewall-rules describe ghostqa-web >/dev/null 2>&1 ||
  gcloud compute firewall-rules create ghostqa-web --allow=tcp:80,tcp:443 --target-tags=ghostqa
gcloud compute instances describe "$NAME" --zone="$ZONE" >/dev/null 2>&1 ||
  gcloud compute instances create "$NAME" \
    --zone="$ZONE" --machine-type=e2-medium \
    --image-family=debian-12 --image-project=debian-cloud --boot-disk-size=30GB \
    --tags=ghostqa

echo "Waiting for SSH..."
for _ in $(seq 1 30); do
  gcloud compute ssh "$NAME" --zone="$ZONE" --command=true >/dev/null 2>&1 && break
  sleep 10
done

"$(dirname "$0")/gcp-upload.sh"
gcloud compute ssh "$NAME" --zone="$ZONE" --command="cd /opt/GhostQA/infra/deploy && DASHBOARD_URL='$DASHBOARD_URL' ./setup.sh"

ip=$(gcloud compute instances describe "$NAME" --zone="$ZONE" --format='get(networkInterfaces[0].accessConfigs[0].natIP)')
echo "API: https://${ip//./-}.sslip.io   (the certificate can take a minute)"
echo "On Vercel: NEXT_PUBLIC_API_URL=https://${ip//./-}.sslip.io"
