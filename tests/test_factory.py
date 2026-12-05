"""Unit tests for the parts of the pipeline that need no LLM, network or Docker."""

from pathlib import Path

from acf.stages.mutation import added_lines, make_mutants
from acf.stages.novelty import exists_in, jaccard, _tokens
from acf.util import extract_json, slugify

PATCH = """diff --git a/src/click/types.py b/src/click/types.py
--- a/src/click/types.py
+++ b/src/click/types.py
@@ -1,2 +1,7 @@
 import os
+
+def parse(n):
+    if n > 3 and n != 10:
+        raise ValueError("too big")
+    return n * 2
 X = 1
"""

SOURCE = 'import os\n\ndef parse(n):\n    if n > 3 and n != 10:\n        raise ValueError("too big")\n    return n * 2\nX = 1\n'


def test_added_lines_tracks_new_file_line_numbers():
    assert added_lines(PATCH) == {"src/click/types.py": {2, 3, 4, 5, 6}}


def test_mutants_only_touch_added_lines(tmp_path: Path):
    f = tmp_path / "types.py"
    f.write_text(SOURCE)
    mutants = make_mutants(f, "src/click/types.py", {2, 3, 4, 5, 6})
    ops = {m.op for m in mutants}
    assert {"compare", "boolop", "raise", "return", "binop", "string", "negate-if", "const"} <= ops
    assert all("X = 1" in m.source for m in mutants)  # line 7 untouched
    assert len({m.source for m in mutants}) == len(mutants)
    for m in mutants:
        compile(m.source, "m", "exec")


def test_mutants_skip_annotations_and_docstrings(tmp_path: Path):
    f = tmp_path / "m.py"
    f.write_text('def f(x: int = 3) -> int:\n    """Doc."""\n    return x\n')
    mutants = make_mutants(f, "m.py", {1, 2, 3})
    assert all('"""Doc."""' in m.source for m in mutants)
    assert all("x: int" in m.source and "-> int" in m.source for m in mutants)


API = {
    "core": {
        "classes": {
            "Parameter": {"bases": [], "methods": {"__init__": ["self", "param_decls", "required"]}},
            "Option": {"bases": ["Parameter"], "methods": {"__init__": ["self", "multiple", "**attrs"]}},
        },
        "functions": {},
        "names": [],
    },
    "types": {"classes": {"Choice": {"bases": [], "methods": {}}}, "functions": {}, "names": []},
}


def test_exists_in_checks_params_through_base_classes():
    assert exists_in(API, {"kind": "param", "module": "core", "target": "Option.__init__", "name": "required"})
    assert not exists_in(API, {"kind": "param", "module": "core", "target": "click.core.Option.__init__",
                               "name": "exclusive_with"})
    # same name on a different (new) method is not the same API
    assert not exists_in(API, {"kind": "param", "module": "core", "target": "Option.validate", "name": "required"})
    assert exists_in(API, {"kind": "class", "module": "types", "name": "Choice"})
    assert not exists_in(API, {"kind": "class", "module": "types", "name": "Duration"})


def test_near_duplicates_score_high():
    a = _tokens({"title": "Duration parameter type", "summary": "Parse durations like 1h30m into timedelta"})
    b = _tokens({"title": "Duration param type", "summary": "Parse durations like 1h30m into a timedelta"})
    c = _tokens({"title": "Command aliases", "summary": "Extra names resolve to the same subcommand"})
    assert jaccard(a, b) >= 0.5 > jaccard(a, c)


def test_helpers():
    assert extract_json('text ```json\n{"a": 1}\n``` more') == {"a": 1}
    assert extract_json('noise {"b": [1, 2]} tail') == {"b": [1, 2]}
    assert slugify("Duration(): param Type!") == "duration-param-type"


def test_replay_key_does_not_depend_on_checkout_path():
    from acf.llm import _key, _portable

    def material(root):
        return {"prompt": f"run {root}/.cache/check-venv/bin/python -m pytest", "model": None}

    a = _key(_portable(material("/home/user/AutonomousCodeFactory"), Path("/home/user/AutonomousCodeFactory")))
    b = _key(_portable(material("/srv/judge/acf"), Path("/srv/judge/acf")))
    assert a == b


def test_every_replay_entry_is_portable():
    import json
    from acf.llm import _key

    entries = sorted(Path(__file__).parent.parent.glob("replay/*/*.json"))
    assert entries
    for path in entries:
        material = json.loads(path.read_text())["material"]
        assert "/home/user/AutonomousCodeFactory" not in json.dumps(material), path
        assert path.stem == _key(material), path


def test_replay_key_ignores_pytest_timings_and_dict_diff_order():
    from acf.llm import _key, _portable

    def failure(items, secs):
        return {"prompt": "E     Differing items:\n" + "".join(f"E     {{'{i}': 1}} != {{'{i}': 2}}\n" for i in items)
                + f"E     Use -v to get more diff\n2 failed in {secs}s"}

    root = Path("/x")
    assert _key(_portable(failure("ab", "0.04"), root)) == _key(_portable(failure("ba", "0.31"), root))
