import json, os, struct, zlib
meta = json.load(open("ranges.json"))
spans = meta["spans"]
data = {lang: open(f"span_{lang}.bin", "rb").read() for lang in spans}
ok = bad = 0
for e in meta["entries"]:
    lang = e["name"].split("/")[1]
    buf, base = data[lang], spans[lang][0]
    off = e["offset"] - base
    sig, = struct.unpack("<I", buf[off:off + 4])
    if sig != 0x04034B50:
        bad += 1; continue
    n, m = struct.unpack("<HH", buf[off + 26:off + 30])
    start = off + 30 + n + m
    raw = buf[start:start + e["size"]]
    out = zlib.decompressobj(-15).decompress(raw) if e["method"] == 8 else raw
    os.makedirs(os.path.dirname(e["name"]), exist_ok=True)
    with open(e["name"], "wb") as f:
        f.write(out)
    ok += 1
print("unpacked", ok, "bad", bad)
