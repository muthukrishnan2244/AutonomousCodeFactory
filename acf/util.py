from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path


def log(stage: str, msg: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    print(f"[{stamp}] {stage:<14} {msg}", file=sys.stderr, flush=True)


def run(cmd, cwd=None, env=None, timeout=None, check=True, input=None,
        text_mode=True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [str(c) for c in cmd], cwd=cwd, env=env, timeout=timeout, input=input,
        capture_output=True, text=text_mode,
    )
    if check and proc.returncode != 0:
        out, err = proc.stdout, proc.stderr
        if not text_mode:
            out, err = out.decode(errors="replace"), err.decode(errors="replace")
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(map(str, cmd))}\n"
            f"{out[-4000:]}\n{err[-4000:]}"
        )
    return proc


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n")


def read_json(path: Path):
    return json.loads(path.read_text())


_FENCE = re.compile(r"```(?:[a-zA-Z0-9_+-]*)\n(.*?)```", re.S)


def extract_block(text: str, lang: str | None = None) -> str:
    """Return the first fenced block (of `lang`, if given), else the text itself."""
    if lang:
        m = re.search(rf"```{lang}\n(.*?)```", text, re.S)
        if m:
            return m.group(1)
    m = _FENCE.search(text)
    return m.group(1) if m else text


def extract_json(text: str):
    block = extract_block(text, "json")
    try:
        return json.loads(block)
    except json.JSONDecodeError:
        start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
        if start < 0:
            raise
        end = max(text.rfind("}"), text.rfind("]"))
        return json.loads(text[start : end + 1])


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48]
