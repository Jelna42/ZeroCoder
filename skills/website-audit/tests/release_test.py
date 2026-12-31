import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from release import check


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "assets/release-example.json").read_text("utf8"))

    def test_complete(self):
        self.assertEqual(check(self.data), [])

    def test_site(self):
        for key, value in self.data.items():
            if value is True:
                self.assertTrue(check(dict(self.data, **{key: False})), key)
                self.assertTrue(check({k: v for k, v in self.data.items() if k != key}), key)

    def test_states(self):
        for key, value in self.data["analytics_requests"].items():
            self.data["analytics_requests"][key] = not value
            self.assertTrue(check(self.data), key)
            self.data["analytics_requests"][key] = value

    def test_pages(self):
        for page, key, value in [("/", "success_hits", 2), ("/", "error_hits", 1),
                                 ("/", "delivered", None), ("/", "success_hits", True),
                                 ("/", "segment_hits", 0), ("/about", "phone", "home"),
                                 ("/blog/example", "desktop", "local"),
                                 ("/blog/example", "kind", "commercial")]:
            item = self.data["pages"][page]
            old = item[key]
            item[key] = value
            self.assertTrue(check(self.data), key)
            item[key] = old

    def test_incomplete(self):
        self.assertTrue(check({}))
        del self.data["pages"]["/about"]
        self.assertTrue(check(self.data))


if __name__ == "__main__":
    unittest.main()
