"""Serve multi-board public job openings filtered to the four locked careers."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from pipeline.jobs_boards import SOURCE_LABELS, fetch_all_boards, save_snapshot

ROOT = Path(__file__).resolve().parents[2]
JOBS_DIR = ROOT / "data" / "jobs"
JOBS_PATH = JOBS_DIR / "jobs_snapshot.json"
LEGACY_JOBS_PATH = JOBS_DIR / "muse_jobs.json"
META_PATH = JOBS_DIR / "ingest_meta.json"

VALID_CAREERS = {
    "data-engineer",
    "cloud-engineer",
    "backend-engineer",
    "ml-engineer",
}

_LOCK = threading.Lock()
_CACHE: tuple[tuple[dict[str, Any], ...], dict[str, Any]] | None = None


def _read_disk() -> tuple[tuple[dict[str, Any], ...], dict[str, Any]]:
    path = JOBS_PATH if JOBS_PATH.exists() else LEGACY_JOBS_PATH
    if not path.exists():
        return tuple(), {
            "source": "Public job board APIs",
            "sources": [],
            "jobCount": 0,
            "attribution": "No local job snapshot yet. Click Refresh boards or run python -m pipeline.jobs_boards.",
        }
    jobs = json.loads(path.read_text(encoding="utf-8"))
    for job in jobs:
        src = job.get("source") or "themuse"
        job.setdefault("source", src)
        job.setdefault("sourceLabel", SOURCE_LABELS.get(src, src))
    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    return tuple(jobs), meta


def _load() -> tuple[tuple[dict[str, Any], ...], dict[str, Any]]:
    global _CACHE
    with _LOCK:
        if _CACHE is None:
            _CACHE = _read_disk()
        return _CACHE


def reload_jobs() -> None:
    global _CACHE
    with _LOCK:
        _CACHE = None


def refresh_jobs() -> dict[str, Any]:
    """Pull fresh listings from all free public boards and update cache + snapshot."""
    global _CACHE
    jobs, meta = fetch_all_boards()
    if not jobs:
        # Keep existing snapshot if every external API was unreachable.
        existing_jobs, existing_meta = _load()
        return {
            "refreshed": False,
            "jobCount": len(existing_jobs),
            "meta": existing_meta,
            "message": "Could not reach external job boards just now; kept existing listings.",
        }
    try:
        save_snapshot(jobs, meta)
    except Exception:
        # Container filesystem issues should never break an in-memory refresh.
        pass
    with _LOCK:
        _CACHE = (tuple(jobs), meta)
    return {
        "refreshed": True,
        "jobCount": len(jobs),
        "careerCounts": meta.get("careerCounts") or {},
        "sourceCounts": meta.get("sourceCounts") or {},
        "meta": meta,
    }


def _is_us_or_remote(job: dict[str, Any]) -> bool:
    locs = " ".join(job.get("locations") or []).lower()
    if not locs:
        return True
    return any(tok in locs for tok in ("united states", "us", "usa", "remote", "worldwide", "anywhere", "north america"))


def list_jobs(
    *,
    career: str | None = None,
    source: str | None = None,
    q: str | None = None,
    limit: int = 60,
) -> dict[str, Any]:
    jobs, meta = _load()
    career_id = career if career in VALID_CAREERS else None
    source_id = source if source in SOURCE_LABELS else None
    needle = (q or "").strip().lower()

    # Counts across the snapshot (careerCounts respect active source; sourceCounts respect active career).
    career_counts: dict[str, int] = {cid: 0 for cid in VALID_CAREERS}
    source_counts: dict[str, int] = {}
    for job in jobs:
        jsrc = job.get("source") or "themuse"
        jcareers = job.get("careerIds") or []
        if not source_id or jsrc == source_id:
            for cid in jcareers:
                if cid in career_counts:
                    career_counts[cid] += 1
        if not career_id or career_id in jcareers:
            source_counts[jsrc] = source_counts.get(jsrc, 0) + 1

    matched: list[dict[str, Any]] = []
    for job in jobs:
        if career_id and career_id not in (job.get("careerIds") or []):
            continue
        if source_id and (job.get("source") or "themuse") != source_id:
            continue
        if needle:
            hay = " ".join(
                [
                    str(job.get("title") or ""),
                    str(job.get("company") or ""),
                    str(job.get("sourceLabel") or ""),
                    " ".join(job.get("locations") or []),
                    str(job.get("snippet") or ""),
                ]
            ).lower()
            if needle not in hay:
                continue
        matched.append(job)

    # Show US / Remote openings first, newest first within each group.
    matched.sort(
        key=lambda j: (
            1 if _is_us_or_remote(j) else 0,
            str(j.get("publicationDate") or ""),
        ),
        reverse=True,
    )

    capped = matched[: max(1, min(limit, 200))]
    sources_list = [
        {
            "id": sid,
            "label": SOURCE_LABELS[sid],
            "count": source_counts.get(sid, 0),
        }
        for sid in SOURCE_LABELS
        if source_counts.get(sid, 0) > 0
    ]
    return {
        "count": len(capped),
        "totalMatched": len(matched),
        "totalInSnapshot": len(jobs),
        "careerCounts": career_counts,
        "sourceCounts": source_counts,
        "sources": sources_list,
        "career": career_id,
        "source": source_id,
        "q": q or None,
        "jobs": capped,
        "meta": {
            "source": meta.get("source"),
            "sources": meta.get("sources") or sources_list,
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
