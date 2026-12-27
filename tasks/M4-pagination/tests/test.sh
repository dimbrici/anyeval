#!/usr/bin/env bash
cd /app
out=$(python -m pytest /tests -q -p no:cacheprovider 2>&1); rc=$?
echo "$out"
n=$(echo "$out" | grep -Eo '[0-9]+ passed' | grep -Eo '[0-9]+')
mkdir -p /logs/verifier
if [ $rc -eq 0 ] && [ "${n:-0}" -eq 16 ]; then echo 1 > /logs/verifier/reward.txt; else echo 0 > /logs/verifier/reward.txt; fi
