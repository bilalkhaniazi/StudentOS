"""Fetch a dated snapshot of The Muse public jobs for the four locked careers.

Free anonymous The Muse Public API v2. We are not a job board — store title,
company, location, snippet, and source URL only; students apply on The Muse.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "jobs"
OUT_JOBS = OUT_DIR / "muse_jobs.json"
OUT_META = OUT_DIR / "ingest_meta.json"

BASE = "https://www.themuse.com/api/public/jobs"
USER_AGENT = "StudentOS-jobs-ingest/0.1 (academic prototype; The Muse public API snapshot)"
CATEGORIES = ["Software Engineering", "Data Science"]

# Prefer precise role titles. Body text is only a fallback when the title is silent.
TITLE_PATTERNS: dict[str, list[str]] = {
    "data-engineer": [
        r"\bdata engineer\b",
        r"\banalytics engineer\b",
        r"\bdatabase architect\b",
        r"\bdata platform engineer\b",
        r"\bdata infrastructure\b",
        r"\betl (developer|engineer)\b",
        r"\bdatabricks\b",
        r"\bsnowflake (engineer|developer)\b",
    ],
    "cloud-engineer": [
        r"\bcloud engineer\b",
        r"\bdevops\b",
        r"\bsite reliability\b",
        r"\bsre\b",
        r"\binfrastructure engineer\b",
        r"\bplatform engineer\b",
        r"\bcloud architect\b",
        r"\bcloud (software|systems) engineer\b",
    ],
    "backend-engineer": [
        r"\bbackend\b",
        r"\bback[- ]end\b",
        r"\bsoftware engineer\b",
        r"\bfull[- ]?stack\b",
        r"\bapi engineer\b",
        r"\bsoftware developer\b",
    ],
    "ml-engineer": [
        r"\bmachine learning\b",
        r"\bml engineer\b",
        r"\bmlops\b",
        r"\bdata scientist\b",
        r"\bdata science\b",
        r"\bai engineer\b",
        r"\bapplied ai\b",
        r"\bdeep learning\b",
        r"\bllm\b",
    ],
}


def strip_html(text: str | None) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


# More specific careers first so generic "Software Engineer" does not swallow Data/ML/Cloud.
CAREER_PRIORITY = ("data-engineer", "ml-engineer", "cloud-engineer", "backend-engineer")


def map_careers(title: str, contents: str, categories: list[str] | None = None) -> list[str]:
    """Map by job title only (precise). Body text is ignored to avoid false leans."""
    del contents, categories
    title_l = title.lower()
    title_hits = [
        cid
        for cid in CAREER_PRIORITY
        if any(re.search(p, title_l, re.I) for p in TITLE_PATTERNS[cid])
    ]
    if title_hits:
        return [title_hits[0]]
    return []


def fetch_page(category: str, page: int) -> dict[str, Any]:
    qs = urllib.parse.urlencode(
        {
            "page": page,
            "descending": "true",
            "category": category,
        }
    )
    req = urllib.request.Request(
        f"{BASE}?{qs}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize_job(row: dict[str, Any]) -> dict[str, Any] | None:
    jid = str(row.get("id") or "")
    if not jid:
        return None
    title = row.get("name") or "Untitled"
    contents = row.get("contents") or ""
    cats = [c.get("name") for c in (row.get("categories") or []) if c.get("name")]
    careers = map_careers(title, contents, cats)
    if not careers:
        return None
    locs = [l.get("name") for l in (row.get("locations") or []) if l.get("name")]
    levels = [l.get("name") for l in (row.get("levels") or []) if l.get("name")]
    company = (row.get("company") or {}).get("name") or "Unknown company"
    landing = ((row.get("refs") or {}).get("landing_page")) or f"https://www.themuse.com/jobs/{jid}"
    return {
        "id": jid,
        "title": title,
        "company": company,
        "locations": locs,
        "categories": cats,
        "levels": levels,
        "publicationDate": row.get("publication_date"),
        "sourceUrl": landing,
        "snippet": strip_html(contents)[:420],
        "careerIds": careers,
        "source": "themuse",
    }


def fetch_snapshot(max_pages: int = 8) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for category in CATEGORIES:
        for page in range(max_pages):
            data = fetch_page(category, page)
            results = data.get("results") or []
            print(f"{category} page {page}: {len(results)} (total {data.get('total')})")
            if not results:
                break
            for row in results:
                job = normalize_job(row)
                if not job:
                    continue
                seen[job["id"]] = job
            page_count = int(data.get("page_count") or 0)
            if page + 1 >= page_count:
                break
            time.sleep(0.35)
    jobs = list(seen.values())
    counts = Counter()
    for job in jobs:
        for cid in job["careerIds"]:
            counts[cid] += 1
    meta = {
        "source": "The Muse Public API v2",
        "sourceUrl": "https://www.themuse.com/api/public/jobs",
        "attribution": (
            "Job listings from The Muse public API. StudentOS is not a job board - "
            "open the source link to apply. Not affiliated with The Muse."
        ),
        "fetchedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "categories": CATEGORIES,
        "jobCount": len(jobs),
        "careerCounts": dict(counts),
    }
    return jobs, meta


def save_snapshot(jobs: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JOBS.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
    OUT_META.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def load_snapshot() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not OUT_JOBS.exists():
        return [], {}
    jobs = json.loads(OUT_JOBS.read_text(encoding="utf-8"))
    meta = json.loads(OUT_META.read_text(encoding="utf-8")) if OUT_META.exists() else {}
    return jobs, meta


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-pages", type=int, default=8)
    args = parser.parse_args()
    jobs, meta = fetch_snapshot(max_pages=args.max_pages)
    save_snapshot(jobs, meta)
    print(f"Wrote {len(jobs)} jobs -> {OUT_JOBS}")
    print("Career counts:", meta.get("careerCounts"))


if __name__ == "__main__":
    main()
