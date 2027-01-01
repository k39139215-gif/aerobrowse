"""Check published guide URLs, navigation and executable example contracts."""

import ast
import json
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SITE = "https://aerobrowse-docs.vercel.app/"
SLUGS = ("python-browser-automation", "mcp-browser-server")


class GuideParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = set()
        self.links = []
        self.meta = []
        self.headings = []
        self.structured = []
        self.examples = []
        self.script = None
        self.example = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if "id" in data:
            self.ids.add(data["id"])
        if tag in {"link", "a"}:
            self.links.append(data)
        elif tag == "meta":
            self.meta.append(data)
        elif tag == "h1":
            self.headings.append(data)
        elif tag == "script":
            if data.get("type") != "application/ld+json":
                raise AssertionError("Unexpected executable script")
            self.script = []
        elif tag == "code" and data.get("class") == "language-python":
            self.example = []

    def handle_data(self, text):
        if self.script is not None:
            self.script.append(text)
        if self.example is not None:
            self.example.append(text)

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self.structured.append(json.loads("".join(self.script)))
            self.script = None
        if tag == "code" and self.example is not None:
            self.examples.append("".join(self.example))
            self.example = None


class GuideTests(unittest.TestCase):
    def test_canonical_social_and_structured_urls_agree(self):
        for slug in SLUGS:
            with self.subTest(slug=slug):
                page = GuideParser((DOCS / "guides" / slug / "index.html").read_text())
                expected = SITE + "guides/" + slug + "/"
                canonical = [
                    link["href"]
                    for link in page.links
                    if link.get("rel") == "canonical"
                ]
                self.assertEqual(canonical, [expected])
                social = [
                    m["content"] for m in page.meta if m.get("property") == "og:url"
                ]
                self.assertEqual(social, [expected])
                self.assertEqual(len(page.headings), 1)
                self.assertEqual(page.structured[0]["@type"], "TechArticle")
                self.assertEqual(page.structured[0]["url"], expected)
                self.assertTrue(any(m.get("name") == "description" for m in page.meta))

    def test_sitemap_and_homepage_expose_both_guides(self):
        root = ET.parse(DOCS / "sitemap.xml").getroot()
        urls = [x.text for x in root.findall(".//{*}loc")]
        home = (DOCS / "index.html").read_text(encoding="utf-8")
        for slug in SLUGS:
            url = SITE + "guides/" + slug + "/"
            self.assertEqual(urls.count(url), 1)
            self.assertIn('href="/guides/' + slug + '/"', home)
        self.assertEqual(len(urls), 3)
        self.assertIn(
            "google-site-verification",
            (DOCS / "googlee7c9f5753189ec05.html").read_text(),
        )

    def test_internal_links_stylesheet_and_fragments_resolve(self):
        for slug in SLUGS:
            url = SITE + "guides/" + slug + "/"
            page = GuideParser((DOCS / "guides" / slug / "index.html").read_text())
            for link in page.links:
                destination = urlsplit(urljoin(url, link["href"]))
                if destination.netloc != urlsplit(SITE).netloc:
                    continue
                target = DOCS / destination.path.lstrip("/")
                if destination.path.endswith("/"):
                    target = target / "index.html"
                self.assertTrue(target.is_file(), str(target))
                if destination.fragment:
                    parsed = GuideParser(target.read_text(encoding="utf-8"))
                    self.assertIn(destination.fragment, parsed.ids)

    def test_python_examples_compile_and_keep_main_guard(self):
        examples = []
        for slug in SLUGS:
            parser = GuideParser((DOCS / "guides" / slug / "index.html").read_text())
            examples.extend(parser.examples)
        self.assertEqual(len(examples), 3)
        for source in examples:
            ast.parse(source)
            self.assertIn('if __name__ == "__main__":', source)
        sdk = examples[0]
        self.assertIn('AeroBrowser(default_mode="turbo")', sdk)
        self.assertIn('if not page["success"]', sdk)
        self.assertIn("force_fidelity=True", examples[1])
        mcp = examples[2]
        self.assertIn("command=sys.executable", mcp)
        self.assertIn('"browser_capabilities"', mcp)
        self.assertIn('"browser_close"', mcp)
        self.assertIn("finally:", mcp)

    def test_documented_api_matches_the_source_contract(self):
        sdk = ast.parse((ROOT / "aerobrowse" / "sdk.py").read_text(encoding="utf-8"))
        browser = next(
            node
            for node in sdk.body
            if isinstance(node, ast.ClassDef) and node.name == "AeroBrowser"
        )
        methods = {
            node.name: node
            for node in browser.body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertTrue({"fetch", "__enter__", "__exit__"} <= methods.keys())
        self.assertIn("force_fidelity", [arg.arg for arg in methods["fetch"].args.args])
        server = ast.parse(
            (ROOT / "aerobrowse" / "mcp_server.py").read_text(encoding="utf-8")
        )
        functions = {
            node.name
            for node in server.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertTrue(
            {"browser_navigate", "browser_capabilities", "browser_close"} <= functions
        )

    def test_sensitive_setup_and_runtime_limits_remain_explicit(self):
        for slug in SLUGS:
            text = (DOCS / "guides" / slug / "index.html").read_text()
            for term in ("Linux", "Bubblewrap", "cgroup", "TIMEOUT", "SSRF"):
                self.assertIn(term, text)
            self.assertNotIn("AEROBROWSE_ENABLE_SENSITIVE_TOOLS=1", text)
            self.assertNotIn("aerobrowse-preview", text)


if __name__ == "__main__":
    unittest.main()
