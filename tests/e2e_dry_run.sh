#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "=== standalone radeon-issue dry E2E ==="

python3 bin/radeon-issue --help >/dev/null
python3 bin/radeon-issue review --help >/dev/null
python3 bin/radeon-issue solve --help >/dev/null
python3 bin/radeon-issue interactive --help >/dev/null
echo "[ok] CLI parses"

python3 shared/tests/validate_skill.py --all
echo "[ok] primary and legacy skills validate"

python3 -m unittest discover -s tests -p 'test_radeon_*.py' -v
echo "[ok] reviewer/solve/interactive + legacy Issue pipeline tests pass"

LEGACY_ROOT='GH_''PROJECT_ROOT'
LEGACY_REPO='github-agent''-project'
LEGACY_IMPORT='(?:from|import) github_''agent'
if rg -n "${LEGACY_ROOT}|${LEGACY_REPO}|${LEGACY_IMPORT}" .; then
  echo "[FAIL] legacy external dependency reference remains" >&2
  exit 1
fi
echo "[ok] no external pipeline dependency remains"

echo "=== dry E2E complete; no public GitHub request was made ==="
