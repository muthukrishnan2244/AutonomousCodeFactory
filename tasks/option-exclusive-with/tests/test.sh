#!/bin/bash
# Score: 1 only if every FAIL_TO_PASS and PASS_TO_PASS test passes.
set -uo pipefail
mkdir -p /logs/verifier
cd /app
# Pristine copies of click's own tests, plus the hidden tests for this task.
rm -rf /app/tests
cp -r /tests/upstream_tests /app/tests
cp /tests/test_acf_option_exclusive_with.py /app/tests/
export PYTHONPATH="/app/src:/tests"
export ACF_REPORT=/logs/verifier/results.json
python -m pytest -p acf_report -p no:cacheprovider -q -o console_output_style=classic tests \
  > /logs/verifier/pytest.log 2>&1
python /tests/evaluate.py /tests/config.json /logs/verifier/results.json \
  > /logs/verifier/reward.txt 2> /logs/verifier/evaluation.txt
cat /logs/verifier/evaluation.txt
echo "reward: $(cat /logs/verifier/reward.txt)"
