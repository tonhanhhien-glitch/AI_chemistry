#!/usr/bin/env bash
# Run against the manuscript sources in a disposable tree, leaving the checkout alone.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$here"
base=643c67b761ece5ff705d96e2e74a278d06f123a4
client=defd2fc735cb6cba39979af508a6990cc9bc9437
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export EVAL_OUT="${EVAL_OUT:-$here/generated}"
mkdir -p "$EVAL_OUT"
EVAL_OUT=$(cd "$EVAL_OUT" && pwd)
export ENABLE_PUBCHEM=0 ENABLE_PUBCHEM_PROPERTIES=0 ENABLE_RDKIT=0 ENABLE_NIST_CCCBDB=0
git -C "$here/.." archive "$base" backend frontend | tar -xf - -C "$tmp"
cmp "$here/data/experimental_geometries.json" "$tmp/backend/app/data/experimental_geometries.json"
cmp "$here/data/curated_molecules.json" "$tmp/backend/app/data/curated_molecules.json"
case "${1:-offline}" in
  offline)
    export ENABLE_ANTHROPIC=0 ENABLE_OPENAI=0 ENABLE_OPENROUTER=0
    cd "$tmp/backend"
    python "$here/bench.py"
    python "$here/faults.py"
    python "$here/sample.py" > "$EVAL_OUT/rq5_sample.csv"
    cmp "$EVAL_OUT/rq5_sample.csv" "$here/data/rq5_sample.csv"
    python "$here/survey.py"
    cmp "$EVAL_OUT/rq3_cases.json" "$here/results/rq3_cases.json"
    mkdir -p "$tmp/archives"
    cp "$here"/results/rq5_run_*.json "$tmp/archives/"
    python "$here/summarize_live.py" "$tmp/archives"/rq5_run_*.json
    python "$here/audit_live.py" "$tmp/archives"/rq5_run_*.json
    for report in "$tmp"/archives/*.audit.txt; do
      cmp "$report" "$here/results/$(basename "$report")"
    done
    python -m pytest -q
    cd "$tmp/frontend"
    npm ci --no-audit --no-fund
    if node -p 'Number(process.versions.node.split(".")[0])' | grep -q '^25$'; then
      export NODE_OPTIONS="${NODE_OPTIONS:-} --no-experimental-webstorage"
    fi
    npm test
    ;;
  live)
    git -C "$here/.." archive "$client" backend/app/{services/llm_client,core/config,schemas/explanation_schema,schemas/chat_schema}.py | tar -xf - -C "$tmp"
    cd "$tmp"
    git apply --unidiff-zero "$here/capture_model.patch"
    cd backend
    python "$here/live_llm.py" "${2:?supply a run label}"
    ;;
  *) echo 'Usage: run.sh [offline | live RUN_LABEL]' >&2; exit 2 ;;
esac
