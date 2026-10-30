from __future__ import annotations

import unittest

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


if __name__ == "__main__":
    unittest.main()
