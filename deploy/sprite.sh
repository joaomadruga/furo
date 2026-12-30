#!/usr/bin/env bash
# Deploys nino to a Sprite. Safe to run again: it updates the code and keeps the data.
# Usage: deploy/sprite.sh ORG NAME
# Without a local .env (as in GitHub Actions) the settings already on the Sprite stay as they are.
set -euo pipefail
# The folder on the Sprite is still ~/furo, the old name: the data, the .env and the alarm clock live there.
org=${1:?usage: deploy/sprite.sh ORG NAME}; name=${2:?usage: deploy/sprite.sh ORG NAME}
cd "$(dirname "$0")/.."
command -v fly >/dev/null || fly() { flyctl "$@"; }  # GitHub's runner only has flyctl
on=(-o "$org" -s "$name")
if [ -f .env ]; then
  fly sprites list -o "$org" >/dev/null || { echo "No access to $org. Run: fly auth login"; exit 1; }
  fly sprites info "${on[@]}" >/dev/null 2>&1 || fly sprites create -o "$org" "$name" --skip-console
  fly sprites config update "${on[@]}" --url-auth public
  url=$(fly sprites url "${on[@]}" --json | grep -oE 'https://[^" ]+' | head -1)
else  # GitHub's token can only run commands on this Sprite, so the one-time setup is not repeated
  url=$(fly sprites exec "${on[@]}" --no-stdin -- sh -c 'sed -n "s/^PUBLIC_URL=//p" "$HOME/furo/.env"' | tr -d '\r')
fi
[ -n "$url" ] || { echo "Could not find the Sprite's URL. The first deploy runs from a machine that has .env."; exit 1; }

echo "── code"
COPYFILE_DISABLE=1 tar czf - --exclude __pycache__ --exclude .DS_Store --exclude node_modules --exclude .env pyproject.toml uv.lock nino bridge |
  fly sprites exec "${on[@]}" --stdin -- sh -c 'mkdir -p "$HOME/furo" && cd "$HOME/furo" && rm -rf furo nino && tar xzf -'

if [ -f .env ]; then
  echo "── settings (PUBLIC_URL is the Sprite's; Firecrawl, Pinecone and Deepgram go through connectors, so their keys stay here)"
  { grep -vE '^(PUBLIC_URL|FIRECRAWL_API_KEY|FIRECRAWL_BASE_URL|PINECONE_API_KEY|DEEPGRAM_API_KEY|DEEPGRAM_BASE_URL)=' .env; echo "PUBLIC_URL=$url"; } |
    fly sprites exec "${on[@]}" --stdin -- sh -c 'umask 077; cat > "$HOME/furo/.env"'
fi

echo "── install"
fly sprites exec "${on[@]}" --no-stdin --timeout 15m -- sh -lc '
  set -e
  cd "$HOME/furo"
  export PATH="$HOME/.local/bin:$PATH"
  command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
  uv sync --frozen --no-dev
  uv run --no-sync playwright install --with-deps chromium
  uv run --no-sync nino get-voice
  uv run --no-sync nino doctor || true
  # The Sprite URL goes to the service named "http"
  sprite-env service register http --port 8080 --protocol http --cwd "$HOME/furo" -- "$HOME/furo/.venv/bin/nino" serve --port 8080
  sprite-env service restart http
  # Groups run only after a number is linked (bridge/README.md). The bridge gets its own secret and no other key.
  if [ -f data/groups/session/creds.json ]; then
    (umask 077; grep "^GROUPS_SECRET=" .env > bridge/.env)
    (cd bridge && npm ci --omit=dev --no-audit --no-fund)
    sprite-env service register groups --cwd "$HOME/furo/bridge" -- "$(mise which node 2>/dev/null || command -v node)" --env-file=.env bridge.js
    sprite-env service restart groups
  fi
'

if [ -f .env ]; then
  echo "── alarm clock (the Sprite sleeps when idle)"
  fly sprites automations create "${on[@]}" tick --cron '7,22,37,52 * * * *' --timeout 2m --exec -- sh -c '
  secret=$(sed -n "s/^TICK_SECRET=//p" "$HOME/furo/.env")
  curl -fsS --max-time 90 --retry 5 --retry-all-errors -X POST -H "Authorization: Bearer $secret" http://localhost:8080/tick'
fi

echo "── check"
curl -fsS --max-time 70 --retry 5 --retry-all-errors "$url/"
echo
echo "nino is live at $url"
echo "First deploy? Connect WhatsApp: fly sprites exec ${on[*]} -- sh -c 'cd ~/furo && .venv/bin/nino register-webhook'"
echo "And set NINO_API_URL=$url in Vercel, then redeploy the site."
