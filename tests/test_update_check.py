"""設定画面の更新の確認（SPEC.md）。GitHub には問い合わせない。"""
import unittest
import urllib.error

import synclight_settings as S

RELEASE = "https://github.com/kotaooka/claude-synclight-led/releases/tag/v1.2.0"


class ParseVersionTest(unittest.TestCase):
    def test_table(self):
        for tag, want in (("v1.2.0", (1, 2, 0)), ("1.10.3", (1, 10, 3)), (" v2.0.0 ", (2, 0, 0)),
                          ("v1.2", None), ("latest", None), ("", None), (None, None), ("v1.2.0-beta", None)):
            self.assertEqual(S.parse_version(tag), want, tag)

    def test_numeric_order(self):
        self.assertGreater(S.parse_version("v1.10.0"), S.parse_version("v1.9.0"))


class CheckUpdateTest(unittest.TestCase):
    def check(self, current, result):
        def fetch():
            if isinstance(result, Exception):
                raise result
            return result
        return S.check_update(current, fetch=fetch)

    def test_newer(self):
        kind, text, url = self.check("1.1.0", {"tag_name": "v1.2.0", "html_url": RELEASE})
        self.assertEqual(kind, "newer")
        self.assertIn("v1.2.0 があります", text)
        self.assertEqual(url, RELEASE)

    def test_same_or_older_is_latest(self):
        for tag in ("v1.1.0", "v1.0.0"):
            kind, text, url = self.check("1.1.0", {"tag_name": tag, "html_url": RELEASE})
            self.assertEqual((kind, text), ("latest", "最新です"), tag)

    def test_errors(self):
        for result in (urllib.error.URLError("offline"), OSError("timeout"), ValueError("bad json"),
                       {"message": "Not Found"}, {"tag_name": "nightly"}, ["not", "a", "dict"]):
            kind, text, url = self.check("1.1.0", result)
            self.assertEqual(kind, "error", result)
            self.assertIn("確かめられませんでした", text)

    def test_link_falls_back_to_releases_page(self):
        kind, text, url = self.check("1.1.0", {"tag_name": "v1.2.0", "html_url": "https://example.com/x"})
        self.assertEqual(url, S.REPO + "/releases")  # GitHub のページ以外は開かない


if __name__ == "__main__":
    unittest.main()
