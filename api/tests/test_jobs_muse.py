from __future__ import annotations

import unittest

from api.app.jobs import list_jobs, reload_jobs
from pipeline.jobs_boards import clean_html_text, map_job_careers
from pipeline.jobs_muse import map_careers, normalize_job


class MuseJobMapTests(unittest.TestCase):
    def test_title_maps_data_engineer(self):
        self.assertEqual(
            map_careers("Senior Data Engineer", "", ["Software Engineering"]),
            ["data-engineer"],
        )

    def test_title_maps_ml(self):
        self.assertIn(
            "ml-engineer",
            map_careers("Machine Learning Engineer", "", ["Data Science"]),
        )

    def test_normalize_skips_unrelated(self):
        row = {
            "id": 1,
            "name": "Retail Store Manager",
            "contents": "Manage a store",
            "categories": [{"name": "Retail"}],
            "locations": [{"name": "Remote"}],
            "levels": [{"name": "Mid Level"}],
            "company": {"name": "ShopCo"},
            "refs": {"landing_page": "https://example.com"},
            "publication_date": "2026-01-01T00:00:00Z",
        }
        self.assertIsNone(normalize_job(row))

    def test_normalize_keeps_backend(self):
        row = {
            "id": 42,
            "name": "Backend Software Engineer",
            "contents": "<p>Build APIs in Python</p>",
            "categories": [{"name": "Software Engineering"}],
            "locations": [{"name": "Flexible / Remote"}],
            "levels": [{"name": "Entry Level"}],
            "company": {"name": "Acme"},
            "refs": {"landing_page": "https://www.themuse.com/jobs/42"},
            "publication_date": "2026-01-01T00:00:00Z",
        }
        job = normalize_job(row)
        assert job is not None
        self.assertEqual(job["id"], "42")
        self.assertIn("backend-engineer", job["careerIds"])
        self.assertTrue(job["snippet"])
        self.assertNotIn("<p>", job["snippet"])

    def test_multi_board_mapping_and_html_clean(self):
        self.assertEqual(map_job_careers("Senior AWS Engineer"), ["cloud-engineer"])
        self.assertEqual(map_job_careers("Python Developer"), ["backend-engineer"])
        self.assertEqual(map_job_careers("Applied Scientist, GenAI"), ["ml-engineer"])
        self.assertEqual(map_job_careers("Data Architect"), ["data-engineer"])
        self.assertEqual(map_job_careers("Account Executive"), [])
        self.assertEqual(clean_html_text("<p>Data &amp; Cloud</p>"), "Data & Cloud")

    def test_list_jobs_multi_board_snapshot_and_filters(self):
        reload_jobs()
        all_jobs = list_jobs(limit=200)
        self.assertGreater(all_jobs["totalInSnapshot"], 100)
        self.assertGreaterEqual(len(all_jobs["sources"]), 3)
        for cid in ("data-engineer", "cloud-engineer", "backend-engineer", "ml-engineer"):
            self.assertGreater(all_jobs["careerCounts"][cid], 0)
        by_source = list_jobs(source="himalayas", limit=20)
        self.assertGreater(by_source["count"], 0)
        self.assertTrue(all(j["source"] == "himalayas" for j in by_source["jobs"]))


if __name__ == "__main__":
    unittest.main()
