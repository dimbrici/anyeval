#!/bin/sh
# Run the hello-bm trial on Colima with a live MLflow trace.
# usage: MLFLOW_EXPERIMENT_ID=1 ./tasks/hello-bm/run-hello-bm.sh <job-name>
# Needs: Colima running, MLflow listening on 127.0.0.1:${MLFLOW_PORT:-5050}, anyeval installed
# with the harbor extra, and the key in ~/.pi/agent/auth.json (.commandcode.access).
set -e
cd "$(dirname "$0")/../.."
name="${1:?job name}"
keydir="$HOME/.cache/anyeval-key"
mkdir -p "$keydir/log-$name" && chmod 700 "$keydir"
trap 'rm -f "$keydir/key-cc.txt"' EXIT INT TERM
(umask 077; jq -r '.commandcode.access' "$HOME/.pi/agent/auth.json" > "$keydir/key-cc.txt")
export DOCKER_CONTEXT=colima
export ANYEVAL_SIDECARS="$PWD/tasks/hello-bm/sidecars" ANYEVAL_KEY_FILE="$keydir/key-cc.txt" ANYEVAL_PROXY_LOG="$keydir/log-$name"
export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:${MLFLOW_PORT:-5050}"
export OTEL_EXPORTER_OTLP_HEADERS="x-mlflow-experiment-id=${MLFLOW_EXPERIMENT_ID:?experiment id}"
sed "s/^job_name: .*/job_name: $name/" tasks/hello-bm/job.yaml > "$keydir/job-$name.yaml"
python -m anyeval.run "$keydir/job-$name.yaml"
# The key must not appear in anything the job saved.
if grep -rlF -f "$keydir/key-cc.txt" jobs/"$name" "$keydir/log-$name" 2>/dev/null; then
  echo "KEY LEAK in saved output" >&2; exit 1
fi
echo "no key in saved output"
