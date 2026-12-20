import os
import sys

sys.path.insert(0, r"D:\deepseekproject\Q1\.tools\pylib")
from pypdf import PdfReader

OUT = r"D:\deepseekproject\Q1\docs\research\sources\kebiao-2020-clean"

for f in sorted(os.listdir(OUT)):
    if not f.lower().endswith(".pdf"):
        continue
    path = os.path.join(OUT, f)
    reader = PdfReader(path)
    n = len(reader.pages)
    head = ""
    for page in reader.pages[:30]:
        head += page.extract_text() or ""
    target = None
    if "数学课程标准" in head or "数学学科核心素养" in head:
        target = "math-kebiao-2020"
    elif "物理课程标准" in head or "物理学科核心素养" in head:
        target = "physics-kebiao-2020"
    if not target:
        print("SKIP", f, "pages", n, "| head:", head[:100].replace("\n", " "))
        continue
    new_pdf = os.path.join(OUT, target + ".pdf")
    os.replace(path, new_pdf)
    old_txt = os.path.join(OUT, f[:-4] + ".txt")
    if os.path.exists(old_txt):
        os.replace(old_txt, os.path.join(OUT, target + ".txt"))
    print("RENAMED ->", target, "| pages", n, "| head:", head[:160].replace("\n", " "))
