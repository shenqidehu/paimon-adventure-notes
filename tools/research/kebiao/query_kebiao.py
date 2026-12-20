import os
import re
import sys

OUT = r"D:\deepseekproject\Q1\docs\research\sources\kebiao-2020-clean"


def find_txt(prefix):
    for f in os.listdir(OUT):
        if f.startswith(prefix) and f.endswith(".txt"):
            return os.path.join(OUT, f)
    raise FileNotFoundError(prefix)


def load_pages(path):
    text = open(path, encoding="utf-8").read()
    parts = re.split(r"===== PAGE (\d+) =====", text)
    pages = {}
    for i in range(1, len(parts), 2):
        pages[int(parts[i])] = parts[i + 1].strip()
    return pages


mode = sys.argv[1] if len(sys.argv) > 1 else "math"
path = find_txt("3." if mode == "math" else "8.")
pages = load_pages(path)
print("FILE", os.path.basename(path), "pages", len(pages))

if mode == "math":
    # 目录
    for n in range(1, 12):
        t = pages.get(n, "")
        if "目" in t and "录" in t:
            print(f"\n### PAGE {n} (目录)\n" + t[:1800])
    # 关键词定位
    for kw in ["数学学科核心素养主要包括", "学分与选课", "必修课程包括", "选择性必修课程包括", "选修课程包括", "必修课程内容", "选择性必修课程内容"]:
        hits = [n for n, t in pages.items() if kw in t]
        print(f"\nKW {kw!r}: pages {hits[:10]}")
    # 打印课程结构部分（找“三、课程结构”）
    for n, t in pages.items():
        if "课程结构" in t and ("设计依据" in t or "学分与选课" in t or "结构" in t[:80]):
            print(f"\n### PAGE {n} (结构) head:\n" + t[:1500])
            break
else:
    for kw in ["物理学科核心素养主要包括", "必修课程：每模块", "选择性必修课程：每模块", "选修课程：每模块"]:
        hits = [n for n, t in pages.items() if kw in t]
        print(f"\nKW {kw!r}: pages {hits[:10]}")
