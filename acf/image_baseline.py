"""Which of click's tests pass inside the task image itself.

Some click tests depend on the machine (e.g. the pager tests need `less`). PASS_TO_PASS
must only hold tests that pass both locally and in the image Harbor runs, so this builds
the base task image once per commit and runs click's suite in it.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from .config import CLICK_COMMIT, Settings
from .util import log, read_json, run, write_json

PLUGIN = Path(__file__).resolve().parent / "pytest_plugin" / "acf_report.py"


def image_passing_tests(settings: Settings) -> list[str]:
    out = settings.work / "image_baseline.json"
    if out.exists():
        data = read_json(out)
        if data.get("commit") == CLICK_COMMIT:
            return data["passing_tests"]
    from .stages.packager import DOCKERFILE, _archive
    from .config import BASE_IMAGE
    from .repo import ensure_click, ensure_wheels

    tag = f"acf-click-base:{CLICK_COMMIT[:12]}"
    with tempfile.TemporaryDirectory() as tmp:
        ctx = Path(tmp)
        _archive(ensure_click(settings), ctx / "click",
                 ["src", "tests", "pyproject.toml", "README.md", "LICENSE.txt", "CHANGES.md"])
        shutil.copytree(ensure_wheels(settings), ctx / "wheels")
        (ctx / "Dockerfile").write_text(DOCKERFILE.format(image=BASE_IMAGE))
        log("baseline", f"building {tag} to find the tests that pass in the task image")
        run(["docker", "build", "-q", "-t", tag, str(ctx)], timeout=1800)

        res = ctx / "res"
        res.mkdir()
        shutil.copy2(PLUGIN, res / "acf_report.py")
        res.chmod(0o777)
        run(["docker", "run", "--rm", "-v", f"{res}:/res", "-e", "ACF_REPORT=/res/results.json",
             "-e", "PYTHONPATH=/res", tag, "python", "-m", "pytest", "-p", "acf_report",
             "-p", "no:cacheprovider", "-q", "tests"], timeout=1800, check=False)
        results = json.loads((res / "results.json").read_text())
    passing = sorted(t for t, o in results.items() if o == "passed")
    write_json(out, {"commit": CLICK_COMMIT, "image": tag, "passing_tests": passing,
                     "not_passing": sorted(t for t, o in results.items() if o != "passed")})
    log("baseline", f"{len(passing)} tests pass in the task image")
    return passing
