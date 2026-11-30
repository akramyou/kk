import unittest

from maps_scraper_app.providers.osm import osm_to_raw, osm_categories, osm_address, _nominatim_to_raw
from maps_scraper_app.core.model import normalize_place


class TestOsm(unittest.TestCase):
    def test_osm_to_raw_node(self):
        el = {
            "type": "node", "id": 123, "lat": 24.7, "lon": 46.6,
            "tags": {"name": "Cafe", "amenity": "cafe", "phone": "+96611", "website": "https://x.example",
                     "opening_hours": "Mo-Fr 09:00-17:00", "addr:street": "King Fahd", "addr:city": "Riyadh",
                     "addr:country": "SA", "addr:postcode": "12345"},
        }
        raw = osm_to_raw(el)
        self.assertEqual(raw["provider_id"], "node/123")
        self.assertEqual(raw["name"], "Cafe")
        self.assertIn("cafe", raw["categories"])
        self.assertEqual(raw["phone"], "+96611")
        self.assertEqual(raw["website"], "https://x.example")
        self.assertEqual(raw["city"], "Riyadh")
        self.assertEqual(raw["postcode"], "12345")
        self.assertIn("King Fahd", raw["address"])
        p = normalize_place("osm", raw)
        self.assertEqual(p.lat, 24.7)

    def test_osm_way_center(self):
        el = {"type": "way", "id": 9, "center": {"lat": 1.0, "lon": 2.0}, "tags": {"name": "X", "shop": "mall"}}
        raw = osm_to_raw(el)
        self.assertEqual(raw["lat"], 1.0)
        self.assertEqual(raw["lon"], 2.0)
        self.assertTrue(("shop=mall" in raw["categories"]) or ("mall" in raw["categories"]))

    def test_categories_split_semicolon(self):
        cats = osm_categories({"amenity": "cafe;restaurant", "cuisine": "arabic"})
        self.assertIn("cafe", cats)
        self.assertIn("restaurant", cats)

    def test_nominatim_mapping(self):
        el = {"osm_type": "node", "osm_id": 5, "lat": "24.7", "lon": "46.6",
              "name": "X", "display_name": "X, Riyadh, Saudi Arabia", "category": "amenity", "type": "cafe",
              "address": {"road": "King Fahd", "city": "Riyadh", "country": "SA", "postcode": "1"}}
        raw = _nominatim_to_raw(el)
        self.assertEqual(raw["name"], "X")
        self.assertEqual(raw["city"], "Riyadh")
        self.assertIn("amenity=cafe", raw["categories"])
        self.assertEqual(raw["lat"], 24.7)


if __name__ == "__main__":
    unittest.main()
