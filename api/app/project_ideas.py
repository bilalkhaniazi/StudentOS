"""Live project ideas for a career, from GitHub's public search.

Not a fixed list. Each brief is built from a repository returned at request time.
Refresh walks forward through the search so the next pair is new.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "StudentOS-project-ideas/0.1 (academic prototype; GitHub public search)"
SEARCH = "https://api.github.com/search/repositories"
PAGE_SIZE = 2

CAREER_QUERY = {
    "data-engineer": "data engineering pipeline",
    "cloud-engineer": "cloud infrastructure kubernetes",
    "backend-engineer": "backend rest api",
    "ml-engineer": "machine learning application",
}

_SKIP = re.compile(
    r"\b(awesome|roadmap|bootcamp|cheatsheet|cheat-sheet|interview|curated list|list of)\b",
    re.I,
)
_POOL: dict[str, list[dict[str, Any]]] = {}


def clean_text(value: str | None) -> str:
    text = value or ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[|·•●▪▶►]+", " ", text)
    text = re.sub(r"[^\w\s,.'’:+#/-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -,:")
    return text[:280]


def _usable(repo: dict[str, Any]) -> bool:
    name = f"{repo.get('full_name') or ''} {repo.get('name') or ''}"
    description = repo.get("description") or ""
    if _SKIP.search(name) or _SKIP.search(description):
        return False
    cleaned = clean_text(description)
    return len(cleaned) >= 40


def ideas_from_repos(
    repos: list[dict[str, Any]],
    *,
    career_label: str,
    gap_labels: list[str],
    limit: int = PAGE_SIZE,
) -> list[dict[str, Any]]:
    gaps = ", ".join(gap_labels[:2]) if gap_labels else career_label
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for repo in repos:
        if not _usable(repo):
            continue
        full_name = repo.get("full_name") or repo.get("name") or ""
        if not full_name or full_name in seen:
            continue
        seen.add(full_name)
        title = clean_text((repo.get("name") or "").replace("-", " ").replace("_", " "))
        description = clean_text(repo.get("description"))
        out.append(
            {
                "title": title[:80] or full_name,
                "looksLike": (
                    f"Build your own small version of {title}: {description} "
                    "Keep it to a public repo with a README and a short demo you can explain."
                ),
                "resume": (
                    f"On a resume this is one {career_label} project line. "
                    f"It gives you a concrete example of {gaps}, instead of only listing tool names."
                ),
                "sourceName": full_name,
                "sourceUrl": repo.get("html_url"),
            }
        )
        if len(out) >= limit:
            break
    return out


def _search_page(query: str, page: int) -> list[dict[str, Any]]:
    qs = urllib.parse.urlencode(
        {
            "q": f"{query} NOT awesome NOT roadmap NOT bootcamp in:description stars:>=20",
            "sort": "stars",
            "order": "desc",
            "per_page": 10,
            "page": page,
        }
    )
    req = urllib.request.Request(
        f"{SEARCH}?{qs}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    items = payload.get("items")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def fetch_project_ideas(
    career_id: str,
    career_label: str,
    skills: list[dict[str, Any]] | None = None,
    page: int = 0,
) -> list[dict[str, Any]]:
    """Return two project briefs for this career. `page` skips ahead to a new pair."""
    skills = skills or []
    gaps = [s.get("label") for s in skills if s.get("gap") in {"missing", "weak"} and s.get("label")]
    query = CAREER_QUERY.get(career_id, career_label or career_id)
    pool = _POOL.setdefault(career_id, [])
    seen = {idea.get("sourceName") for idea in pool}
    github_page = 1 + (len(pool) // 8)
    need = max(PAGE_SIZE, (max(page, 0) + 1) * PAGE_SIZE)
    while len(pool) < need and github_page <= 5:
        batch = ideas_from_repos(
            _search_page(query, github_page),
            career_label=career_label or career_id,
            gap_labels=gaps,
            limit=10,
        )
        added = 0
        for idea in batch:
            if idea.get("sourceName") in seen:
                continue
            seen.add(idea.get("sourceName"))
            pool.append(idea)
            added += 1
        github_page += 1
        if added == 0:
            break
    start = max(page, 0) * PAGE_SIZE
    chunk = pool[start : start + PAGE_SIZE]
    if len(chunk) < PAGE_SIZE and pool:
        # Stay on the last full pair instead of returning a single leftover.
        last = max(0, (len(pool) // PAGE_SIZE) - 1) * PAGE_SIZE
        chunk = pool[last : last + PAGE_SIZE]
    return chunk
