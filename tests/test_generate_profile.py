import pathlib, sys, tempfile, unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import generate_profile as g

README = "a\n<!-- STATS:START -->\nold\n<!-- STATS:END -->\nmine\n<!-- PROJECTS:START -->\n<!-- PROJECTS:END -->\nz\n"
CALENDAR = {"totalContributions": 5, "weeks": [{"contributionDays": [{"date": "2026-12-20", "contributionCount": 5}, {"date": "2026-12-21", "contributionCount": 0}]}]}


def node(name, langs=(), **extra):
    return {"name": name, "description": None, "url": f"https://github.com/me/{name}", "visibility": "PUBLIC", "isFork": False,
            "stargazerCount": 0, "pushedAt": "2026-12-20T00:00:00Z",
            "languages": {"edges": [{"size": s, "node": {"name": n}} for n, s in langs]}} | extra


class ProfileTest(unittest.TestCase):
    def build(self, *nodes, calendar=CALENDAR):
        return g.build(g.summarise("me", list(nodes), calendar), README)

    def test_new_repository_and_language_appear(self):
        files, readme = self.build(node("one", [("Python", 10)]))
        self.assertNotIn("Rust", files["assets/languages.svg"])
        files, readme = self.build(node("one", [("Python", 10)]), node("two", [("Rust", 5)]))
        self.assertIn("Rust", files["assets/languages.svg"])
        self.assertIn("Rust", files["assets/ticker.svg"])
        self.assertIn("https://github.com/me/two", readme)
        self.assertIn("\nmine\n", readme)

    def test_private_fork_and_profile_repositories_are_hidden(self):
        files, readme = self.build(node("open"), node("hidden", visibility="PRIVATE"), node("copy", isFork=True), node("me"))
        text = readme + "".join(files.values())
        self.assertIn("open", text)
        for name in ("hidden", "assets/repos/copy", "assets/repos/me."):
            self.assertNotIn(name, text)

    def test_svg_is_valid_with_special_and_long_text(self):
        many = [node(f"r{i}", [(f"Lang{i}<&\">", i + 1)], description="<script>&\" " + "PANJANG SEKALI " * 30) for i in range(40)]
        for nodes in ([], many):
            files, _ = self.build(*nodes, calendar=CALENDAR if nodes else {"totalContributions": 0, "weeks": []})
            for content in files.values():
                ET.fromstring(content)
                self.assertNotIn("<script", content)

    def test_tiny_language_share_is_valid_svg(self):
        files, _ = self.build(node("one", [("Python", 1_000_000), ("HTML", 1)]))
        self.assertIn("&lt;0.1%", ET.fromstring(files["assets/languages.svg"]) is not None and files["assets/languages.svg"])

    def test_deleted_repository_card_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            g.write(*self.build(node("one"), node("two")), root)
            g.write(*self.build(node("one")), root)
            self.assertEqual([p.name for p in (root / "assets/repos").iterdir()], ["one.svg"])

    def test_missing_marker_stops(self):
        with self.assertRaises(RuntimeError):
            g.build(g.summarise("me", [], CALENDAR), "no markers")


if __name__ == "__main__":
    unittest.main()
