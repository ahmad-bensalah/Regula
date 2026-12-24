#!/usr/bin/env bash
# Runs variant A on both scenarios and leaves one event log per scenario
# in jacamo/log/events-<scenario>.csv. Needs a JDK 21.
set -euo pipefail
cd "$(dirname "$0")"

# Regenerate the organisation from the Regula spec, so JaCaMo always loads
# the XML that Regula exports.
python -m regula.moise ../specs/microgrid.yaml -o src/org/microgrid.moise.xml

for task in runNominal runFailure; do
    # The coordinator stops the system at the horizon; the time limit is
    # only a safety net.
    timeout 60 ./gradlew -q "$task" || true
done

for f in log/events-*.csv; do
    echo "== $f"
    grep -E 'violation|suspend|end_' "$f" || true
done
