#!/usr/bin/env bash
# Deployt die Demo in das Vercel-Projekt onclear-demo (Team svens-projects-222afd46).
#   scripts/deploy.sh            Produktion
#   scripts/deploy.sh vorschau   nur Vorschau-URL
set -euo pipefail
cd "$(dirname "$0")/.."
TEAM="svens-projects-222afd46"
PROJEKT="onclear-demo"

scripts/sync_engine.sh "${ONCLEAR_PROTOTYP:-$HOME/onclear_prototyp}"

if [ ! -f .vercel/project.json ]; then
  npx --yes vercel@latest link --yes --project "$PROJEKT" --scope "$TEAM"
fi

if ! npx --yes vercel@latest env ls production --scope "$TEAM" 2>/dev/null | grep -q ONCLEAR_ZUGANG; then
  echo
  echo "Hinweis: ONCLEAR_ZUGANG ist noch nicht gesetzt. Ohne Einladungscodes antwortet die Demo mit 503."
  echo "  npx vercel@latest env add ONCLEAR_ZUGANG production --scope $TEAM"
  echo "  (Wert z. B.: kanzlei-test:$(openssl rand -hex 5):20)"
  echo
fi

if [ "${1:-}" = "vorschau" ]; then
  npx --yes vercel@latest deploy --scope "$TEAM"
else
  npx --yes vercel@latest deploy --prod --scope "$TEAM"
fi
