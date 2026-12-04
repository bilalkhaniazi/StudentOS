"""Grounded StudentOS AI advisor: student context pack, free LLM adapter, and rule fallback.

Uses GEMINI_API_KEY or GROQ_API_KEY when configured in the environment.
Always falls back to a deterministic grounded advisor built from the student's
profile, GVSU catalog, career Match % engine, and multi-board job snapshot.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import requests

from api.app.career_path import (
    CAREER_MATRICES,
    build_career_path_payload,
    capstone_plan,
    course_on_program,
    degree_pace,
    evidence_summary,
    program_course_codes,
    resolve_program_id,
)
from api.app.jobs import list_jobs

DISCLAIMER = (
    "Advising aid built from your StudentOS profile and the public GVSU catalog. "
    "Not official GVSU advising, SIS, or job placement."
)

COURSE_CODE_RE = re.compile(r"\b(CIS|SE|AI|CYB|HCC|MTH|STA|WRT|COM)\s*-?\s*(\d{3})\b", re.I)

CAREER_LABELS = {
    "data-engineer": "Data Engineer",
    "cloud-engineer": "Cloud Engineer",
    "backend-engineer": "Backend Engineer",
    "ml-engineer": "ML Engineer",
}

PROGRAM_LABELS = {
    "applied-cs-ms": "Applied Computer Science M.S.",
    "cs-bs": "Computer Science B.S.",
}


def active_provider() -> tuple[str, str]:
    """Return (provider_id, human_label) for the configured chat backend."""
    if (os.environ.get("GEMINI_API_KEY") or "").strip():
        return "gemini", "Gemini AI"
    if (os.environ.get("GROQ_API_KEY") or "").strip():
        return "groq", "Groq AI"
    return "grounded", "Built-in Advisor"


def _course_href(code: str) -> str:
    return f"/courses/{code.replace(' ', '-')}"


def _extract_course_codes(text: str | None) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for subj, num in COURSE_CODE_RE.findall(text):
        code = f"{subj.upper()} {num}"
        if code not in seen:
            seen.add(code)
            found.append(code)
    return found


def _next_semester_candidates(
    profile: dict[str, Any],
    program_id: str | None,
    programs: list[dict[str, Any]],
    catalog: list[dict[str, Any]],
    focus_career: str | None,
) -> dict[str, Any]:
    if not program_id:
        return {"eligible": [], "blocked": [], "capstone": None, "pace": None}

    program = next((p for p in programs if p.get("id") == program_id), None)
    on_degree = program_course_codes(program)
    catalog_by_code = {c["code"]: c for c in catalog if c.get("code")}

    completed = {
        c.get("code")
        for c in profile.get("courses") or []
        if c.get("status") == "completed" and c.get("code")
    }
    in_progress = {
        c.get("code")
        for c in profile.get("courses") or []
        if c.get("status") == "in_progress" and c.get("code")
    }
    taken = completed | in_progress
    met_prereq_pool = completed | in_progress

    pace = degree_pace(profile, program_id)
    capstone = capstone_plan(profile, program_id, pace)
    thesis_done = sum(
        1
        for c in profile.get("courses") or []
        if c.get("code") == "CIS 695" and c.get("status") == "completed"
    )

    linked = set((CAREER_MATRICES.get(focus_career or "") or {}).get("linkedCourses") or [])
    program_section_by_code: dict[str, str] = {}
    if program:
        for row in program.get("courses") or []:
            code = row.get("code")
            if code and code not in program_section_by_code:
                program_section_by_code[code] = str(row.get("section") or "")

    # Track which M.S. core areas are still open so we prioritize them.
    open_core_codes: set[str] = set()
    if program_id == "applied-cs-ms" and program:
        by_section: dict[str, list[str]] = {}
        for row in program.get("courses") or []:
            sec = str(row.get("section") or "")
            if sec.startswith("core-") and row.get("code"):
                by_section.setdefault(sec, []).append(row["code"])
        started_areas = sum(1 for codes in by_section.values() if any(c in taken for c in codes))
        if started_areas < 3:
            for codes in by_section.values():
                if not any(c in taken for c in codes):
                    open_core_codes.update(codes)

    ordered_codes: list[tuple[str, str, int]] = []
    seen: set[str] = set()

    def push(code: str, why: str, priority: int) -> None:
        if code in seen:
            return
        if code in taken and not (code == "CIS 695" and thesis_done == 1):
            return
        if not course_on_program(code, program_id, on_degree, catalog_by_code):
            return
        seen.add(code)
        ordered_codes.append((code, why, priority))

    # 1. Capstone when due inside the preferred degree pace.
    for code, why in capstone.get("courses") or []:
        push(code, why, 100)

    # 2. Courses that satisfy BOTH an open core/required slot AND the target career.
    for code in sorted(on_degree):
        sec = program_section_by_code.get(code, "")
        is_core_or_req = code in open_core_codes or sec == "required"
        if is_core_or_req and code in linked:
            push(code, "Fills an open degree requirement and advances your target career", 90)

    # 3. Remaining open career-linked courses on this degree.
    for code in (CAREER_MATRICES.get(focus_career or "") or {}).get("linkedCourses") or []:
        push(code, "On your degree and directly advances your target career", 80)

    # 4. Remaining open core/required courses on this degree.
    for code in sorted(on_degree):
        sec = program_section_by_code.get(code, "")
        if code in open_core_codes:
            push(code, "Fills an open Applied CS M.S. core area", 70)
        elif sec == "required":
            push(code, "Required Computer Science B.S. course", 70)

    eligible: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for code, why, priority in sorted(ordered_codes, key=lambda x: -x[2]):
        cat = catalog_by_code.get(code) or {}
        prereqs = [p for p in (cat.get("prerequisite_codes") or []) if p]
        missing_prereqs = [p for p in prereqs if p not in met_prereq_pool]
        entry = {
            "code": code,
            "title": cat.get("title") or code,
            "credits": cat.get("credits_min") or 3.0,
            "why": why,
            "prerequisiteCodes": prereqs,
            "missingPrereqs": missing_prereqs,
            "href": _course_href(code),
        }
        if missing_prereqs:
            blocked.append(entry)
        else:
            eligible.append(entry)

    # Pack one next-semester suggestion list inside the GVSU term credit pace.
    term_cap = float(pace["creditsPerTerm"])
    if profile.get("remainingCredits") is not None:
        try:
            rem = float(profile["remainingCredits"])
            if rem > 0:
                term_cap = min(term_cap, rem)
        except (TypeError, ValueError):
            pass

    packed: list[dict[str, Any]] = []
    used = 0.0
    for item in eligible:
        cr = float(item.get("credits") or 3.0)
        if packed and used + cr > term_cap:
            continue
        packed.append(item)
        used += cr
        if len(packed) >= 5:
            break

    return {
        "termCreditCap": term_cap,
        "packed": packed,
        "eligible": eligible[:8],
        "blocked": blocked[:4],
        "capstone": capstone,
        "pace": pace,
    }


def build_student_context(
    profile: dict[str, Any],
    careers: list[dict[str, Any]],
    programs: list[dict[str, Any]],
    catalog: list[dict[str, Any]],
    *,
    current_path: str | None = None,
) -> dict[str, Any]:
    summary = evidence_summary(profile)
    program_id = resolve_program_id(profile, programs)
    career_payload = build_career_path_payload(
        profile,
        careers,
        programs,
        catalog,
        include_projects=False,
    )
    rankings = career_payload.get("rankings") or []
    target_career = profile.get("targetCareer")
    recommended_career = career_payload.get("recommendedCareerId")
    focus_career = target_career or recommended_career or (
        rankings[0]["careerId"] if rankings else "data-engineer"
    )
    focus_ranking = next((r for r in rankings if r.get("careerId") == focus_career), None)
    missing_skills = [
        s["label"]
        for s in (focus_ranking or {}).get("skills") or []
        if s.get("gap") in {"missing", "weak"}
    ]

    next_term = _next_semester_candidates(
        profile,
        program_id,
        programs,
        catalog,
        focus_career,
    )
    jobs_res = list_jobs(career=focus_career, limit=5)

    # Check if student is currently viewing a specific course page (/courses/CIS-660).
    current_course = None
    catalog_by_code = {c["code"]: c for c in catalog if c.get("code")}
    if current_path and current_path.startswith("/courses/"):
        slug = current_path.removeprefix("/courses/").split("?")[0]
        codes = _extract_course_codes(slug.replace("-", " "))
        if codes and codes[0] in catalog_by_code:
            current_course = catalog_by_code[codes[0]]

    return {
        "displayName": profile.get("displayName") or "Student",
        "currentPath": current_path or "/",
        "currentCourse": current_course,
        "evidence": summary,
        "programId": program_id,
        "programLabel": PROGRAM_LABELS.get(program_id or "", "Not set yet"),
        "degreeLine": profile.get("degreeLine"),
        "majors": profile.get("majors") or ([profile["major"]] if profile.get("major") else []),
        "badges": [b.get("name") for b in (profile.get("badges") or []) if b.get("name")],
        "targetCareer": target_career,
        "recommendedCareer": recommended_career,
        "focusCareer": focus_career,
        "focusCareerLabel": CAREER_LABELS.get(focus_career or "", focus_career or ""),
        "rankings": [
            {
                "careerId": r["careerId"],
                "label": r.get("label") or CAREER_LABELS.get(r["careerId"], r["careerId"]),
                "match": r.get("match", 0),
                "recommended": bool(r.get("recommended")),
                "reason": r.get("reason"),
                "factors": r.get("factors"),
            }
            for r in rankings
        ],
        "missingSkills": missing_skills[:6],
        "pathBuckets": (career_payload.get("path") or {}).get("buckets") or [],
        "nextTerm": next_term,
        "jobs": [
            {
                "id": j.get("id"),
                "title": j.get("title"),
                "company": j.get("company"),
                "locations": j.get("locations") or [],
                "sourceLabel": j.get("sourceLabel") or j.get("source") or "Job board",
                "sourceUrl": j.get("sourceUrl"),
            }
            for j in (jobs_res.get("jobs") or [])[:5]
        ],
        "jobsTotalForFocus": jobs_res.get("totalMatched") or jobs_res.get("count") or 0,
        "jobsTotalAll": jobs_res.get("totalInSnapshot") or 0,
        "catalogByCode": catalog_by_code,
        "completedCodes": {
            c.get("code")
            for c in profile.get("courses") or []
            if c.get("status") == "completed" and c.get("code")
        },
        "inProgressCodes": {
            c.get("code")
            for c in profile.get("courses") or []
            if c.get("status") == "in_progress" and c.get("code")
        },
        "warnings": career_payload.get("warnings") or [],
    }


def starter_prompts(context: dict[str, Any]) -> list[str]:
    path = context.get("currentPath") or "/"
    ev = context.get("evidence") or {}
    if not ev.get("transcriptPresent"):
        return [
            "I'm stuck here — how do I get started?",
            "How do I export my Banner advising transcript?",
            "Show me job openings across the four career paths",
        ]
    if path.startswith("/courses/") and context.get("currentCourse"):
        code = context["currentCourse"]["code"]
        return [
            f"Should I take {code} next semester?",
            f"Do I meet the prerequisites for {code}?",
            "What courses should I take next semester?",
        ]
    if path.startswith("/jobs"):
        return [
            "Which jobs fit my current career path best?",
            "What skills am I missing for these jobs?",
            "What courses should I take next semester?",
        ]
    if path.startswith("/career"):
        return [
            "Which career fits me best and why?",
            "Should I do a Thesis or Master's Project?",
            "What courses should I take next semester?",
            "Show me jobs for my top career",
        ]
    if path.startswith("/pathways"):
        return [
            "What requirements do I still have left?",
            "What courses should I take next semester?",
            "Should I do a Thesis or Master's Project?",
        ]
    return [
        "I'm stuck here — what should I do next?",
        "What courses should I take next semester?",
        "Which career fits me best?",
        "Show me jobs for my path",
    ]


def _detect_intent(message: str, context: dict[str, Any]) -> str:
    msg = (message or "").lower()
    if _extract_course_codes(message) and not any(
        k in msg for k in ("next semester", "next term", "schedule", "courses should i take")
    ):
        return "course_lookup"
    if any(k in msg for k in ("stuck", "help", "what do i do", "how do i", "get started", "where do i", "banner", "transcript", "resume")):
        if "banner" in msg or "transcript" in msg or "upload" in msg:
            return "stuck_setup"
        if any(k in msg for k in ("stuck", "what do i do", "get started", "where do i", "what should i do next")):
            return "stuck"
    if any(k in msg for k in ("thesis", "master's project", "masters project", "capstone", "cis 693", "cis 695", "cis 467")):
        return "capstone"
    if any(k in msg for k in ("next semester", "next term", "what course", "which course", "courses should i", "schedule", "register", "take next", "what class")):
        return "next_semester"
    if any(k in msg for k in ("job", "jobs", "internship", "apply", "opening", "hiring", "board")):
        return "jobs"
    if any(k in msg for k in ("career", "match", "fit", "survey", "data engineer", "cloud engineer", "backend", "ml engineer", "skill gap", "skills")):
        return "career"
    if any(k in msg for k in ("badge", "pathway", "degree", "credit", "remaining", "requirement", "graduate", "core")):
        return "degree"
    if any(k in msg for k in ("project", "portfolio", "github")):
        return "projects"
    if context.get("currentCourse") and any(k in msg for k in ("this course", "prereq", "take this", "about this")):
        return "course_lookup"
    return "general"


def _links_and_actions_for(
    intent: str,
    message: str,
    context: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    links: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    seen_hrefs: set[str] = set()

    def add_link(label: str, href: str, external: bool = False) -> None:
        if not href or href in seen_hrefs:
            return
        seen_hrefs.add(href)
        links.append({"label": label, "href": href, "external": external})

    ev = context["evidence"]
    program_id = context["programId"]
    focus = context["focusCareer"]
    focus_label = context["focusCareerLabel"]

    if not ev.get("transcriptPresent"):
        add_link("Upload transcript on Profile", "/profile")
    elif not program_id:
        add_link("Pick your program on Profile", "/profile")
        actions.append(
            {
                "id": "set-program:applied-cs-ms",
                "type": "set_program",
                "label": "Set program to Applied CS M.S.",
                "payload": {"programId": "applied-cs-ms"},
            }
        )
        actions.append(
            {
                "id": "set-program:cs-bs",
                "type": "set_program",
                "label": "Set program to Computer Science B.S.",
                "payload": {"programId": "cs-bs"},
            }
        )

    mentioned_codes = _extract_course_codes(message)
    if not mentioned_codes and context.get("currentCourse"):
        mentioned_codes = [context["currentCourse"]["code"]]
    for code in mentioned_codes[:3]:
        if code in context["catalogByCode"]:
            title = context["catalogByCode"][code].get("title") or code
            add_link(f"{code} · {title}", _course_href(code))

    if intent in {"next_semester", "capstone", "degree", "general"}:
        for item in (context["nextTerm"].get("packed") or [])[:4]:
            add_link(f"{item['code']} · {item['title']}", item["href"])
        add_link("View degree Pathways", "/pathways")

    if intent in {"career", "general", "stuck", "projects"}:
        add_link("Open Career survey & path", "/career")
        rankings = context.get("rankings") or []
        top_id = rankings[0]["careerId"] if rankings else None
        top_label = rankings[0]["label"] if rankings else None
        if top_id and top_id != context.get("targetCareer"):
            actions.append(
                {
                    "id": f"set-career:{top_id}",
                    "type": "set_career",
                    "label": f"Set {top_label} as target career",
                    "payload": {"targetCareer": top_id},
                }
            )
        # If the user explicitly asked about another career, offer a confirmable button for it too.
        msg_l = (message or "").lower()
        for cid, label in CAREER_LABELS.items():
            short = label.lower().split()[0]
            if (label.lower() in msg_l or f"{short} engineer" in msg_l) and cid != context.get("targetCareer"):
                if not any(a["id"] == f"set-career:{cid}" for a in actions):
                    actions.append(
                        {
                            "id": f"set-career:{cid}",
                            "type": "set_career",
                            "label": f"Set {label} as target career",
                            "payload": {"targetCareer": cid},
                        }
                    )

    if intent in {"jobs", "career", "general"}:
        if focus:
            add_link(f"Browse {focus_label} jobs", f"/jobs?career={focus}")
        for job in (context.get("jobs") or [])[:3]:
            if job.get("sourceUrl"):
                add_link(
                    f"{job['title']} @ {job['company']} ({job['sourceLabel']})",
                    job["sourceUrl"],
                    external=True,
                )

    if intent in {"stuck", "stuck_setup"}:
        add_link("Open Profile", "/profile")
        if ev.get("transcriptPresent"):
            add_link("Open Career", "/career")
            add_link("Open Jobs", "/jobs")

    return links[:6], actions[:3]


def _grounded_reply(message: str, context: dict[str, Any], intent: str) -> str:
    ev = context["evidence"]
    name = context["displayName"].split()[0] if context.get("displayName") else "there"
    program_label = context["programLabel"]
    program_id = context["programId"]
    path = context["currentPath"]
    focus_label = context["focusCareerLabel"]
    rankings = context["rankings"]
    next_term = context["nextTerm"]

    if intent == "stuck_setup" or (intent == "stuck" and not ev.get("transcriptPresent")):
        return (
            f"Hi {name} — you're right at the first setup step. Before StudentOS can score careers or pack next-semester courses, upload your Banner advising transcript on Profile:\n\n"
            "1. Go to gvsu.edu/banner → Student → Student Records → View Academic Transcript.\n"
            "2. Pick your level (Undergraduate or Masters) and Type = Advising, then Print → Save as PDF.\n"
            "3. Upload that PDF on **Profile** (StudentOS reads it in memory and discards the file; Student ID and GPA are never saved).\n"
            "4. Optional but helpful: upload your resume on Profile too so Match % uses your skills and projects.\n\n"
            "Even if you have 0 courses completed yet, uploading the transcript unlocks the Career survey and a starter degree pathway."
        )

    if intent == "stuck":
        page_tip = {
            "/": "You're on **Overview** — your home dashboard showing your degree status, target career, and catalog summary.",
            "/profile": "You're on **Profile** — upload/update your Banner transcript, resume, skills, projects, or manual program selection, then click **Save profile**.",
            "/career": "You're on **Career** — take or retake the preference survey, compare Match % across the four paths, inspect missing skills, and click **Choose this path** to lock your target.",
            "/jobs": "You're on **Jobs** — filter live openings by career path or job board, search by keyword, or click **Refresh boards** to pull fresh listings.",
            "/pathways": "You're on **Pathways** — green rows are completed courses, amber rows are in progress, and graduate badges show how many slots you have done.",
            "/courses": "You're on **Courses** — search any GVSU CIS/SE/AI/CYB/HCC course to check credits, descriptions, and prerequisites.",
        }.get(path, f"You're viewing `{path}`.")
        next_step = ""
        if not ev.get("hasResumeSignal"):
            next_step = "Your transcript is on file, and adding a resume (or skills/projects) on **Profile** will sharpen your Match %."
        elif not context.get("targetCareer"):
            top = rankings[0] if rankings else None
            next_step = (
                f"Your top career match right now is **{top['label']} ({top['match']}%)** — confirm it below or open **Career** to run the survey."
                if top
                else "Open **Career** next to run the short preference survey and pick a target path."
            )
        else:
            packed = next_term.get("packed") or []
            codes = ", ".join(c["code"] for c in packed[:3])
            next_step = (
                f"Your target is **{focus_label}** on **{program_label}**. "
                + (
                    f"Good next-semester candidates right now: **{codes}** — or browse **{context['jobsTotalForFocus']}** open {focus_label} jobs."
                    if codes
                    else f"You can browse **{context['jobsTotalForFocus']}** open {focus_label} jobs or review remaining requirements on **Pathways**."
                )
            )
        return f"{page_tip}\n\n**What to do next:** {next_step}"

    if intent == "course_lookup":
        codes = _extract_course_codes(message)
        if not codes and context.get("currentCourse"):
            codes = [context["currentCourse"]["code"]]
        code = codes[0] if codes else ""
        cat = context["catalogByCode"].get(code)
        if not cat:
            return (
                f"I couldn't find **{code or 'that course'}** in the ingested GVSU catalog (204 courses loaded). "
                "Try checking the exact course code on the **Courses** tab."
            )
        prereqs = cat.get("prerequisite_codes") or []
        met_pool = context["completedCodes"] | context["inProgressCodes"]
        missing = [p for p in prereqs if p not in met_pool]
        if code in context["completedCodes"]:
            status_line = "You have already **completed** this course on your profile."
        elif code in context["inProgressCodes"]:
            status_line = "This course is currently **in progress** on your profile."
        elif missing:
            status_line = f"Prerequisites still missing from your record: **{', '.join(missing)}**."
        elif prereqs:
            status_line = f"You meet the listed course prerequisites ({', '.join(prereqs)})."
        else:
            status_line = "No catalog course prerequisites are blocking you."
        credits = cat.get("credits_text") or cat.get("credits_min") or "3"
        desc = (cat.get("description") or "").strip()[:260]
        return (
            f"**{code} · {cat.get('title')}** ({credits} cr, {cat.get('level') or 'catalog'})\n\n"
            f"{desc}\n\n"
            f"- **Your status:** {status_line}\n"
            + (f"- **Catalog prereq note:** {cat['prerequisites_text']}\n" if cat.get("prerequisites_text") else "")
        ).strip()

    if intent == "capstone":
        cap = next_term.get("capstone")
        pace = next_term.get("pace")
        if not program_id or not cap:
            return (
                "Upload your Banner transcript (or pick Applied CS M.S. / CS B.S. on **Profile**) first so I can check how many semesters you have left for your capstone."
            )
        return (
            f"**Capstone plan for {program_label}:**\n\n"
            f"- **Recommendation:** {cap['detail']}\n"
            f"- **Your pace:** {pace['completedSemesters']} regular semester(s) completed, {pace['remainingSemesters']} remaining inside the preferred {pace['preferredSemesters']}-semester plan ({pace['paceLabel']})"
        )

    if intent == "next_semester":
        if not ev.get("transcriptPresent") or not program_id:
            return (
                "I need your degree context before suggesting next-semester courses. "
                "Upload your Banner advising transcript on **Profile** (or choose Applied CS M.S. / CS B.S. if OCR missed the degree line), then ask again."
            )
        packed = next_term.get("packed") or []
        blocked = next_term.get("blocked") or []
        cap = next_term.get("capstone") or {}
        pace = next_term.get("pace") or {}
        if not packed:
            return (
                f"You don't have any remaining prereq-ready courses in my career-linked list for **{program_label}**. "
                "Check **Pathways** for any open general electives or capstone sign-off."
            )
        lines = [
            f"For **{program_label}** leaning toward **{focus_label}** (staying within ~{int(next_term['termCreditCap'])} credits next term and your {pace.get('preferredSemesters', 4)}-semester pace):"
        ]
        for item in packed:
            cr = int(item["credits"]) if float(item["credits"]).is_integer() else item["credits"]
            lines.append(f"- **{item['code']} · {item['title']}** ({cr} cr) — {item['why']}")
        if cap.get("detail"):
            lines.append(f"\n**Capstone note:** {cap['detail']}")
        if blocked:
            b = blocked[0]
            lines.append(
                f"**Needs prereq first:** {b['code']} ({b['title']}) requires {', '.join(b['missingPrereqs'])}."
            )
        return "\n".join(lines)

    if intent == "jobs":
        jobs = context.get("jobs") or []
        if not jobs:
            return (
                f"No openings came back in the current snapshot for **{focus_label}**. "
                "Open **Jobs** and click **Refresh boards** to fetch fresh listings."
            )
        lines = [
            f"There are **{context['jobsTotalForFocus']}** mapped **{focus_label}** openings right now (out of **{context['jobsTotalAll']}** across our 6 free job boards). Here are a few to look at:"
        ]
        for job in jobs[:4]:
            loc = ", ".join(job["locations"][:2]) if job.get("locations") else "Remote"
            lines.append(f"- **{job['title']}** at {job['company']} ({loc}) — via {job['sourceLabel']}")
        if context["missingSkills"]:
            lines.append(
                f"\nTo strengthen your applications, focus on these gap skills: **{', '.join(context['missingSkills'][:4])}**."
            )
        return "\n".join(lines)

    if intent == "career":
        if not rankings:
            return (
                "Upload your Banner advising transcript on **Profile** first to unlock Career Match % scoring across Data Engineer, Cloud Engineer, Backend Engineer, and ML Engineer."
            )
        lines = ["Here is your current **Career Match %** breakdown from your profile evidence:"]
        for row in rankings:
            tag = " *(Recommended)*" if row.get("recommended") else ""
            f = row.get("factors") or {}
            lines.append(
                f"- **{row['label']}: {row['match']}%**{tag} — Skills {int(round(f.get('S', 0)*100))}%, Courses {int(round(f.get('C', 0)*100))}%, Projects {int(round(f.get('P', 0)*100))}%, Certs {int(round(f.get('K', 0)*100))}%"
            )
        if context["missingSkills"]:
            lines.append(
                f"\n**Top skills to build for {focus_label}:** {', '.join(context['missingSkills'][:5])}."
            )
        if not ev.get("hasResumeSignal"):
            lines.append(
                "Tip: upload a resume (or add skills/projects manually on Profile) to make these scores much more accurate."
            )
        return "\n".join(lines)

    if intent == "degree":
        if not program_id:
            return (
                "Your degree program isn't set yet. Upload a Banner transcript or pick **Applied CS M.S.** / **Computer Science B.S.** on **Profile**."
            )
        lines = [
            f"**Degree snapshot — {program_label}** ({ev['courseCompleted']} completed, {ev['courseInProgress']} in progress):"
        ]
        if context["badges"]:
            lines.append(f"- **Banner badge:** {', '.join(context['badges'])}")
        for bucket in context["pathBuckets"]:
            lines.append(f"- **{bucket['title']}** ({bucket['status']}): {bucket.get('detail') or ''}")
        return "\n".join(lines)

    if intent == "projects":
        gaps = ", ".join(context["missingSkills"][:3]) if context["missingSkills"] else focus_label
        return (
            f"For **{focus_label}**, build a portfolio project that directly demonstrates **{gaps}** with a clean README, sample data, and a runnable demo.\n\n"
            "Open the **Career** page to pull live GitHub project briefs tailored to your chosen path (and click **Refresh projects** for new pairs anytime)."
        )

    # General overview reply
    if not ev.get("transcriptPresent"):
        return (
            f"Hi {name}! I can help you plan next-semester courses, decide between Thesis and Master's Project, compare the four careers, and browse job openings.\n\n"
            "Start by uploading your Banner advising transcript on **Profile** (zero courses is fine). Once that's in, ask me *\"What courses should I take next semester?\"* or *\"Which career fits me best?\"*"
        )
    top = rankings[0] if rankings else None
    packed = next_term.get("packed") or []
    parts = [
        f"Here is where your **{program_label}** record stands ({ev['courseCompleted']} completed, {ev['courseInProgress']} in progress):"
    ]
    if top:
        parts.append(f"- **Top career match:** {top['label']} ({top['match']}%)")
    if packed:
        parts.append(
            "- **Next-semester course candidates:** " + ", ".join(c["code"] for c in packed[:3])
        )
    parts.append(
        f"- **Job board:** {context['jobsTotalForFocus']} openings mapped to {focus_label} ({context['jobsTotalAll']} total across 6 free boards)."
    )
    parts.append("\nAsk me about next semester's schedule, Thesis vs. Master's Project, skill gaps, or matching jobs.")
    return "\n".join(parts)


def _compact_context_for_llm(context: dict[str, Any]) -> dict[str, Any]:
    return {
        "studentName": context["displayName"],
        "currentPage": context["currentPath"],
        "currentCourse": (
            {
                "code": context["currentCourse"]["code"],
                "title": context["currentCourse"].get("title"),
                "credits": context["currentCourse"].get("credits_min"),
                "prerequisites": context["currentCourse"].get("prerequisite_codes"),
            }
            if context.get("currentCourse")
            else None
        ),
        "program": context["programLabel"],
        "transcriptPresent": context["evidence"]["transcriptPresent"],
        "hasResumeSignal": context["evidence"]["hasResumeSignal"],
        "completedCount": context["evidence"]["courseCompleted"],
        "inProgressCount": context["evidence"]["courseInProgress"],
        "completedCourses": sorted(context["completedCodes"])[:25],
        "inProgressCourses": sorted(context["inProgressCodes"])[:10],
        "badges": context["badges"],
        "targetCareer": context["targetCareer"],
        "focusCareer": context["focusCareerLabel"],
        "careerRankings": context["rankings"],
        "missingSkillsForFocus": context["missingSkills"],
        "nextSemesterPlan": {
            "termCreditCap": context["nextTerm"].get("termCreditCap"),
            "recommendedCourses": context["nextTerm"].get("packed") or [],
            "blockedByPrereq": context["nextTerm"].get("blocked") or [],
            "capstone": context["nextTerm"].get("capstone"),
            "pace": context["nextTerm"].get("pace"),
        },
        "matchingJobs": context["jobs"],
        "totalMatchingJobs": context["jobsTotalForFocus"],
        "totalJobsAllBoards": context["jobsTotalAll"],
    }


def _system_prompt(context: dict[str, Any]) -> str:
    pack = json.dumps(_compact_context_for_llm(context), ensure_ascii=False)
    return (
        "You are StudentOS Assistant, a concise, friendly academic and career advisor for GVSU Computer Science "
        "(Computer Science B.S. and Applied Computer Science M.S.).\n"
        "Strict rules:\n"
        "1. Base every course code, prerequisite, credit, Match %, capstone recommendation, and job listing ONLY on the JSON context below. Never invent courses, GPAs, or jobs.\n"
        "2. Keep Master's plans on 4 semesters (2 years): CIS 695 Thesis requires 2 semesters (start in semester 3); if semester 3 is already done or <6 credits remain, recommend CIS 693 Master's Project.\n"
        "3. Keep Bachelor's plans on 8 semesters (4 years): CIS 467 is the senior capstone.\n"
        "4. If the student says they are stuck, tailor the steps to `currentPage` and tell them the single most useful next action.\n"
        "5. Be concise (short paragraphs or crisp bullets, under 180 words). Remind them when relevant that StudentOS is an advising aid, not official GVSU SIS.\n\n"
        f"STUDENT_CONTEXT_JSON:\n{pack}"
    )


def _call_gemini(message: str, history: list[dict[str, str]], context: dict[str, Any]) -> str | None:
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None
    model = (os.environ.get("GEMINI_MODEL") or "gemini-2.0-flash").strip()
    contents = []
    for turn in history[-8:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = (turn.get("content") or "").strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": message}]})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    resp = requests.post(
        url,
        params={"key": api_key},
        json={
            "system_instruction": {"parts": [{"text": _system_prompt(context)}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.35, "maxOutputTokens": 450},
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        return None
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    text = "".join(p.get("text", "") for p in parts).strip()
    return text or None


def _call_groq(message: str, history: list[dict[str, str]], context: dict[str, Any]) -> str | None:
    api_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if not api_key:
        return None
    model = (os.environ.get("GROQ_MODEL") or "llama-3.3-70b-versatile").strip()
    messages = [{"role": "system", "content": _system_prompt(context)}]
    for turn in history[-8:]:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        text = (turn.get("content") or "").strip()
        if text:
            messages.append({"role": role, "content": text})
    messages.append({"role": "user", "content": message})

    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "temperature": 0.35,
            "max_tokens": 450,
        },
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        return None
    text = ((choices[0].get("message") or {}).get("content") or "").strip()
    return text or None


def generate_chat_reply(
    message: str,
    history: list[dict[str, str]],
    context: dict[str, Any],
) -> dict[str, Any]:
    clean_msg = (message or "").strip()
    if not clean_msg:
        clean_msg = "I'm stuck here — what should I do next?"

    intent = _detect_intent(clean_msg, context)
    links, actions = _links_and_actions_for(intent, clean_msg, context)

    reply_text: str | None = None
    provider = "grounded"
    provider_label = "Built-in Advisor"
    fallback_note: str | None = None

    configured_id, configured_label = active_provider()
    if configured_id == "gemini":
        try:
            reply_text = _call_gemini(clean_msg, history, context)
            if reply_text:
                provider = "gemini"
                provider_label = configured_label
        except Exception:
            fallback_note = "Cloud AI did not respond just now — answered with the built-in grounded advisor."
    elif configured_id == "groq":
        try:
            reply_text = _call_groq(clean_msg, history, context)
            if reply_text:
                provider = "groq"
                provider_label = configured_label
        except Exception:
            fallback_note = "Cloud AI did not respond just now — answered with the built-in grounded advisor."

    if not reply_text:
        reply_text = _grounded_reply(clean_msg, context, intent)

    return {
        "reply": reply_text,
        "provider": provider,
        "providerLabel": provider_label,
        "fallbackNote": fallback_note,
        "links": links,
        "actions": actions,
        "suggestions": starter_prompts(context),
        "disclaimer": DISCLAIMER,
    }
