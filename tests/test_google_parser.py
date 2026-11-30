import json
import unittest

from maps_scraper_app.providers.google import parse_search_results, business_to_raw, build_params, parse_opening_hours


def make_business():
    b = [None] * 210
    b[0] = "0x123:0x456"
    b[2] = ["Saudi Arabia", "Riyadh", "King Fahd Rd"]
    b[4] = [None, None, None, None, None, None, None, 4.5, 123]
    b[7] = ["https://example.com"]
    b[9] = [None, None, 24.7136, 46.6753]
    b[10] = "0x123:0x456"
    b[11] = "Example Cafe"
    b[13] = ["cafe", "restaurant"]
    b[30] = "Asia/Riyadh"
    b[78] = "ChIJexample"
    phone_holder = [["+966 11 111 1111"]]
    # business[178][0][0] == phone
    arr178 = phone_holder
    while len(b) <= 178:
        b.append(None)
    b[178] = arr178
    # opening hours at [203][0]: [[day, None, None, [[formatted,...]], ...], ...]
    hours = [["Monday", None, None, [["9 am–5 pm"]]]]
    while len(b) <= 203:
        b.append(None)
    b[203] = [hours, None, None, None, None, [None, None, None, None, ["Open"]]]
    return b


class TestGoogleParser(unittest.TestCase):
    def test_business_to_raw(self):
        raw = business_to_raw(make_business())
        self.assertEqual(raw["name"], "Example Cafe")
        self.assertEqual(raw["lat"], 24.7136)
        self.assertEqual(raw["lon"], 46.6753)
        self.assertEqual(raw["rating"], 4.5)
        self.assertEqual(raw["reviews_count"], 123)
        self.assertEqual(raw["website"], "https://example.com")
        self.assertEqual(raw["phone"], "+966111111111")
        self.assertEqual(raw["place_id"], "ChIJexample")
        self.assertIn("cafe", raw["categories"])
        self.assertTrue(raw["opening_hours"] and "Monday" in raw["opening_hours"])
        self.assertEqual(raw["timezone"], "Asia/Riyadh")

    def test_parse_search_results_strips_first_line_and_extracts(self):
        business = make_business()
        item = [None] * 15
        item[14] = business
        payload = [[None, [["header"], item]]]  # data[0][1] = items; items[0] skipped
        raw = ("while(1);/*'*/" + "\n" + json.dumps(payload)).encode("utf-8")
        results, raw_count = parse_search_results(raw)
        self.assertEqual(raw_count, 1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Example Cafe")

    def test_parse_search_results_empty(self):
        self.assertEqual(parse_search_results(b"\n[]"), ([], 0))
        self.assertEqual(parse_search_results(b""), ([], 0))
        self.assertEqual(parse_search_results(b"\n[[null, null]]"), ([], 0))

    def test_build_params(self):
        p = build_params("cafe", 24.7, 46.6, 13.0, 40, "ar")
        self.assertEqual(p["tbm"], "map")
        self.assertEqual(p["q"], "cafe")
        self.assertEqual(p["hl"], "ar")
        self.assertIn("!8i40", p["pb"])   # offset pagination
        self.assertIn("!7i20", p["pb"])   # batch size 20
        self.assertIn("!2d46.6", p["pb"]) # lon
        self.assertIn("!3d24.7", p["pb"]) # lat

    def test_opening_hours_old_structure(self):
        b = [None] * 40
        b[34] = [None, [["Monday", ["9:00-17:00"]]]]
        out = parse_opening_hours(b)
        self.assertTrue(out and "Monday" in out)


if __name__ == "__main__":
    unittest.main()
