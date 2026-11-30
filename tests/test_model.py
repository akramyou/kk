import unittest

from maps_scraper_app.core.model import (
    Place, normalize_place, stable_id, check_required_fields, norm_phone, REQUIRABLE_FIELDS,
)


class TestModel(unittest.TestCase):
    def test_normalize_basic(self):
        p = normalize_place("osm", {"name": "  Cafe   X ", "lat": "24.7", "lon": 46.6, "phone": "+966 11 111 1111"})
        self.assertEqual(p.name, "Cafe X")
        self.assertEqual(p.lat, 24.7)
        self.assertEqual(p.lon, 46.6)
        self.assertEqual(p.phone, "+966111111111")
        self.assertTrue(p.id)
        self.assertTrue(p.complete)

    def test_stable_id_deterministic_and_provider_sensitive(self):
        a = normalize_place("osm", {"name": "X", "address": "Y", "lat": 1, "lon": 2, "provider_id": "node/1"})
        b = normalize_place("osm", {"name": "X", "address": "Y", "lat": 1, "lon": 2, "provider_id": "node/1"})
        c = normalize_place("google", {"name": "X", "address": "Y", "lat": 1, "lon": 2, "provider_id": "node/1"})
        self.assertEqual(a.id, b.id)
        self.assertNotEqual(a.id, c.id)

    def test_required_fields(self):
        p = Place(provider="x", name="n")
        missing = check_required_fields(p, ["name", "phone", "website"])
        self.assertEqual(set(missing), {"phone", "website"})

    def test_requirable_fields_documented(self):
        self.assertIn("phone", REQUIRABLE_FIELDS)
        self.assertIn("website", REQUIRABLE_FIELDS)

    def test_nested_geometry_geojson(self):
        p = normalize_place("overture", {"name": "x", "geometry": {"type": "Point", "coordinates": [10.0, 20.0]}})
        self.assertEqual(p.lon, 10.0)
        self.assertEqual(p.lat, 20.0)

    def test_norm_phone(self):
        self.assertEqual(norm_phone(" +966 50-123-4567 "), "+966501234567")
        self.assertIsNone(norm_phone(""))


if __name__ == "__main__":
    unittest.main()
