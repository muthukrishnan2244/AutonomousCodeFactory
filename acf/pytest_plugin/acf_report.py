"""pytest plugin: write {node_id: outcome} to the file named by $ACF_REPORT.

Outcomes are passed, failed, skipped or error (collection error). Used both by
the local checks and, copied into each task's tests/, by the Harbor verifier.
"""

import json
import os

_results = {}


def pytest_collectreport(report):
    if report.failed:
        _results[report.nodeid or "<collection>"] = "error"


def pytest_runtest_logreport(report):
    nid = report.nodeid
    if report.failed:
        _results[nid] = "failed"
    elif report.skipped and report.when == "setup":
        _results.setdefault(nid, "skipped")
    elif report.when == "call" and report.passed:
        if _results.get(nid) != "failed":
            _results[nid] = "passed"
    elif report.when == "call" and report.skipped:
        _results.setdefault(nid, "skipped")


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("ACF_REPORT")
    if path:
        with open(path, "w") as f:
            json.dump(_results, f, indent=0, sort_keys=True)
