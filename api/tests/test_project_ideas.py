from __future__ import annotations

import unittest

import api.app.project_ideas as project_ideas
from api.app.project_ideas import clean_text, fetch_project_ideas, ideas_from_repos


def _repo(name: str, description: str) -> dict:
    return {
        "name": name,
        "full_name": f"example/{name}",
        "description": description,
        "html_url": f"https://github.com/example/{name}",
    }


class ProjectIdeaTests(unittest.TestCase):
    def test_brief_comes_from_repo_text(self):
        ideas = ideas_from_repos(
            [
                _repo(
                    "tiny-warehouse",
                    "A small ETL pipeline that loads CSV files into Postgres for a weekly report.",
                )
            ],
            career_label="Data Engineer",
            gap_labels=["Data pipelines / ETL"],
        )
        self.assertEqual(len(ideas), 1)
        self.assertIn("tiny warehouse", ideas[0]["title"])
        self.assertIn("CSV files into Postgres", ideas[0]["looksLike"])
        self.assertIn("Data pipelines / ETL", ideas[0]["resume"])
        self.assertNotIn("stars", ideas[0])
        self.assertEqual(ideas[0]["sourceUrl"], "https://github.com/example/tiny-warehouse")

    def test_drops_lists_and_metadata_dumps(self):
        cleaned = clean_text("Metrics · Logs · Traces · <b>APM</b> https://example.com")
        self.assertNotIn("·", cleaned)
        self.assertNotIn("http", cleaned)
        self.assertNotIn("<b>", cleaned)
        ideas = ideas_from_repos(
            [
                _repo("awesome-ml", "Curated list of machine learning project ideas for students."),
                _repo("real-api", "A small backend service that exposes a REST API for course planning."),
            ],
            career_label="Backend Engineer",
            gap_labels=["APIs"],
            limit=2,
        )
        self.assertEqual(len(ideas), 1)
        self.assertIn("real api", ideas[0]["title"])

    def test_refresh_page_returns_the_next_pair(self):
        project_ideas._POOL.clear()
        repos = [
            _repo(f"proj-{i}", f"Project {i} is a backend REST API students can rebuild for a portfolio demo.")
            for i in range(4)
        ]
        original = project_ideas._search_page
        project_ideas._search_page = lambda query, page: repos if page == 1 else []
        try:
            first = fetch_project_ideas("backend-engineer", "Backend Engineer", page=0)
            second = fetch_project_ideas("backend-engineer", "Backend Engineer", page=1)
        finally:
            project_ideas._search_page = original
            project_ideas._POOL.clear()
        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 2)
        self.assertNotEqual({item["sourceName"] for item in first}, {item["sourceName"] for item in second})


if __name__ == "__main__":
    unittest.main()
