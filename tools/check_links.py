"""Check relative Markdown links in project docs.

Usage: python tools/check_links.py
Exit code 0 if all relative links resolve, 1 otherwise.
"""
import os
import re
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_DIRS = ["docs", "website", "shared", "server", "android", "desktop", "firmware"]
SCAN_FILES = ["README.md", "AGENTS.md", "CHANGELOG.md"]
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
SKIP_PREFIXES = ("http://", "https://", "mailto:", "#", "data:", "tel:")


def iter_markdown():
    for name in SCAN_FILES:
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            yield p
    for d in SCAN_DIRS:
        for dp, _, fs in os.walk(os.path.join(ROOT, d)):
            for f in fs:
                if f.endswith(".md"):
                    yield os.path.join(dp, f)


def main():
    broken = []
    checked = 0
    for md in iter_markdown():
        text = open(md, encoding="utf-8").read()
        # Ignore links inside fenced code blocks and inline code spans (examples/templates).
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        text = re.sub(r"`[^`\n]*`", "", text)
        for m in LINK_RE.finditer(text):
            raw = m.group(1).strip()
            if raw.startswith(SKIP_PREFIXES):
                continue
            target = raw.split("#", 1)[0].strip().strip("<>")
            if not target:
                continue
            target = urllib.parse.unquote(target)
            resolved = os.path.normpath(os.path.join(os.path.dirname(md), target.replace("/", os.sep)))
            checked += 1
            if not os.path.exists(resolved):
                broken.append((os.path.relpath(md, ROOT), raw))
    print(f"checked {checked} relative links in {len(list(iter_markdown()))} markdown files")
    for src, link in broken:
        print(f"BROKEN  {src}  ->  {link}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
