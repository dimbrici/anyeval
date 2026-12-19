#!/bin/bash
# Verifier: runs the hidden pytest tests in /tests against /app.
# Reward 1 only if pytest passes AND exactly EXPECTED tests are collected.
EXPECTED=5
mkdir -p /logs/verifier
cd /app || { echo 0 > /logs/verifier/reward.txt; exit 1; }
python -m pytest /tests -q -p no:cacheprovider
rc=$?
collected=$(python -m pytest /tests --collect-only -q -p no:cacheprovider 2>/dev/null | grep -oE '^[0-9]+ tests? collected' | grep -oE '^[0-9]+')
echo "pytest exit=$rc collected=${collected:-0} expected=$EXPECTED"
if [ "$rc" -eq 0 ] && [ "${collected:-0}" = "$EXPECTED" ]; then
  echo 1 > /logs/verifier/reward.txt; exit 0
fi
echo 0 > /logs/verifier/reward.txt; exit 1
