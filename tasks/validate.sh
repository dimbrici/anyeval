#!/usr/bin/env bash
# usage: validate.sh [tasks-dir]
# Per task: hidden tests must FAIL on environment/repo, PASS on repo + solution/overlay. Needs python3 + pytest.
set -u
root="${1:-$(dirname "$0")}"; bad=0
for t in "$root"/*/; do
  n=$(basename "$t")
  for f in instruction.md task.toml environment/Dockerfile tests/test.sh solution/solve.sh; do
    [ -f "$t/$f" ] || { echo "BAD  $n missing $f"; bad=1; continue 2; }
  done
  w=$(mktemp -d); cp -r "$t/environment/repo/." "$w/"; cp -r "$t/tests" "$w/_hidden"
  (cd "$w" && timeout 120 python3 -m pytest -q -p no:cacheprovider _hidden >/dev/null 2>&1); before=$?
  cp -r "$t/solution/overlay/." "$w/"
  (cd "$w" && timeout 120 python3 -m pytest -q -p no:cacheprovider _hidden >/dev/null 2>&1); after=$?
  if [ $before -ne 0 ] && [ $after -eq 0 ]; then echo "OK   $n"; else echo "BAD  $n (before=$before after=$after)"; bad=1; fi
  rm -rf "$w"
done
exit $bad
