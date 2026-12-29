"""Verify the generated bilingual site using only Python's standard library."""
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse


class Head(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.links = []
        self.meta = {}
        self.lang = None
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.lang = attrs.get("lang")
        elif tag == "link":
            self.links.append(attrs)
        elif tag == "meta":
            self.meta[attrs.get("property", attrs.get("name"))] = attrs.get("content")


root = Path(sys.argv[1] if len(sys.argv) > 1 else "docs")
base = "https://javier-rodriguez.com"
for lang, prefix, locale in (("es", "", "es_ES"), ("en", "en/", "en_GB")):
    home = root / prefix
    for route in ("", "post/", "about/", "cookies/", "archives/", "search/", "tags/", "series/"):
        page = Head(home / route / "index.html")
        assert page.lang == lang, (route, page.lang)
        assert page.meta.get("og:locale") == locale, route
        assert any(l.get("rel") == "canonical" and l.get("href") == base + "/" + prefix + route for l in page.links), route
    index = json.loads((home / "index.json").read_text())
    assert index
    for entry in index:
        path = urlparse(entry["permalink"]).path
        assert path.startswith("/en/") == (lang == "en"), entry
        assert (root / path.lstrip("/") / "index.html").exists(), path
    rss = ET.parse(home / "index.xml").getroot()
    assert rss.findtext("channel/language") == locale.replace("_", "-")
    for item in rss.findall("channel/item"):
        assert urlparse(item.findtext("link")).path.startswith("/en/") == (lang == "en")
    text = (home / "index.html").read_text()
    assert ("Cookie notice" if lang == "en" else "Aviso de cookies") in text
    assert (home / "about/index.html").exists()

for translated in Path("content").rglob("*.en.md"):
    original = translated.with_name(translated.name.replace(".en.md", ".md"))
    assert original.exists(), translated
    if translated.parent.name == "post" and not translated.name.startswith("_"):
        route = "post/" + original.stem.lower() + "/"
    elif translated.name == "_index.en.md":
        route = "post/"
    else:
        route = original.stem + "/"
    for prefix, other_lang, other_prefix in (("", "en", "en/"), ("en/", "es", "")):
        head = Head(root / prefix / route / "index.html")
        assert any(l.get("hreflang") == other_lang and l.get("href") == base + "/" + other_prefix + route for l in head.links), translated

# All historical articles must have a matching translation; code examples are
# preserved verbatim (apart from trailing whitespace).
post_dir = Path("content/post")
spanish_posts = sorted(p for p in post_dir.glob("*.md") if not p.name.startswith("_") and not p.name.endswith(".en.md"))
fence = re.compile(r"^[ ]*```[^\n]*\n.*?^[ ]*```[^\n]*", re.MULTILINE | re.DOTALL)
for source in spanish_posts:
    target = source.with_name(source.stem + ".en.md")
    assert target.exists(), f"Missing translation: {source}"
    original_code = [b.rstrip() for b in fence.findall(source.read_text())]
    translated_code = [b.rstrip() for b in fence.findall(target.read_text())]
    assert original_code == translated_code, f"Code changed: {target}"

ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
sitemap = ET.parse(root / "sitemap.xml")
for loc in sitemap.findall("s:sitemap/s:loc", ns):
    assert (root / urlparse(loc.text).path.lstrip("/")).exists(), loc.text

if len(sys.argv) > 2:
    baseline = Path(sys.argv[2])
    missing = [str(p.relative_to(baseline)) for p in baseline.rglob("*.html") if not (root / p.relative_to(baseline)).exists()]
    assert not missing, missing

print("Bilingual site checks passed.")
