"""Summarize the shipped tasks: Harbor rewards, test counts and mutation scores."""

from __future__ import annotations

import json
from pathlib import Path

from .config import Settings


def scoreboard(settings: Settings) -> tuple[str, bool]:
    rows, all_ok = [], True
    for task in sorted(p for p in settings.tasks.iterdir() if (p / "task.toml").exists()) \
            if settings.tasks.exists() else []:
        meta = json.loads((task / "metadata.json").read_text())
        summ_path = settings.evidence / task.name / "summary.json"
        summ = json.loads(summ_path.read_text()) if summ_path.exists() else None
        nop = summ["nop"]["rewards"] if summ else None
        ora = summ["oracle"]["rewards"] if summ else None
        ok = bool(summ and summ["verified"] and meta["mutation"]["score"] >= settings.mutation_threshold)
        all_ok &= ok
        rows.append((task.name, meta["idea"]["dimension"], meta["fail_to_pass"], meta["pass_to_pass"],
                     f"{meta['mutation']['killed']}/{meta['mutation']['mutants_run']} "
                     f"({meta['mutation']['score']:.0%})", nop, ora, "yes" if ok else "NO"))
    head = ("task", "dimension", "F2P", "P2P", "mutants killed", "nop", "oracle", "verified")
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        lines.append("| " + " | ".join(str(x) for x in r) + " |")
    if not rows:
        lines.append("| (no tasks yet) |")
        all_ok = False
    return "\n".join(lines), all_ok


def main(settings: Settings | None = None) -> int:
    settings = settings or Settings()
    table, ok = scoreboard(settings)
    print(table)
    out = settings.evidence / "scoreboard.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("# Scoreboard\n\n" + table + "\n")
    print(f"\n{'ALL TASKS VERIFIED' if ok else 'NOT ALL TASKS VERIFIED'} — written to {out}")
    return 0 if ok else 1
