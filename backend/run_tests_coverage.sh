#!/bin/bash
#
# Run tests with coverage report
#

set -e

echo "🧪 Running tests with coverage..."
echo ""

# Run tests with coverage
coverage run --source='.' manage.py test "$@"

echo ""
echo "📊 Coverage Report:"
echo "===================="
echo ""

# Generate coverage report
coverage report

echo ""
echo "💾 HTML coverage report generated in htmlcov/"
coverage html

echo ""
echo "✅ Done! Open htmlcov/index.html to view detailed coverage report."
