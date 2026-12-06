#!/usr/bin/env bash
# Fail CI if sensitive paths are committed (complements gitleaks).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
violations=0
while IFS= read -r pattern; do
  [[ -z "$pattern" || "$pattern" =~ ^# ]] && continue
  if git ls-files -- "$pattern" 2>/dev/null | grep -q .; then
    echo "FORBIDDEN PATH TRACKED: $pattern"
    git ls-files -- "$pattern"
    violations=$((violations + 1))
  fi
done <<'PATTERNS'
*.db
*.sqlite
.env
.env.*
**/credentials.json
**/secrets.json
PATTERNS
# Synthetic fixtures under tests must remain allowed
if git ls-files | grep -E '^digital_coach/tests/fixtures/.*\.(db|sqlite)$' >/dev/null; then
  echo "Note: test fixtures present (allowed):"
  git ls-files | grep -E '^digital_coach/tests/fixtures/.*\.(db|sqlite)$' || true
fi
if [[ "$violations" -gt 0 ]]; then
  echo "check-forbidden-paths: $violations violation(s)"
  exit 1
fi
echo "check-forbidden-paths: OK"