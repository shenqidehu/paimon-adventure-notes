import os
import sys
import zipfile

sys.path.insert(0, r"D:\deepseekproject\Q1\.tools\pylib")
from pypdf import PdfReader

BASE = r"D:\deepseekproject\Q1\docs\research\sources"
ZIP_PATH = os.path.join(BASE, "moe-2020-kebiao.zip")
OUT = os.path.join(BASE, "kebiao-2020-clean")
os.makedirs(OUT, exist_ok=True)

with zipfile.ZipFile(ZIP_PATH) as z:
    for info in z.infolist():
        if info.is_dir():
            continue
        name = info.filename
        if not (info.flag_bits & 0x800):
            try:
                name = name.encode("cp437").decode("gbk")
            except Exception:
                pass
        fname = os.path.basename(name.replace("\\", "/"))
        target = os.path.join(OUT, fname)
        with z.open(info) as src, open(target, "wb") as dst:
            dst.write(src.read())

print("extracted files:")
for f in sorted(os.listdir(OUT)):
    print(" ", f)

for f in sorted(os.listdir(OUT)):
    if not f.lower().endswith(".pdf"):
        continue
    if "数学" not in f and "物理" not in f:
        continue
    path = os.path.join(OUT, f)
    reader = PdfReader(path)
    parts = []
    for i, page in enumerate(reader.pages):
        try:
            t = page.extract_text() or ""
        except Exception as exc:
            t = f"[extract error: {exc}]"
        parts.append(f"\n===== PAGE {i + 1} =====\n" + t)
    text = "".join(parts)
    out_txt = os.path.join(OUT, f[:-4] + ".txt")
    with open(out_txt, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"TEXT {f}: {len(reader.pages)} pages, {len(text)} chars -> {os.path.basename(out_txt)}")
