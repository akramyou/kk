import unittest

from maps_scraper_app.core.geo import BoundingBox, haversine_m, tile, bbox_from_point_radius


class TestGeo(unittest.TestCase):
    def test_bbox_order_validation(self):
        with self.assertRaises(ValueError):
            BoundingBox(min_lon=10, min_lat=0, max_lon=5, max_lat=1)

    def test_contains(self):
        b = BoundingBox(0, 0, 10, 10)
        self.assertTrue(b.contains(5, 5))
        self.assertFalse(b.contains(11, 5))

    def test_haversine_zero_and_known(self):
        self.assertEqual(round(haversine_m(0, 0, 0, 0), 3), 0.0)
        # ~111.19 km per degree latitude
        self.assertAlmostEqual(haversine_m(0, 0, 1, 0), 111195, delta=500)

    def test_tile_covers_area_no_overlap_loss(self):
        b = BoundingBox(min_lon=46.0, min_lat=24.0, max_lon=47.0, max_lat=25.0)
        tiles = tile(b, 5000.0)
        self.assertGreater(len(tiles), 1)
        # every tile inside parent
        for t in tiles:
            self.assertGreaterEqual(t.min_lon, b.min_lon - 1e-9)
            self.assertGreaterEqual(t.min_lat, b.min_lat - 1e-9)
            self.assertLessEqual(t.max_lon, b.max_lon + 1e-9)
            self.assertLessEqual(t.max_lat, b.max_lat + 1e-9)
        # total covered area ~ parent area
        area_parent = b.width_deg * b.height_deg
        area_tiles = sum(t.width_deg * t.height_deg for t in tiles)
        self.assertAlmostEqual(area_tiles, area_parent, places=9)

    def test_tile_rejects_tiny_cells(self):
        with self.assertRaises(ValueError):
            tile(BoundingBox(0, 0, 1, 1), 0.0001)

    def test_bbox_from_point_radius(self):
        b = bbox_from_point_radius(24.7, 46.6, 1000)
        self.assertTrue(b.contains(24.7, 46.6))
        self.assertGreater(b.width_deg, 0)
        self.assertGreater(b.height_deg, 0)


if __name__ == "__main__":
    unittest.main()
