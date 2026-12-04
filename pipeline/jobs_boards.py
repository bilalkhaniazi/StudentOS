"""Fetch a unified snapshot of public jobs from multiple free, no-key job board APIs.

Sources (all free public JSON endpoints):
- Himalayas (https://himalayas.app/jobs/api/search)
- Jobicy (https://jobicy.com/api/v2/remote-jobs)
- Remotive (https://remotive.com/api/remote-jobs)
- RemoteOK (https://remoteok.com/api)
- Working Nomads (https://www.workingnomads.com/api/exposed_jobs/)
- Arbeitnow (https://www.arbeitnow.com/api/job-board-api)
- The Muse (https://www.themuse.com/api/public/jobs, when available)

StudentOS is not a job board - store title, company, location, snippet, and
outbound source URL only. Students apply on the originating board.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.jobs_muse import CAREER_PRIORITY, TITLE_PATTERNS, map_careers

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "jobs"
OUT_JOBS = OUT_DIR / "jobs_snapshot.json"
OUT_META = OUT_DIR / "ingest_meta.json"

USER_AGENT = "StudentOS-jobs-ingest/0.2 (academic prototype; public job board aggregator)"

SOURCE_LABELS: dict[str, str] = {
    "himalayas": "Himalayas",
    "jobicy": "Jobicy",
    "remotive": "Remotive",
    "remoteok": "RemoteOK",
    "workingnomads": "Working Nomads",
    "arbeitnow": "Arbeitnow",
    "themuse": "The Muse",
}

EXTRA_TITLE_PATTERNS: dict[str, list[str]] = {
    "data-engineer": [
        r"\bdata\s+architect\b",
        r"\bbig\s+data\b",
        r"\bdata\s+warehouse\b",
        r"\bdata\s+pipeline\b",
        r"\bdata\s+ops\b",
        r"\bdataops\b",
        r"\bdbt\b",
        r"\bdatabase\s+engineer\b",
        r"\bsql\s+developer\b",
        r"\bdata\s+developer\b",
    ],
    "cloud-engineer": [
        r"\bcloud\s+infrastructure\b",
        r"\bcloud\s+security\b",
        r"\bcloud\s+platform\b",
        r"\baws\s+engineer\b",
        r"\bazure\s+engineer\b",
        r"\bgcp\s+engineer\b",
        r"\bkubernetes\b",
        r"\bdevsecops\b",
        r"\bnetwork\s+engineer\b",
        r"\bsystems\s+engineer\b",
    ],
    "backend-engineer": [
        r"\bpython\s+(developer|engineer)\b",
        r"\bjava\s+(developer|engineer)\b",
        r"\bgolang\s+(developer|engineer)\b",
        r"\bgo\s+(developer|engineer)\b",
        r"\bnode\.?js\s+(developer|engineer)\b",
        r"\bruby\s+(developer|engineer)\b",
        r"\brust\s+(developer|engineer)\b",
        r"\b\.net\s+(developer|engineer)\b",
        r"\bc#\s+(developer|engineer)\b",
        r"\bphp\s+(developer|engineer)\b",
        r"\bweb\s+developer\b",
        r"\bdistributed\s+systems\s+engineer\b",
        r"\bstaff\s+engineer\b",
        r"\bprincipal\s+engineer\b",
    ],
    "ml-engineer": [
        r"\bai\s*/\s*ml\b",
        r"\bml\s*/\s*ai\b",
        r"\bgenerative\s+ai\b",
        r"\bgen\s*ai\b",
        r"\bnlp\s+engineer\b",
        r"\bcomputer\s+vision\b",
        r"\bresearch\s+engineer\b",
        r"\bresearch\s+scientist\b",
        r"\bapplied\s+scientist\b",
        r"\bai\s+research\b",
        r"\bai\s+developer\b",
    ],
}


def clean_html_text(text: str | None, max_len: int = 420) -> str:
    raw = html_lib.unescape(text or "")
    cleaned = re.sub(r"<[^>]+>", " ", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def map_job_careers(title: str, tags: list[str] | None = None) -> list[str]:
    """Map a job title (and optional board tags as tie-breaker) to locked career IDs."""
    base = map_careers(title, "")
    if base:
        return base
    title_l = title.lower()
    for cid in CAREER_PRIORITY:
        pats = EXTRA_TITLE_PATTERNS.get(cid, [])
        if any(re.search(p, title_l, re.I) for p in pats):
            return [cid]
    if tags and re.search(r"\b(engineer|developer|scientist|architect|analyst)\b", title_l):
        tag_str = " ".join(str(t).lower() for t in tags)
        for cid in CAREER_PRIORITY:
            pats = TITLE_PATTERNS.get(cid, [])
            if any(re.search(p, tag_str, re.I) for p in pats):
                return [cid]
    return []


def _iso_from_epoch(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    try:
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc).replace(microsecond=0).isoformat()
    except Exception:
        return None


def _get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _build_record(
    *,
    source: str,
    raw_id: str,
    title: str,
    company: str,
    locations: list[str],
    categories: list[str],
    levels: list[str],
    pub_date: str | None,
    source_url: str,
    snippet: str,
    tags: list[str] | None = None,
) -> dict[str, Any] | None:
    clean_title = clean_html_text(title, max_len=180)
    if not clean_title or not source_url:
        return None
    careers = map_job_careers(clean_title, tags=tags)
    if not careers:
        return None
    return {
        "id": f"{source}:{raw_id}",
        "title": clean_title,
        "company": clean_html_text(company, max_len=120) or "Unknown company",
        "locations": [clean_html_text(loc, max_len=80) for loc in locations if loc][:4],
        "categories": [clean_html_text(cat, max_len=60) for cat in categories if cat][:4],
        "levels": [clean_html_text(lvl, max_len=50) for lvl in levels if lvl][:3],
        "publicationDate": pub_date,
        "sourceUrl": source_url,
        "snippet": clean_html_text(snippet, max_len=420),
        "careerIds": careers,
        "source": source,
        "sourceLabel": SOURCE_LABELS.get(source, source),
    }


def _himalayas_row(row: dict[str, Any]) -> dict[str, Any] | None:
    guid = str(row.get("guid") or row.get("applicationLink") or "")
    if not guid:
        return None
    raw_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", guid.rstrip("/").split("/")[-1])[:64] or str(abs(hash(guid)))
    locs = row.get("locationRestrictions") or []
    if not locs:
        locs = ["Remote"]
    levels = row.get("seniority") or []
    if not levels and row.get("employmentType"):
        levels = [row["employmentType"]]
    cats = row.get("categories") or row.get("parentCategories") or []
    return _build_record(
        source="himalayas",
        raw_id=raw_id,
        title=row.get("title") or "",
        company=row.get("companyName") or "",
        locations=[str(x) for x in locs],
        categories=[str(x) for x in cats],
        levels=[str(x) for x in levels],
        pub_date=_iso_from_epoch(row.get("pubDate")),
        source_url=row.get("applicationLink") or guid,
        snippet=row.get("excerpt") or row.get("description") or "",
        tags=[str(x) for x in cats],
    )


def fetch_himalayas(search_pages: int = 2) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    queries = (
        "data engineer",
        "cloud engineer",
        "devops engineer",
        "backend engineer",
        "machine learning engineer",
        "data scientist",
    )
    for query in queries:
        for page in range(1, search_pages + 1):
            qs = urllib.parse.urlencode({"q": query, "page": page})
            try:
                data = _get_json(f"https://himalayas.app/jobs/api/search?{qs}", timeout=20)
            except Exception:
                break
            jobs = data.get("jobs") or []
            if not jobs:
                break
            for row in jobs:
                rec = _himalayas_row(row)
                if rec:
                    out.append(rec)
            time.sleep(0.15)
    return out


def fetch_remotive() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    queries = [
        {"category": "software-development", "limit": 80},
        {"category": "data", "limit": 80},
        {"category": "artificial-intelligence", "limit": 80},
        {"search": "data engineer", "limit": 40},
        {"search": "cloud engineer", "limit": 40},
        {"search": "machine learning", "limit": 40},
    ]
    for params in queries:
        qs = urllib.parse.urlencode(params)
        try:
            data = _get_json(f"https://remotive.com/api/remote-jobs?{qs}", timeout=20)
        except Exception:
            continue
        for row in data.get("jobs") or []:
            jid = str(row.get("id") or "")
            if not jid:
                continue
            loc = row.get("candidate_required_location") or "Remote"
            jtype = (row.get("job_type") or "").replace("_", " ").title()
            tags = [str(t) for t in (row.get("tags") or [])]
            rec = _build_record(
                source="remotive",
                raw_id=jid,
                title=row.get("title") or "",
                company=row.get("company_name") or "",
                locations=[loc],
                categories=[row.get("category") or "Engineering"],
                levels=[jtype] if jtype else [],
                pub_date=row.get("publication_date"),
                source_url=row.get("url") or "",
                snippet=row.get("description") or "",
                tags=tags,
            )
            if rec:
                out.append(rec)
        time.sleep(0.15)
    return out


def fetch_jobicy() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    urls = [
        "https://jobicy.com/api/v2/remote-jobs?count=50&industry=engineering",
        "https://jobicy.com/api/v2/remote-jobs?count=50&industry=data-science",
        "https://jobicy.com/api/v2/remote-jobs?count=50&industry=dev",
        "https://jobicy.com/api/v2/remote-jobs?count=50",
    ]
    for url in urls:
        try:
            data = _get_json(url, timeout=20)
        except Exception:
            continue
        for row in data.get("jobs") or []:
            jid = str(row.get("id") or "")
            if not jid:
                continue
            geo = row.get("jobGeo") or "Remote"
            lvl = row.get("jobLevel") or ""
            industries = row.get("jobIndustry") or []
            if isinstance(industries, str):
                industries = [industries]
            rec = _build_record(
                source="jobicy",
                raw_id=jid,
                title=row.get("jobTitle") or "",
                company=row.get("companyName") or "",
                locations=[geo],
                categories=[str(i) for i in industries],
                levels=[lvl] if lvl and lvl.lower() != "any" else [],
                pub_date=row.get("pubDate"),
                source_url=row.get("url") or "",
                snippet=row.get("jobExcerpt") or row.get("jobDescription") or "",
                tags=[str(i) for i in industries],
            )
            if rec:
                out.append(rec)
        time.sleep(0.15)
    return out


def fetch_remoteok() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    data = _get_json("https://remoteok.com/api", timeout=20)
    if not isinstance(data, list):
        return out
    for row in data:
        if not isinstance(row, dict) or not row.get("position"):
            continue
        jid = str(row.get("id") or row.get("slug") or "")
        if not jid:
            continue
        loc = row.get("location") or "Remote"
        tags = [str(t) for t in (row.get("tags") or [])]
        url = row.get("url") or row.get("apply_url") or ""
        if url.startswith("/"):
            url = f"https://remoteok.com{url}"
        rec = _build_record(
            source="remoteok",
            raw_id=jid,
            title=row.get("position") or "",
            company=row.get("company") or "",
            locations=[loc],
            categories=tags[:3],
            levels=["Remote"],
            pub_date=row.get("date"),
            source_url=url,
            snippet=row.get("description") or "",
            tags=tags,
        )
        if rec:
            out.append(rec)
    return out


def fetch_workingnomads() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    data = _get_json("https://www.workingnomads.com/api/exposed_jobs/", timeout=20)
    if not isinstance(data, list):
        return out
    for idx, row in enumerate(data):
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "")
        if not url:
            continue
        raw_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", url.rstrip("/").split("/")[-1])[:64] or str(idx)
        tags_raw = row.get("tags") or ""
        tags = [t.strip() for t in str(tags_raw).split(",") if t.strip()]
        loc = row.get("location") or "Remote"
        cat = row.get("category_name") or "Development"
        rec = _build_record(
            source="workingnomads",
            raw_id=raw_id,
            title=row.get("title") or "",
            company=row.get("company_name") or "",
            locations=[loc],
            categories=[cat],
            levels=["Remote"],
            pub_date=row.get("pub_date"),
            source_url=url,
            snippet=row.get("description") or "",
            tags=tags,
        )
        if rec:
            out.append(rec)
    return out


def fetch_arbeitnow(max_pages: int = 2) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        data = _get_json(f"https://www.arbeitnow.com/api/job-board-api?page={page}", timeout=20)
        rows = data.get("data") or []
        if not rows:
            break
        for row in rows:
            slug = str(row.get("slug") or "")
            if not slug:
                continue
            loc = row.get("location") or ("Remote" if row.get("remote") else "")
            locs = [loc] if loc else []
            if row.get("remote") and "remote" not in loc.lower():
                locs.append("Remote")
            tags = [str(t) for t in (row.get("tags") or [])]
            jtypes = [str(t) for t in (row.get("job_types") or [])]
            rec = _build_record(
                source="arbeitnow",
                raw_id=slug[:64],
                title=row.get("title") or "",
                company=row.get("company_name") or "",
                locations=locs or ["Remote"],
                categories=tags[:3],
                levels=jtypes[:2],
                pub_date=_iso_from_epoch(row.get("created_at")),
                source_url=row.get("url") or "",
                snippet=row.get("description") or "",
                tags=tags,
            )
            if rec:
                out.append(rec)
        time.sleep(0.15)
    return out


def fetch_themuse(max_pages: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    base = "https://www.themuse.com/api/public/jobs"
    for category in ("Software Engineering", "Data Science"):
        for page in range(max_pages):
            qs = urllib.parse.urlencode(
                {"page": page, "descending": "true", "category": category}
            )
            data = _get_json(f"{base}?{qs}", timeout=15)
            results = data.get("results") or []
            if not results:
                break
            for row in results:
                jid = str(row.get("id") or "")
                if not jid:
                    continue
                rec = _build_record(
                    source="themuse",
                    raw_id=jid,
                    title=row.get("name") or "",
                    company=(row.get("company") or {}).get("name") or "",
                    locations=[l.get("name") for l in (row.get("locations") or []) if l.get("name")],
                    categories=[c.get("name") for c in (row.get("categories") or []) if c.get("name")],
                    levels=[l.get("name") for l in (row.get("levels") or []) if l.get("name")],
                    pub_date=row.get("publication_date"),
                    source_url=((row.get("refs") or {}).get("landing_page"))
                    or f"https://www.themuse.com/jobs/{jid}",
                    snippet=row.get("contents") or "",
                )
                if rec:
                    out.append(rec)
            page_count = int(data.get("page_count") or 0)
            if page + 1 >= page_count:
                break
            time.sleep(0.15)
    return out


def fetch_all_boards(
    *,
    himalayas_pages: int = 2,
    arbeitnow_pages: int = 2,
    muse_pages: int = 4,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch from every free public job board, isolating per-board errors."""
    fetchers = [
        ("himalayas", lambda: fetch_himalayas(search_pages=himalayas_pages)),
        ("jobicy", fetch_jobicy),
        ("remotive", fetch_remotive),
        ("remoteok", fetch_remoteok),
        ("workingnomads", fetch_workingnomads),
        ("arbeitnow", lambda: fetch_arbeitnow(max_pages=arbeitnow_pages)),
        ("themuse", lambda: fetch_themuse(max_pages=muse_pages)),
    ]

    by_key: dict[str, dict[str, Any]] = {}
    board_status: dict[str, dict[str, Any]] = {}
    for source_id, fn in fetchers:
        try:
            items = fn()
            added = 0
            for item in items:
                dedupe_key = (
                    item["title"].lower().strip()
                    + "|"
                    + item["company"].lower().strip()
                )
                if dedupe_key in by_key:
                    continue
                by_key[dedupe_key] = item
                added += 1
            board_status[source_id] = {
                "label": SOURCE_LABELS[source_id],
                "ok": True,
                "fetched": len(items),
                "kept": added,
            }
        except Exception as exc:
            board_status[source_id] = {
                "label": SOURCE_LABELS[source_id],
                "ok": False,
                "error": str(exc)[:180],
                "kept": 0,
            }

    jobs = list(by_key.values())
    jobs.sort(key=lambda j: str(j.get("publicationDate") or ""), reverse=True)

    career_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    for job in jobs:
        source_counts[job.get("source") or "unknown"] += 1
        for cid in job.get("careerIds") or []:
            career_counts[cid] += 1

    active_sources = [
        {
            "id": sid,
            "label": SOURCE_LABELS[sid],
            "count": source_counts.get(sid, 0),
            "ok": bool(board_status.get(sid, {}).get("ok")),
        }
        for sid in SOURCE_LABELS
        if source_counts.get(sid, 0) > 0
    ]
    active_names = [s["label"] for s in active_sources]
    meta = {
        "source": ", ".join(active_names) if active_names else "Public job board APIs",
        "sources": active_sources,
        "attribution": (
            "Public openings from free job board APIs ("
            + (", ".join(active_names) or "Himalayas, Jobicy, Remotive, RemoteOK, Working Nomads, Arbeitnow")
            + "). StudentOS is not a job board - open a listing on its original board to apply."
        ),
        "fetchedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "jobCount": len(jobs),
        "careerCounts": dict(career_counts),
        "sourceCounts": dict(source_counts),
        "boardStatus": board_status,
    }
    return jobs, meta


def save_snapshot(jobs: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JOBS.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
    OUT_META.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--himalayas-pages", type=int, default=2)
    parser.add_argument("--arbeitnow-pages", type=int, default=2)
    parser.add_argument("--muse-pages", type=int, default=4)
    args = parser.parse_args()
    jobs, meta = fetch_all_boards(
        himalayas_pages=args.himalayas_pages,
        arbeitnow_pages=args.arbeitnow_pages,
        muse_pages=args.muse_pages,
    )
    save_snapshot(jobs, meta)
    print(f"Wrote {len(jobs)} jobs -> {OUT_JOBS}")
    print("Career counts:", meta.get("careerCounts"))
    print("Source counts:", meta.get("sourceCounts"))
    for sid, st in (meta.get("boardStatus") or {}).items():
        print(f"  {sid}: ok={st.get('ok')} kept={st.get('kept')} err={st.get('error')}")


if __name__ == "__main__":
    main()
