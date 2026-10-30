"""Serve The Muse job snapshot, filtered to the four locked careers."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
JOBS_PATH = ROOT / "data" / "jobs" / "muse_jobs.json"
META_PATH = ROOT / "data" / "jobs" / "ingest_meta.json"

VALID_CAREERS = {
    "data-engineer",
    "cloud-engineer",
    "backend-engineer",
    "ml-engineer",
}


@lru_cache(maxsize=1)
def _load() -> tuple[tuple[dict[str, Any], ...], dict[str, Any]]:
    if not JOBS_PATH.exists():
        return tuple(), {
            "source": "The Muse Public API v2",
            "jobCount": 0,
            "attribution": "No local job snapshot yet. Run: python -m pipeline.jobs_muse",
        }
    jobs = json.loads(JOBS_PATH.read_text(encoding="utf-8"))
    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    return tuple(jobs), meta


def reload_jobs() -> None:
    _load.cache_clear()


def list_jobs(
    *,
    career: str | None = None,
    q: str | None = None,
    limit: int = 40,
) -> dict[str, Any]:
    jobs, meta = _load()
    career_id = career if career in VALID_CAREERS else None
    needle = (q or "").strip().lower()
    out: list[dict[str, Any]] = []
    for job in jobs:
        if career_id and career_id not in (job.get("careerIds") or []):
            continue
        if needle:
            hay = " ".join(
                [
                    str(job.get("title") or ""),
                    str(job.get("company") or ""),
                    " ".join(job.get("locations") or []),
                    str(job.get("snippet") or ""),
                ]
            ).lower()
            if needle not in hay:
                continue
        out.append(job)
        if len(out) >= max(1, min(limit, 100)):
            break
    counts: dict[str, int] = {cid: 0 for cid in VALID_CAREERS}
    for job in jobs:
        for cid in job.get("careerIds") or []:
            if cid in counts:
                counts[cid] += 1
    return {
        "count": len(out),
        "totalInSnapshot": len(jobs),
        "careerCounts": counts,
        "career": career_id,
        "q": q or None,
        "jobs": out,
        "meta": {
            "source": meta.get("source"),
            "sourceUrl": meta.get("sourceUrl"),
            "fetchedAt": meta.get("fetchedAt"),
            "attribution": meta.get("attribution"),
            "jobCount": meta.get("jobCount", len(jobs)),
        },
    }


def get_job(job_id: str) -> dict[str, Any] | None:
    jobs, _ = _load()
    for job in jobs:
        if str(job.get("id")) == str(job_id):
            return job
    return None
