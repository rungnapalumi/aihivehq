#!/usr/bin/env bash
# Fail CI if sensitive paths are committed (complements gitleaks).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

is_allowed_env_example() {
  local p="$1"
  local base
  base="$(basename "$p")"
  [[ "$base" == ".env.example" || "$base" == ".env.sample" || "$base" == ".env.template" ]]
}

violations=0
while IFS= read -r -d '' file; do
  rel="${file#./}"
  if is_allowed_env_example "$rel"; then
    continue
  fi
  base="$(basename "$rel")"
  case "$rel" in
    *.db|*.sqlite|*.sqlite3) echo "FORBIDDEN: $rel"; violations=$((violations + 1));;
  esac
  case "$base" in
    .env|.env.local|.env.production|.env.staging|.env.development|.env.test|.env.prod)
      echo "FORBIDDEN: $rel"; violations=$((violations + 1));;
    credentials.json|secrets.json) echo "FORBIDDEN: $rel"; violations=$((violations + 1));;
    id_rsa|id_ed25519) echo "FORBIDDEN: $rel"; violations=$((violations + 1));;
    *.pem|*.p12|*.pfx|*.key) echo "FORBIDDEN: $rel"; violations=$((violations + 1));;
  esac
done < <(git ls-files -z)

if [[ "$violations" -gt 0 ]]; then
  echo "check-forbidden-paths: $violations violation(s)"
  exit 1
fi
echo "check-forbidden-paths: OK"