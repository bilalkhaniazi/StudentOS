"""Live project ideas for a career, from GitHub's public search.

Not a fixed list. Each brief is built from a repository returned at request time.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "StudentOS-project-ideas/0.1 (academic prototype; GitHub public search)"
SEARCH = "https://api.github.com/search/repositories"

CAREER_QUERY = {
    "data-engineer": "data engineering pipeline",
    "cloud-engineer": "cloud infrastructure kubernetes",
    "backend-engineer": "backend rest api",
    "ml-engineer": "machine learning project",
}

_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_SECONDS = 60 * 60


def _skill_token(skills: list[dict[str, Any]]) -> str:
    for skill in skills:
        if skill.get("gap") not in {"missing", "weak"}:
            continue
        label = re.sub(r"[^a-z0-9 +#.-]+", " ", (skill.get("label") or "").lower())
        label = re.sub(r"\s+", " ", label).strip()
        if label:
            return label.split("/")[0].strip()[:40]
    return ""


def ideas_from_repos(
    repos: list[dict[str, Any]],
    *,
    career_label: str,
    gap_labels: list[str],
) -> list[dict[str, Any]]:
    gaps = ", ".join(gap_labels[:3]) if gap_labels else career_label
    out: list[dict[str, Any]] = []
    for repo in repos:
        name = (repo.get("name") or "").replace("-", " ").replace("_", " ").strip()
        if not name:
            continue
        description = re.sub(r"\s+", " ", (repo.get("description") or "")).strip()
        topics = [t for t in (repo.get("topics") or []) if isinstance(t, str)]
        topic_bit = ", ".join(topics[:4])
        if description:
            looks_like = (
                f"Build your own small version of “{name}”: {description} "
                "Ship a public repo with a README, a short demo, and sample data you can explain in an interview."
            )
        else:
            looks_like = (
                f"Build a small original project in the same vein as “{name}”"
                + (f" ({topic_bit})" if topic_bit else "")
                + ". A README, a runnable demo, and one diagram are enough to show the work."
            )
        out.append(
            {
                "title": name[:80],
                "looksLike": looks_like,
                "resume": (
                    f"On a resume this is one project line for {career_label}: "
                    f"it gives you something concrete to say about {gaps}, "
                    "instead of only listing the tool names."
                ),
                "sourceName": repo.get("full_name") or name,
                "sourceUrl": repo.get("html_url"),
                "stars": repo.get("stargazers_count"),
                "attribution": "Idea shaped from a public GitHub repository. Build your own work; don't copy the repo.",
            }
        )
        if len(out) >= 3:
            break
    return out


def fetch_project_ideas(
    career_id: str,
    career_label: str,
    skills: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    skills = skills or []
    token = _skill_token(skills)
    cache_key = f"{career_id}|{token}"
    cached = _CACHE.get(cache_key)
    now = time.time()
    if cached and now - cached[0] < _CACHE_SECONDS:
        return cached[1]

    base = CAREER_QUERY.get(career_id, career_label)
    q = f"{base} {token}".strip()
    qs = urllib.parse.urlencode(
        {
            "q": f"{q} in:name,description,topics stars:>=30",
            "sort": "stars",
            "order": "desc",
            "per_page": 5,
        }
    )
    req = urllib.request.Request(
        f"{SEARCH}?{qs}",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    gaps = [s.get("label") for s in skills if s.get("gap") in {"missing", "weak"} and s.get("label")]
    ideas = ideas_from_repos(
        payload.get("items") or [],
        career_label=career_label or career_id,
        gap_labels=gaps,
    )
    _CACHE[cache_key] = (now, ideas)
    return ideas
