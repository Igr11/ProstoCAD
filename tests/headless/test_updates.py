"""Check for Updates (incad.core.updates) without the network: the newest release that has a file for this system."""
import unittest
from unittest import mock

from incad.core import updates

DMG, ZIP = "ProstoCAD-%s-macos-arm64.dmg", "ProstoCAD-%s-windows-x64.zip"


def rel(version, *names, **more):
    return dict({"tag_name": "v" + version, "html_url": "https://x/" + version, "body": "",
                 "assets": [{"name": n % version, "browser_download_url": "https://x/f", "size": 5} for n in names]},
                **more)


RELEASES = [rel("0.21.0", DMG, ZIP, draft=True), rel("0.20.9", DMG, ZIP, prerelease=True), rel("0.20.8", ZIP),
            rel("0.18.9", DMG), rel("0.18.15", DMG), rel("0.18.14", DMG, ZIP)]


class NewestForTest(unittest.TestCase):
    def version(self, system):
        return updates.newest_for(RELEASES, system, True)[0]["tag_name"]

    def test_each_system_gets_its_own_newest(self):
        self.assertEqual(self.version("mac"), "v0.18.15")
        self.assertEqual(self.version("windows"), "v0.20.8")

    def test_no_file_no_release(self):
        self.assertIsNone(updates.newest_for([rel("0.20.8", ZIP)], "mac", True))
        self.assertIsNone(updates.newest_for([], "mac", True))


class LatestTest(unittest.TestCase):
    def ask(self, pages):
        asked = []

        def answer(page, timeout):
            asked.append(page)
            return pages[page - 1] if page <= len(pages) else []

        with mock.patch.object(updates, "_releases", answer), mock.patch.object(updates, "standalone", lambda: True), \
                mock.patch.object(updates.host, "WINDOWS", False):
            return updates.latest(), asked

    def test_the_next_page_when_the_first_has_none(self):
        full = [rel("0.20.%d" % n, ZIP) for n in range(updates.PER_PAGE)]
        info, asked = self.ask([full, RELEASES])
        self.assertEqual((info["version"], asked), ("0.18.15", [1, 2]))
        self.assertEqual(info["asset"][0], DMG % "0.18.15")

    def test_one_page_is_enough(self):
        self.assertEqual(self.ask([RELEASES, RELEASES])[1], [1])

    def test_nothing_anywhere_is_not_newer(self):
        info, asked = self.ask([[rel("0.20.8", ZIP)]])
        self.assertEqual(asked, [1])
        self.assertFalse(updates.newer(info["version"], "0.18.15"))


if __name__ == "__main__":
    unittest.main()
