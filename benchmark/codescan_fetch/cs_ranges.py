import json
from remotezip import RemoteZip
url = "https://zenodo.org/api/records/10939237/files/codescan.zip/content"
with RemoteZip(url) as z:
    infos = z.infolist()
spans = {}
for i in infos:
    parts = i.filename.split("/")
    if len(parts) < 2:
        continue
    lang = parts[1]
    s = spans.setdefault(lang, [1 << 62, 0])
    s[0] = min(s[0], i.header_offset)
    s[1] = max(s[1], i.header_offset + 30 + len(i.filename.encode()) + 256 + i.compress_size)
for lang in ("Python", "JavaScript"):
    a, b = spans[lang]
    others = [l for l, (x, y) in spans.items() if l != lang and x < b and y > a]
    print(lang, a, b, round((b - a) / 1e6, 1), "MB", "overlaps:", others)
keep = ("img.png", "annotations.json", "info.json", "source.txt")
entries = [{"name": i.filename, "offset": i.header_offset, "size": i.compress_size,
            "method": i.compress_type} for i in infos
           if len(i.filename.split("/")) > 2 and i.filename.split("/")[1] in ("Python", "JavaScript")
           and i.filename.split("/")[-1] in keep]
json.dump({"spans": {l: spans[l] for l in ("Python", "JavaScript")}, "entries": entries},
          open("ranges.json", "w"))
print(len(entries), "entries; methods:", sorted({e["method"] for e in entries}))
