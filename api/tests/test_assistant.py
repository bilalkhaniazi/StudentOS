from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import api.app.assistant as assistant
from api.app.assistant import build_student_context, generate_chat_reply, starter_prompts


CAREERS = [
    {"id": "data-engineer", "label": "Data Engineer", "summary": "Pipelines"},
    {"id": "cloud-engineer", "label": "Cloud Engineer", "summary": "Cloud"},
    {"id": "backend-engineer", "label": "Backend Engineer", "summary": "APIs"},
    {"id": "ml-engineer", "label": "ML Engineer", "summary": "Models"},
]

PROGRAMS = [
    {
        "id": "applied-cs-ms",
        "title": "Applied Computer Science, M.S.",
        "courses": [
            {"code": "CIS 660", "title": "Data Engineering", "section": "core-data-engineering"},
            {"code": "CIS 673", "title": "Principles of Database Design", "section": "core-data-engineering"},
            {"code": "CIS 641", "title": "Systems Analysis", "section": "core-systems-development"},
            {"code": "SE 512", "title": "Requirements", "section": "core-software-engineering"},
            {"code": "CIS 656", "title": "Distributed Systems", "section": "core-networking"},
            {"code": "CIS 693", "title": "Master's Project", "section": "capstone"},
            {"code": "CIS 695", "title": "Master's Thesis", "section": "capstone"},
            {"code": "CIS 635", "title": "Knowledge Discovery", "section": "badge-data-analytics"},
        ],
        "badges": [],
        "rules": {"electives": {"note": "Reach 33 credits."}},
    }
]

CATALOG = [
    {
        "code": "CIS 660",
        "title": "Data Engineering",
        "description": "Data warehouses, ETL pipelines, and SQL.",
        "credits_min": 3.0,
        "credits_text": "3",
        "level": "graduate",
        "prerequisite_codes": [],
        "topics": ["etl", "sql"],
    },
    {
        "code": "CIS 673",
        "title": "Principles of Database Design",
        "description": "Database modeling and query processing.",
        "credits_min": 3.0,
        "credits_text": "3",
        "level": "graduate",
        "prerequisite_codes": [],
        "topics": ["sql", "database"],
    },
    {
        "code": "CIS 635",
        "title": "Knowledge Discovery",
        "description": "Data mining and machine learning.",
        "credits_min": 3.0,
        "credits_text": "3",
        "level": "graduate",
        "prerequisite_codes": ["CIS 660"],
        "topics": ["machine learning"],
    },
    {
        "code": "CIS 693",
        "title": "Master's Project",
        "description": "One-semester graduate project.",
        "credits_min": 3.0,
        "credits_text": "3",
        "level": "graduate",
        "prerequisite_codes": [],
        "topics": ["project"],
    },
    {
        "code": "CIS 695",
        "title": "Master's Thesis",
        "description": "Two-semester thesis.",
        "credits_min": 3.0,
        "credits_text": "3",
        "level": "graduate",
        "prerequisite_codes": [],
        "topics": ["project"],
    },
]


class AssistantTests(unittest.TestCase):
    def _ms_profile(self, terms: list[str], target: str | None = None) -> dict:
        courses = []
        if terms:
            courses.append({"code": "CIS 660", "status": "completed", "term": terms[0], "gradeLetter": "A"})
        if len(terms) > 1:
            courses.append({"code": "CIS 641", "status": "completed", "term": terms[1], "gradeLetter": "A"})
        if len(terms) > 2:
            courses.append({"code": "SE 512", "status": "completed", "term": terms[2], "gradeLetter": "B+"})
        return {
            "syntheticId": "stu-1",
            "displayName": "Amina Patel",
            "transcriptReadAt": "2026-10-02T00:00:00+00:00",
            "transcriptLevel": "Masters",
            "programId": "applied-cs-ms",
            "degreeLine": "Master of Science",
            "targetCareer": target,
            "courses": courses,
            "skills": [{"label": "SQL", "evidence": "resume"}, {"label": "Python", "evidence": "resume"}],
            "projects": [],
            "experiences": [],
            "certifications": [],
            "badges": [],
        }

    def test_stuck_without_transcript_guides_to_profile(self):
        empty = {"syntheticId": "new", "displayName": "New Student", "courses": [], "skills": []}
        ctx = build_student_context(empty, CAREERS, PROGRAMS, CATALOG, current_path="/")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}, clear=False):
            res = generate_chat_reply("I'm stuck here, what do I do?", [], ctx)
        self.assertEqual(res["provider"], "grounded")
        self.assertIn("Banner", res["reply"])
        self.assertTrue(any(link["href"] == "/profile" for link in res["links"]))

    def test_next_semester_includes_project_after_third_term(self):
        profile = self._ms_profile(["Fall 2024", "Winter 2025", "Fall 2025"], target="data-engineer")
        ctx = build_student_context(profile, CAREERS, PROGRAMS, CATALOG, current_path="/career")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}, clear=False):
            res = generate_chat_reply("What courses should I take next semester?", [], ctx)
        self.assertIn("CIS 693", res["reply"])
        self.assertNotIn("CIS 695 ·", res["reply"])
        self.assertTrue(any(link["href"] == "/courses/CIS-693" for link in res["links"]))

    def test_career_question_offers_confirmable_action(self):
        profile = self._ms_profile(["Fall 2025"], target=None)
        ctx = build_student_context(profile, CAREERS, PROGRAMS, CATALOG, current_path="/career")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}, clear=False):
            res = generate_chat_reply("Which career fits me best?", [], ctx)
        self.assertIn("Career Match %", res["reply"])
        self.assertTrue(any(a["type"] == "set_career" for a in res["actions"]))

    def test_course_lookup_reports_prerequisites(self):
        profile = self._ms_profile(["Fall 2025"], target="data-engineer")
        ctx = build_student_context(profile, CAREERS, PROGRAMS, CATALOG, current_path="/courses/CIS-635")
        self.assertTrue(any("CIS 635" in s for s in starter_prompts(ctx)))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}, clear=False):
            res = generate_chat_reply("Do I meet the prerequisites for CIS 635?", [], ctx)
        self.assertIn("CIS 635", res["reply"])
        self.assertIn("meet the listed course prerequisites", res["reply"])

    def test_jobs_question_returns_real_openings(self):
        profile = self._ms_profile(["Fall 2025"], target="data-engineer")
        ctx = build_student_context(profile, CAREERS, PROGRAMS, CATALOG, current_path="/jobs")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""}, clear=False):
            res = generate_chat_reply("What kind of job should I get? Show me jobs", [], ctx)
        self.assertIn("Data Engineer", res["reply"])
        self.assertTrue(any(link["href"] == "/jobs?career=data-engineer" for link in res["links"]))

    def test_cloud_llm_error_falls_back_cleanly(self):
        profile = self._ms_profile(["Fall 2025"], target="data-engineer")
        ctx = build_student_context(profile, CAREERS, PROGRAMS, CATALOG, current_path="/")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "GROQ_API_KEY": ""}, clear=False):
            with patch.object(assistant, "_call_gemini", side_effect=RuntimeError("network down")):
                res = generate_chat_reply("What courses should I take next semester?", [], ctx)
        self.assertEqual(res["provider"], "grounded")
        self.assertIsNotNone(res["fallbackNote"])
        self.assertTrue(res["reply"])


if __name__ == "__main__":
    unittest.main()
