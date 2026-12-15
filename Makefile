.PHONY: test

## Every tool's tests.
test:
	node --test --test-timeout=60000 eval-trace/test/*.test.mjs
	python3 -m pytest -q -p no:cacheprovider eval-trace/tests
