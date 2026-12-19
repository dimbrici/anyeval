#!/usr/bin/env bash
mkdir -p /logs/verifier
cd /app
out=$(python -m pytest /tests -q -p no:cacheprovider 2>&1); rc=$?
echo "$out"
passed=$(echo "$out" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+')
if [ $rc -eq 0 ] && [ "${passed:-0}" -ge 12 ]; then echo 1 > /logs/verifier/reward.txt; else echo 0 > /logs/verifier/reward.txt; fi
