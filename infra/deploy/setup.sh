#!/usr/bin/env bash
# First-time setup on a fresh Debian/Ubuntu server, x86 or ARM (Oracle Cloud Always Free, Google Compute Engine, ...).
# Safe to run again: it keeps the existing .env.
#   (code copied by gcp-create-vm.sh, or: git clone <repo> && cd GhostQA/infra/deploy)
#   DASHBOARD_URL=https://ghostqa.vercel.app bash setup.sh
# API_DOMAIN defaults to <server-ip>.sslip.io, a free hostname that points at this server,
# so HTTPS works without buying a domain.
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v docker >/dev/null; then
  # Oracle's Ubuntu images come with a firewall that rejects everything except SSH. Open the web ports.
  # This runs before Docker is installed, so Docker's own rules are not saved along with these.
  if sudo iptables -S INPUT 2>/dev/null | grep -q -- '-j REJECT'; then
    sudo iptables -I INPUT 1 -p tcp -m multiport --dports 80,443 -j ACCEPT
    if command -v netfilter-persistent >/dev/null; then sudo netfilter-persistent save; fi
  fi
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi

if [ ! -f .env ]; then
  ip=$(curl -fsS https://api.ipify.org)
  rand() { head -c 32 /dev/urandom | base64 | tr -d '/+=' | head -c 40; }
  fernet=$(head -c 32 /dev/urandom | base64 | tr '/+' '_-')
  cat > .env <<ENV
API_DOMAIN=${API_DOMAIN:-${ip//./-}.sslip.io}
DASHBOARD_URL=${DASHBOARD_URL:?set DASHBOARD_URL, e.g. https://ghostqa.vercel.app}
POSTGRES_PASSWORD=$(rand)
S3_SECRET_KEY=$(rand)
GHOSTQA_SECRET=$(rand)
GHOSTQA_CREDENTIALS_KEY=$fernet
OPENROUTER_API_KEY=${OPENROUTER_API_KEY:-}
WORKERS=2
ENV
  chmod 600 .env
  echo "Wrote infra/deploy/.env (keep it secret; back it up: losing GHOSTQA_CREDENTIALS_KEY loses stored test-account passwords, GitHub tokens and users' OpenRouter keys)."
fi

sudo docker compose -f docker-compose.prod.yml up -d --build
. ./.env

# Ask Caddy on this machine, but check the certificate: it only gets one if the internet can reach the server.
echo "Waiting for https://$API_DOMAIN (up to 3 minutes)..."
for _ in $(seq 1 36); do
  if curl -fsS --max-time 5 --resolve "$API_DOMAIN:443:127.0.0.1" "https://$API_DOMAIN/health" 2>/dev/null; then
    echo
    echo "GhostQA is running."
    echo "On Vercel, set NEXT_PUBLIC_API_URL=https://$API_DOMAIN and redeploy, then open $DASHBOARD_URL/demo"
    exit 0
  fi
  sleep 5
done

cat <<HELP
https://$API_DOMAIN did not answer yet. Check, in this order:
  1. Ports 80 and 443 are open in your cloud provider's firewall (Oracle: the subnet's security list).
  2. Everything is running:       sudo docker compose -f docker-compose.prod.yml ps
  3. What the web server says:    sudo docker compose -f docker-compose.prod.yml logs --tail 30 caddy api
Then run this script again.
HELP
exit 1
