import re
import pathlib
s = pathlib.Path("java_viewer/src/main/java/org/weckg/GraphViewerApp.java").read_text(encoding="utf-8")
m = re.search(r"String html = (.*?);\n\n\s*html = html", s, re.S)
print("found", bool(m))
expr = m.group(1)
parts = re.findall(r'"""(.*?)"""', expr, re.S)
print("parts", len(parts))
for i, t in enumerate(parts, 1):
    print(i, "chars", len(t), "utf8", len(t.encode("utf-8")))
