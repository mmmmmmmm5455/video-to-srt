#!/usr/bin/env bash
# verify_local.sh — Run the same checks as CI locally
# Usage: bash scripts/verify_local.sh

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

FAIL=0
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

pass() { echo -e "  ${GREEN}✓${NC} $1"; }
fail() { echo -e "  ${RED}✗${NC} $1"; FAIL=1; }

echo "=== Lint: Python syntax check ==="
for f in *.py tests/*.py; do
    if [ -f "$f" ]; then
        if python -c "import py_compile; py_compile.compile('$f', doraise=True)" 2>/dev/null; then
            pass "Syntax OK: $f"
        else
            fail "Syntax error: $f"
        fi
    fi
done

echo ""
echo "=== Import check ==="
if python -c "import transcribe, proofread, subtitle_search, web_ui, translate, api; print('All imports OK')" 2>/dev/null; then
    pass "Module imports"
else
    fail "Module imports failed"
fi

echo ""
echo "=== E2E Tests ==="
if python tests/test_e2e.py; then
    pass "E2E tests"
else
    fail "E2E tests"
fi

echo ""
if [ "$FAIL" -eq 0 ]; then
    echo -e "${GREEN}All checks passed${NC}"
else
    echo -e "${RED}Some checks failed${NC}"
fi
exit $FAIL
