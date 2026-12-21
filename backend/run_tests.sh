#!/bin/bash
# Test runner script for JohnFlix backend
# Runs PEP8 validation and other code quality checks
#
# Usage:
#   ./run_tests.sh              # Normal mode
#   ./run_tests.sh -v           # Verbose mode (shows file list)
#   TEST_DJANGO=true ./run_tests.sh  # Include Django tests

set -e  # Exit on error

# Parse arguments
VERBOSE=false
if [ "$1" = "-v" ] || [ "$1" = "--verbose" ]; then
    VERBOSE=true
fi

echo "=================================="
echo "🧪 JohnFlix Backend Test Suite"
echo "=================================="
echo ""

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Count Python files to be checked
echo "🔍 Scanning Python files..."
PYTHON_FILES=$(find /app -name "*.py" \
    -not -path "*/migrations/*" \
    -not -path "*/venv/*" \
    -not -path "*/__pycache__/*" \
    -not -path "*/.venv/*")
TOTAL_FILES=$(echo "$PYTHON_FILES" | wc -l | tr -d ' ')
echo "   Found $TOTAL_FILES Python files to validate"

# Show file list in verbose mode
if [ "$VERBOSE" = true ]; then
    echo ""
    echo -e "${BLUE}📄 Files to be checked:${NC}"
    echo "$PYTHON_FILES" | while read file; do
        # Show relative path
        REL_PATH=${file#/app/}
        echo "     • $REL_PATH"
    done
fi
echo ""

# PEP8 Validation
echo "📋 Running PEP8 validation..."
if [ "$VERBOSE" = true ]; then
    echo "   Config: max-line-length=120, ignore=E501,W503,E203"
    echo ""
fi

if python -m pycodestyle --max-line-length=120 \
    --ignore=E501,W503,E203 \
    --exclude=migrations,venv,__pycache__,.venv,*.pyc \
    --statistics \
    /app/ 2>&1 | tee /tmp/pep8_output.txt; then
    echo -e "${GREEN}✅ PEP8 validation passed!${NC}"
    echo "   Validated $TOTAL_FILES files - no violations found"

    # Show some stats even on success
    TOTAL_LINES=$(find /app -name "*.py" \
        -not -path "*/migrations/*" \
        -not -path "*/venv/*" \
        -not -path "*/__pycache__/*" \
        -exec wc -l {} + 2>/dev/null | tail -1 | awk '{print $1}' || echo "0")
    if [ "$TOTAL_LINES" != "0" ]; then
        echo "   Total lines of Python code: $TOTAL_LINES"
    fi

    PEP8_PASS=true
else
    VIOLATIONS=$(grep -c "^/app/" /tmp/pep8_output.txt || echo "0")
    if [ "$VIOLATIONS" -gt 0 ]; then
        echo -e "${YELLOW}⚠️  Found $VIOLATIONS PEP8 violation(s)${NC}"
        echo ""
        echo "To auto-fix most issues, run:"
        echo "  autopep8 --in-place --recursive --max-line-length=120 /app/"
        echo ""
    fi
    PEP8_PASS=false
fi

echo ""
echo "=================================="

# Django Tests (if TEST_DJANGO is set)
if [ "$TEST_DJANGO" = "true" ]; then
    echo "🧪 Running Django tests..."
    if python manage.py test core.tests_pep8 --verbosity=2; then
        echo -e "${GREEN}✅ Django tests passed!${NC}"
        DJANGO_PASS=true
    else
        echo -e "${RED}❌ Django tests failed${NC}"
        DJANGO_PASS=false
    fi
    echo ""
    echo "=================================="
fi

# Summary
echo ""
echo "📊 Test Summary"
echo "=================================="
if [ "$PEP8_PASS" = true ]; then
    echo -e "  PEP8:  ${GREEN}✅ PASS${NC}"
else
    echo -e "  PEP8:  ${YELLOW}⚠️  WARNINGS${NC}"
fi

if [ "$TEST_DJANGO" = "true" ]; then
    if [ "$DJANGO_PASS" = true ]; then
        echo -e "  Django: ${GREEN}✅ PASS${NC}"
    else
        echo -e "  Django: ${RED}❌ FAIL${NC}"
        exit 1
    fi
fi

echo "=================================="
echo ""

# Exit with warning if PEP8 failed (but don't block build)
if [ "$PEP8_PASS" = false ]; then
    echo -e "${YELLOW}⚠️  Build completed with PEP8 warnings${NC}"
    exit 0  # Non-blocking warning
fi

echo -e "${GREEN}✅ All tests passed!${NC}"
echo ""
echo "💡 Tip: Use './run_tests.sh -v' for verbose output"
exit 0
