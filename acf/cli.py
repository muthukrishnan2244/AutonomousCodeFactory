"""Command line: `python -m acf run` builds tasks end to end."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Settings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="acf", description="Click Task Factory")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the whole pipeline (stages 1-10)")
    r.add_argument("-n", "--generate", type=int, default=8, help="ideas to generate (default 8)")
    r.add_argument("-k", "--keep", type=int, default=5, help="best tasks to keep (default 5)")
    r.add_argument("--only", help="comma-separated dimension ids to build")
    r.add_argument("--replay", action="store_true", help="use only cached LLM results (no API calls)")
    r.add_argument("--live", action="store_true", help="ignore the cache and call the LLM again")
    r.add_argument("--no-harbor", action="store_true", help="stop after packaging (skip stage 10)")
    r.add_argument("--reruns", type=int, default=3, help="Harbor runs per agent (default 3)")
    r.add_argument("-j", "--jobs", type=int, default=2, help="tasks built in parallel")

    sub.add_parser("analyze", help="stage 1 only: print API and test counts")

    v = sub.add_parser("verify", help="stage 10 only: Harbor nop + oracle for packaged tasks")
    v.add_argument("tasks", nargs="*", help="task folders (default: all under tasks/)")
    v.add_argument("--reruns", type=int, default=3)

    sub.add_parser("score", help="print the scoreboard of shipped tasks")
    sub.add_parser("doctor", help="check Python, git, Docker, Harbor and Claude Code")

    args = p.parse_args(argv)
    s = Settings()

    if args.cmd == "run":
        if args.replay:
            s.llm_mode = "replay"
        elif args.live:
            s.llm_mode = "live"
        s.harbor_reruns = args.reruns
        from .doctor import preflight
        if not preflight(s, need_llm=s.llm_mode != "replay", need_harbor=not args.no_harbor):
            return 1
        from .pipeline import run_pipeline
        only = args.only.split(",") if args.only else None
        report = run_pipeline(s, n=args.generate, keep=args.keep, only=only,
                              harbor=not args.no_harbor, jobs=args.jobs)
        print(json.dumps({"kept": report["kept"],
                          "results": {r["slug"]: r["result"] for r in report["results"]}}, indent=1))
        from .score import main as score_main
        return score_main(s) if not args.no_harbor else 0
    if args.cmd == "analyze":
        from .stages.analyzer import analyze
        a = analyze(s)
        print(f"click {a['commit'][:12]}: {len(a['api'])} modules, {len(a['passing_tests'])} passing tests")
        return 0
    if args.cmd == "verify":
        from .doctor import preflight
        if not preflight(s, need_llm=False, need_harbor=True):
            return 1
        from .stages.harbor_run import verify
        tasks = [Path(t) for t in args.tasks] or sorted(
            d for d in s.tasks.iterdir() if (d / "task.toml").exists())
        ok = True
        for t in tasks:
            ok &= verify(s, t.resolve(), args.reruns)["verified"]
        return 0 if ok else 1
    if args.cmd == "doctor":
        from .doctor import preflight
        return 0 if preflight(s, need_llm=True, need_harbor=True) else 1
    if args.cmd == "score":
        from .score import main as score_main
        return score_main(s)
    return 2


if __name__ == "__main__":
    sys.exit(main())
