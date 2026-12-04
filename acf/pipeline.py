"""The whole pipeline: ideas in, Harbor-verified task folders out."""

from __future__ import annotations

import shutil
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import image_baseline
from .config import Settings
from .llm import ReplayMiss
from .repo import ensure_check_venv, ensure_click, worktree
from .stages import analyzer, harbor_run, ideator, local_check, mutation, novelty, packager
from .stages import solution_gen, spec_writer, test_gen
from .util import log, read_json, write_json

SOLUTION_FAULTS = {"patch", "p2p", "oracle"}
TEST_FAULTS = {"nop", "collect"}


def build_task(settings: Settings, idea: dict, analysis: dict, harbor: bool = True) -> dict:
    slug = idea["slug"]
    wd = settings.work / slug
    wd.mkdir(parents=True, exist_ok=True)
    status = {"slug": slug, "title": idea["title"], "dimension": idea["dimension"], "stages": {}}
    t0 = time.time()

    def stage(name, **info):
        status["stages"][name] = info
        write_json(wd / "status.json", status)

    write_json(wd / "idea.json", idea)
    repo = worktree(settings, slug)

    # 4 spec
    instruction = spec_writer.write_spec(settings, idea)
    (wd / "instruction.md").write_text(instruction)
    stage("4_spec", ok=True, words=len(instruction.split()))
    log("4 spec", f"{slug}: instruction.md, {len(instruction.split())} words")

    # 5-7 with retries; if the solution keeps breaking click's own tests, the statement itself
    # demands the breakage, so it is rewritten once and the loop starts over.
    test_file = test_gen.test_filename(slug)
    attempts = []
    for spec_round in range(2):
        check, patch, tests, fault, error = _generate_and_check(
            settings, slug, repo, instruction, test_file, analysis, attempts)
        p2p_streak = sum(1 for a in attempts[-2:] if a.get("fault") == "p2p")
        if check.ok or spec_round == 1 or p2p_streak < 2:
            break
        log("4 spec", f"{slug}: statement forces existing tests to break; rewriting it")
        instruction = spec_writer.revise_spec(settings, instruction, error, slug)
        (wd / "instruction.md").write_text(instruction)
        stage("4_spec_revised", ok=True, reason="solution kept breaking existing tests")
    return _finish(settings, idea, analysis, harbor, wd, repo, status, stage, t0,
                   instruction, test_file, patch, tests, check, attempts)


def _generate_and_check(settings, slug, repo, instruction, test_file, analysis, attempts):
    patch, tests, error, fault = "", "", "", ""
    oracle_fails = 0
    check = local_check.CheckResult(False, "patch", "not run")
    for attempt in range(settings.max_retries + 1):
        redo_solution = attempt == 0 or fault in SOLUTION_FAULTS and not (fault == "oracle" and oracle_fails >= 2)
        redo_tests = attempt == 0 or fault in TEST_FAULTS or (fault == "oracle" and oracle_fails >= 2)
        if redo_solution:
            sol = solution_gen.generate(settings, repo, instruction, attempt=attempt,
                                        previous_patch=patch, error=error)
            patch = sol["patch"]
            log("5 solution", f"{slug}: attempt {attempt + 1}, patch {len(patch.splitlines())} lines")
            if not patch.strip():
                error, fault = "Your previous attempt changed nothing under src/click/.", "patch"
                attempts.append({"attempt": len(attempts) + 1, "fault": fault})
                continue
        if redo_tests or not tests:
            tests = test_gen.generate(settings, repo, slug, instruction, patch,
                                      previous=tests if attempt else "",
                                      error=error if fault in TEST_FAULTS | {"oracle"} else "")
            log("6 tests", f"{slug}: {tests.count('def test_')} test functions")
        check = local_check.check(settings, repo, patch, test_file, tests, analysis["passing_tests"])
        attempts.append({"attempt": len(attempts) + 1, "ok": check.ok, "fault": check.kind,
                         "error": check.error[:1500]})
        if check.ok:
            log("7 check", f"{slug}: nop 0.0 / oracle 1.0 locally, {len(check.fail_to_pass)} F2P tests")
            break
        fault, error = check.kind, check.error
        oracle_fails = oracle_fails + 1 if fault == "oracle" else 0
        log("7 check", f"{slug}: FAIL ({fault}) attempt {attempt + 1}; retrying")
    return check, patch, tests, fault, error


def _finish(settings, idea, analysis, harbor, wd, repo, status, stage, t0,
            instruction, test_file, patch, tests, check, attempts):
    slug = idea["slug"]
    (wd / "solution.patch").write_text(patch)
    (wd / "test_file.py").write_text(tests)
    stage("5-7_generate_and_check", ok=bool(check and check.ok), attempts=attempts)
    if not (check and check.ok):
        status.update(result="dropped", reason=f"local check failed after {len(attempts)} attempts")
        write_json(wd / "status.json", status)
        return status

    # 8 mutation gate, strengthening the tests if needed
    mut = mutation.run_gate(settings, repo, patch, test_file, tests, check.fail_to_pass)
    log("8 mutation", f"{slug}: {mut['killed']}/{mut['mutants_run']} killed ({mut['score']:.0%})")
    rounds = []
    for r in range(settings.test_strengthen_rounds):
        if mut["passed"]:
            break
        survivors = [s["diff"] for s in mut["survivors"][:10]]
        new_tests = test_gen.generate(settings, repo, slug, instruction, patch,
                                      previous=tests, mutants=survivors)
        new_check = local_check.check(settings, repo, patch, test_file, new_tests, analysis["passing_tests"])
        if not new_check.ok:
            rounds.append({"round": r + 1, "ok": False, "fault": new_check.kind})
            log("8 mutation", f"{slug}: stronger tests broke the local check ({new_check.kind}); kept the old ones")
            continue
        new_mut = mutation.run_gate(settings, repo, patch, test_file, new_tests, new_check.fail_to_pass)
        rounds.append({"round": r + 1, "ok": True, "score": new_mut["score"]})
        log("8 mutation", f"{slug}: round {r + 1}: {new_mut['killed']}/{new_mut['mutants_run']} killed")
        if new_mut["score"] >= mut["score"]:
            tests, check, mut = new_tests, new_check, new_mut
    (wd / "test_file.py").write_text(tests)
    write_json(wd / "mutation.json", mut)
    stage("8_mutation", ok=mut["passed"], score=mut["score"], killed=mut["killed"],
          run=mut["mutants_run"], rounds=rounds)
    if not mut["passed"]:
        status.update(result="dropped", reason=f"mutation score {mut['score']:.0%} < {settings.mutation_threshold:.0%}")
        write_json(wd / "status.json", status)
        return status

    # 9 package
    task = packager.package(settings, idea, instruction, patch, test_file, tests,
                            check.to_dict(), mut, repo)
    stage("9_package", ok=True, path=str(task.relative_to(settings.root)))
    log("9 package", f"{slug}: {task.relative_to(settings.root)}")

    # 10 harbor
    if harbor:
        summary = harbor_run.verify(settings, task)
        stage("10_harbor", ok=summary["verified"], nop=summary["nop"]["rewards"],
              oracle=summary["oracle"]["rewards"])
        status["result"] = "verified" if summary["verified"] else "dropped"
        if not summary["verified"]:
            status["reason"] = "Harbor nop/oracle did not score 0.0/1.0"
    else:
        status["result"] = "packaged"
    status["seconds"] = round(time.time() - t0)
    status["mutation_score"] = mut["score"]
    status["fail_to_pass"] = len(check.fail_to_pass)
    write_json(wd / "status.json", status)
    return status


def run_pipeline(settings: Settings, n: int = 8, keep: int = 5, only: list[str] | None = None,
                 harbor: bool = True, jobs: int = 2) -> dict:
    ensure_click(settings)
    ensure_check_venv(settings)
    analysis = analyzer.analyze(settings)
    # PASS_TO_PASS: tests that pass both locally and inside the task image.
    in_image = set(image_baseline.image_passing_tests(settings))
    analysis = dict(analysis, passing_tests=[t for t in analysis["passing_tests"] if t in in_image])
    log("pipeline", f"{len(analysis['passing_tests'])} existing tests used as PASS_TO_PASS")

    dims = ideator.load_dimensions(settings)
    if only:
        dims = [d for d in dims if d["id"] in only]
    dims = dims[:n]
    ideas = ideator.ideate(settings, analysis, dims)
    kept, dropped = novelty.gate(settings, analysis, ideas)
    write_json(settings.work / "ideas.json", {"kept": kept, "dropped": dropped})

    def safe(idea):
        try:
            return build_task(settings, idea, analysis, harbor=harbor)
        except ReplayMiss as e:
            log("pipeline", f"{idea['slug']}: not in the replay cache; skipped ({e})")
            return {"slug": idea["slug"], "title": idea.get("title"), "dimension": idea.get("dimension"),
                    "result": "not_recorded", "reason": str(e)[:500]}
        except Exception as e:  # one task failing must not stop the others
            log("pipeline", f"{idea['slug']}: ERROR {e}")
            return {"slug": idea["slug"], "title": idea.get("title"), "dimension": idea.get("dimension"),
                    "result": "error", "reason": str(e)[:500], "trace": traceback.format_exc()[-3000:]}

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        results = list(pool.map(safe, kept))
    results += [{"slug": i["slug"], "title": i.get("title"), "dimension": i["dimension"],
                 "result": "dropped", "reason": i["dropped"], "stages": {"3_novelty": {"ok": False}}}
                for i in dropped]

    good = "verified" if harbor else "packaged"
    ranked = sorted((r for r in results if r.get("result") == good),
                    key=lambda r: (-r.get("mutation_score", 0), -r.get("fail_to_pass", 0)))
    keep_slugs = {r["slug"] for r in ranked[:keep]}
    for r in results:
        r["kept"] = r["slug"] in keep_slugs
        task_dir = settings.tasks / r["slug"]
        if not r["kept"] and task_dir.exists():
            shutil.rmtree(task_dir)
            ev = settings.evidence / r["slug"]
            if ev.exists():
                shutil.rmtree(ev)
    report = {"generated": len(ideas), "kept": sorted(keep_slugs), "results": results}
    write_json(settings.work / "run.json", report)
    write_json(settings.evidence / "run.json", {
        "generated": len(ideas), "kept": sorted(keep_slugs),
        "results": [{k: r.get(k) for k in ("slug", "title", "dimension", "result", "reason",
                                             "mutation_score", "fail_to_pass", "kept", "seconds")}
                    for r in results],
    })
    return report


def load_status(settings: Settings, slug: str) -> dict:
    return read_json(settings.work / slug / "status.json")
