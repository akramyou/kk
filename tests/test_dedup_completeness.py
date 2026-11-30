import unittest

from maps_scraper_app.core.dedup import dedup, verify_completeness, satisfies
from maps_scraper_app.core.geo import BoundingBox
from maps_scraper_app.core.model import Place


def mk(provider, name, lat=24.7, lon=46.6, **kw):
    p = Place(provider=provider, name=name, lat=lat, lon=lon, **kw)
    from maps_scraper_app.core.model import stable_id
    p.id = stable_id(p)
    return p


class TestDedup(unittest.TestCase):
    def test_cross_provider_duplicate_flagged_not_deleted(self):
        a = mk("osm", "Cafe", address="X St", provider_id="node/1")
        b = mk("google", "Cafe", address="X St", provider_id="g1")
        merged = dedup([a, b])
        self.assertEqual(len(merged), 2)  # nothing deleted
        self.assertIsNone(merged[0].duplicate_of)
        self.assertEqual(merged[1].duplicate_of, merged[0].id)

    def test_same_provider_identity_exact(self):
        a = mk("osm", "Cafe", provider_id="node/1")
        b = mk("osm", "Cafe", provider_id="node/1")
        merged = dedup([a, b])
        self.assertEqual(merged[1].duplicate_of, merged[0].id)


class TestCompleteness(unittest.TestCase):
    def test_required_fields_verified(self):
        p = mk("osm", "X", phone=None)
        report = verify_completeness([p], expected_total=None, categories=[], required_fields=["phone"], min_rating=None)
        self.assertFalse(report["complete"])
        self.assertEqual(report["total_matching"], 0)
        self.assertTrue(report["unmet_requirements"])

    def test_count_shortfall_against_expected(self):
        p = mk("osm", "X")
        report = verify_completeness([p], expected_total=5, categories=[], required_fields=[], min_rating=None)
        self.assertEqual(report["count_shortfall"], 4)
        self.assertFalse(report["complete"])

    def test_provider_errors_make_incomplete(self):
        p = mk("osm", "X")
        report = verify_completeness([p], expected_total=None, categories=[], required_fields=[], min_rating=None, provider_errors=["boom"])
        self.assertFalse(report["complete"])

    def test_satisfies_filters(self):
        p = mk("osm", "Cafe", phone="123", rating=4.5, categories=["cafe"], lat=24.7, lon=46.6)
        self.assertTrue(satisfies(p, categories=["cafe"], required_fields=["phone"], min_rating=4.0, bbox=None))
        self.assertFalse(satisfies(p, categories=["restaurant"], required_fields=[], min_rating=None, bbox=None))
        self.assertFalse(satisfies(p, categories=[], required_fields=[], min_rating=5.0, bbox=None))
        self.assertFalse(satisfies(p, categories=[], required_fields=[], min_rating=None, bbox=BoundingBox(0, 0, 1, 1)))

    def test_complete_when_all_match(self):
        p = mk("osm", "X", phone="123")
        report = verify_completeness([p], expected_total=1, categories=[], required_fields=["phone"], min_rating=None)
        self.assertTrue(report["complete"])


if __name__ == "__main__":
    unittest.main()
