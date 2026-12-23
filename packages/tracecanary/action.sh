#!/usr/bin/env bash
# Entry point of the GitHub Action in action.yml. Exits 0 on a pass, 1 on a
# regression and 2 when a result is unresolved, like the command line.
set -uo pipefail

python=
for candidate in python3 python; do
  if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    python=$candidate
    break
  fi
done
if [[ -z "$python" ]]; then
  echo "::error::TraceCanary needs Python 3.11 or later. Add actions/setup-python before this step."
  exit 2
fi

arguments=(--contract "$TRACECANARY_CONTRACT" --input-dir "$TRACECANARY_INPUT_DIR" --include-paths)
[[ -n "$TRACECANARY_BASELINE" ]] && arguments+=(--baseline "$TRACECANARY_BASELINE")
[[ "$TRACECANARY_RECURSIVE" == "true" ]] && arguments+=(--recursive)

reports=$TRACECANARY_REPORT_DIR
mkdir -p -- "$reports" || exit 2
rm -f -- "$reports/tracecanary.html" "$reports/tracecanary.sarif" "$reports/tracecanary.txt"

batch() {
  # -P keeps modules in the checked-out repository from shadowing the tool.
  PYTHONPATH="$TRACECANARY_SOURCE" "$python" -P -m tracecanary batch "${arguments[@]}" --format "$1" --output "$reports/$2"
}

batch human tracecanary.txt
code=$?
case $code in
  0) status=pass ;;
  1) status=regression ;;
  *) status=unresolved ;;
esac
echo "status=$status" >> "$GITHUB_OUTPUT"

if [[ -f "$reports/tracecanary.txt" ]]; then
  cat -- "$reports/tracecanary.txt"
  { echo '```text'; cat -- "$reports/tracecanary.txt"; echo '```'; } >> "$GITHUB_STEP_SUMMARY"
  for format in html sarif; do
    batch "$format" "tracecanary.$format"
    [[ -f "$reports/tracecanary.$format" ]] && echo "$format=$reports/tracecanary.$format" >> "$GITHUB_OUTPUT"
  done
  [[ $status == pass ]] || echo "::error::TraceCanary result: $status. The HTML report explains each finding and its next step."
else
  echo "::error::TraceCanary could not check the exports. The reason is in the log above."
fi
exit $code
