#!/usr/bin/env bash
# Create the GhostQA server on Google Cloud (run on your own machine, with gcloud signed in).
#   PROJECT=my-gcp-project DASHBOARD_URL=https://ghostqa.vercel.app ./gcp-create-vm.sh
# e2-medium (2 vCPU, 4 GB) runs the API, 2 browser workers, Postgres, Redis and storage;
# about $25/month in us-central1 (less with a committed-use discount or the free trial credit).
set -euo pipefail
: "${PROJECT:?set PROJECT to your Google Cloud project id}"
: "${DASHBOARD_URL:?set DASHBOARD_URL to the Vercel address of the dashboard}"
ZONE=${ZONE:-us-central1-a}
NAME=${NAME:-ghostqa}

gcloud config set project "$PROJECT"
gcloud services enable compute.googleapis.com
gcloud compute firewall-rules describe ghostqa-web >/dev/null 2>&1 ||
  gcloud compute firewall-rules create ghostqa-web --allow=tcp:80,tcp:443 --target-tags=ghostqa
gcloud compute instances create "$NAME" \
  --zone="$ZONE" --machine-type=e2-medium \
  --image-family=debian-12 --image-project=debian-cloud --boot-disk-size=30GB \
  --tags=ghostqa \
  --metadata=startup-script="#!/bin/bash
if [ ! -d /opt/GhostQA ]; then
  apt-get update && apt-get install -y git curl
  git clone https://github.com/kushagra2304/GhostQA.git /opt/GhostQA
  cd /opt/GhostQA/infra/deploy && DASHBOARD_URL='$DASHBOARD_URL' ./setup.sh > /var/log/ghostqa-setup.log 2>&1
fi"
ip=$(gcloud compute instances describe "$NAME" --zone="$ZONE" --format='get(networkInterfaces[0].accessConfigs[0].natIP)')
echo "Server IP: $ip. Setup takes ~10 minutes (it builds the images)."
echo "API will be at https://${ip//./-}.sslip.io  (follow: gcloud compute ssh $NAME --zone $ZONE -- tail -f /var/log/ghostqa-setup.log)"
echo "Then on Vercel: NEXT_PUBLIC_API_URL=https://${ip//./-}.sslip.io"
