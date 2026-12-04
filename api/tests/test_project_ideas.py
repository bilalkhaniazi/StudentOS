from __future__ import annotations

import unittest

from api.app.project_ideas import ideas_from_repos


class ProjectIdeaTests(unittest.TestCase):
    def test_brief_comes_from_repo_text(self):
        ideas = ideas_from_repos(
            [
                {
                    "name": "tiny-warehouse",
                    "full_name": "example/tiny-warehouse",
                    "description": "A small ETL pipeline that loads CSV files into Postgres.",
                    "html_url": "https://github.com/example/tiny-warehouse",
                    "stargazers_count": 120,
                    "topics": ["etl", "postgres"],
                }
            ],
            career_label="Data Engineer",
            gap_labels=["Data pipelines / ETL"],
        )
        self.assertEqual(len(ideas), 1)
        self.assertIn("tiny warehouse", ideas[0]["title"])
        self.assertIn("CSV files into Postgres", ideas[0]["looksLike"])
        self.assertIn("Data pipelines / ETL", ideas[0]["resume"])
        self.assertIn("github.com/example/tiny-warehouse", ideas[0]["sourceUrl"])


if __name__ == "__main__":
    unittest.main()
