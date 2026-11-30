import unittest

from maps_scraper_app.providers.overture import OvertureProvider


class TestOverture(unittest.TestCase):
    def test_row_to_raw(self):
        prov = OvertureProvider()
        row = {
            "id": "ov-1",
            "names": {"primary": "Cafe", "common": {"en": "Cafe"}},
            "categories": {"primary": "cafe", "alternate": ["coffee_shop"]},
            "addresses": [{"freeform": "King Fahd Rd", "locality": "Riyadh", "country": "SA", "postcode": "12345", "region": "Riyadh"}],
            "phones": ["+96611"],
            "websites": ["https://x.example"],
            "emails": ["a@x.example"],
            "lat": 24.7, "lon": 46.6, "confidence": 0.9,
            "bbox": {"xmin": 46.5, "xmax": 46.7, "ymin": 24.6, "ymax": 24.8},
        }
        raw = prov._row_to_raw(row)
        self.assertEqual(raw["name"], "Cafe")
        self.assertEqual(raw["provider_id"], "ov-1")
        self.assertIn("cafe", raw["categories"])
        self.assertIn("coffee_shop", raw["categories"])
        self.assertEqual(raw["city"], "Riyadh")
        self.assertEqual(raw["phone"], "+96611")
        self.assertEqual(raw["website"], "https://x.example")
        self.assertEqual(raw["lat"], 24.7)

    def test_bbox_center_fallback(self):
        prov = OvertureProvider()
        raw = prov._row_to_raw({"names": {"primary": "X"}, "bbox": {"xmin": 0, "xmax": 2, "ymin": 0, "ymax": 4}})
        self.assertEqual(raw["lat"], 2.0)
        self.assertEqual(raw["lon"], 1.0)

    def test_build_sql_bbox_and_query(self):
        prov = OvertureProvider()
        from maps_scraper_app.core.geo import BoundingBox
        from maps_scraper_app.providers.base import ScanQuery
        sql, params = prov._build_sql("s3://x/*", ScanQuery(query="cafe", providers=["overture"]), BoundingBox(0, 0, 1, 1))
        self.assertIn("bbox.xmin", sql)
        self.assertIn("ILIKE", sql)
        self.assertEqual(params[0], "s3://x/*")


if __name__ == "__main__":
    unittest.main()
