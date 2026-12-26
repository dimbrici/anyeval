#!/usr/bin/env bash
mkdir -p /logs/verifier
if python -m pytest /tests/test_hidden.py -q -p no:cacheprovider; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
