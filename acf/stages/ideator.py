"""Stage 2: one feature idea per dimension of click, proposed by the LLM."""

from __future__ import annotations

from ..config import CLICK_TAG, Settings
from ..llm import complete
from ..util import extract_json, log, read_json, slugify
from .analyzer import summary_text

SYSTEM = (
    "You design benchmark tasks for coding agents. Each task is one new feature for the "
    "click library, testable through its public API, small enough to implement in 50-250 "
    "lines, and not already in click."
)

PROMPT = """Propose ONE new feature for click {tag} in this area: {area}.
Seed idea (use it unless it is clearly wrong for click; you may sharpen it): {seed}

Click's current public API (signatures):
{api}

Return only a JSON object, in a ```json block, with these keys:
- "slug": short kebab-case id, e.g. "duration-param-type"
- "title": a short title
- "summary": two sentences on what the feature does and why a user wants it
- "new_api": list of new public names, each {{"kind": "class"|"function"|"param", "module": "core"|"types"|..., "target": "<Class.method or function the param is added to, for kind=param; else null>", "name": "<new name>"}}
- "behaviors": 5 to 8 precise, testable behaviors (inputs and exact results, including exact error message text where an error is raised)
- "files": the src/click/*.py files an implementation would touch
- "difficulty": "easy"|"medium"|"hard"
"""


def ideate(settings: Settings, analysis: dict, dimensions: list[dict]) -> list[dict]:
    api = summary_text(analysis["api"])
    ideas = []
    for dim in dimensions:
        prompt = PROMPT.format(tag=CLICK_TAG, area=dim["area"], seed=dim["seed"], api=api)
        text = complete(settings, "ideate", prompt, SYSTEM, scope=dim["id"])
        try:
            idea = extract_json(text)
        except ValueError as e:
            log("2 ideator", f"{dim['id']}: unparseable answer ({e}); skipped")
            continue
        idea["dimension"] = dim["id"]
        idea["slug"] = slugify(idea.get("slug") or idea.get("title", dim["id"]))
        idea.setdefault("new_api", [])
        idea.setdefault("behaviors", [])
        ideas.append(idea)
        log("2 ideator", f"{dim['id']}: {idea['title']}")
    return ideas


def load_dimensions(settings: Settings, limit: int | None = None) -> list[dict]:
    dims = read_json(settings.root / "seeds" / "ideas.json")["dimensions"]
    return dims[:limit] if limit else dims
