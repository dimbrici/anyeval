#!/bin/bash
# Grading contract: the reward comes from pytest's CTRF report, never from pytest's exit code.
# Set EXPECTED_TESTS to the number of tests in test_outputs.py; a wrong number makes every trial
# not-graded, which you notice at once.
EXPECTED_TESTS=1
chmod 755 /logs/verifier
rm -f /logs/verifier/ctrf.json /logs/verifier/reward.txt
pytest --ctrf /logs/verifier/ctrf.json /tests -rA -p no:cacheprovider
python3 /tests/grade.py /logs/verifier/ctrf.json "$EXPECTED_TESTS" /logs/verifier/reward.txt
