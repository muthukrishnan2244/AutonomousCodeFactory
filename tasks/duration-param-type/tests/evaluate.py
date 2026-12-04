"""Print 1 when every FAIL_TO_PASS and PASS_TO_PASS test passed, else 0."""
import json
import sys

config = json.load(open(sys.argv[1]))
try:
    results = json.load(open(sys.argv[2]))
except (OSError, ValueError):
    results = {}
bad = {}
for group in ("FAIL_TO_PASS", "PASS_TO_PASS"):
    missed = [t for t in config[group] if results.get(t) != "passed"]
    bad[group] = missed
    print(f"{group}: {len(config[group]) - len(missed)}/{len(config[group])} passed", file=sys.stderr)
    for t in missed[:20]:
        print(f"  not passed: {t} ({results.get(t, 'missing')})", file=sys.stderr)
print(1 if not any(bad.values()) else 0)
