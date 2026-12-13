"""
Builds pencil-rings.html — one self-contained file of rings.html that opens in any modern browser,
straight from disk (double-click), no server and no internet needed.

  python3 build_standalone.py            # newest recording (data/index.json)
  python3 build_standalone.py FILE.csv   # a specific recording from data/

What goes inside the file:
  - the recording, already reduced to the 0.25 s points the page draws (same filtering as rings.html)
  - the "סקיצות" marks of that day
  - three.js r160 and the add-ons the page uses, as embedded modules
    (downloaded once into .vendor_three/ and reused)
"""
import base64, csv, json, math, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = 0.25
THREE = "https://cdn.jsdelivr.net/npm/three@0.160.0/"
VENDOR = os.path.join(HERE, ".vendor_three")
ENTRY_ADDONS = [
    "postprocessing/EffectComposer.js", "postprocessing/RenderPass.js", "postprocessing/BokehPass.js",
    "postprocessing/OutputPass.js", "renderers/CSS2DRenderer.js", "controls/OrbitControls.js",
]


# ---------- recording → embedded points (mirrors parse() in rings.html) ----------
def bins_from_csv(path):
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    h = rows[0]
    I = {k: h.index(k) for k in ("pc_time", "mb_ms", "ax", "ay", "az", "sound", "rssi")}
    day = rows[1][I["pc_time"]][:10]
    out, cur, prev, pT, pM, bad, t0 = [], None, None, None, None, 0, None
    for p in rows[1:]:
        if len(p) < 7:
            continue
        try:
            st = p[I["pc_time"]]
            t = int(st[11:13]) * 3600 + int(st[14:16]) * 60 + float(st[17:])   # seconds of the day
            m, x, y, z, r = (float(p[I[k]]) for k in ("mb_ms", "ax", "ay", "az", "rssi"))
        except ValueError:
            continue
        ok = pT is None or t - pT > 2 or abs((m - pM) / 1000 - (t - pT)) < 1
        bad = 0 if ok else bad + 1
        if bad > 5:
            ok = True
        if not ok or not max(abs(x), abs(y), abs(z)) < 4000 or r > -20 or r < -110:
            continue
        pT, pM = t, m
        if t0 is None:
            t0 = t
        k = math.floor((t - t0) / BIN)
        if cur is None or cur["k"] != k:
            cur = {"k": k, "n": 0, "e": 0.0, "e2": 0.0, "s": 0.0}
            out.append(cur)
        d = math.dist((x, y, z), prev[1:]) if prev and t - prev[0] < 1.5 else 0.0
        cur["n"] += 1; cur["e"] += d; cur["e2"] += d * d
        try:
            cur["s"] += float(p[I["sound"]]) or 0
        except ValueError:
            pass
        prev = (t, x, y, z)
    emb = {"day": day, "t0": round(t0, 3), "file": os.path.basename(path), "k": [], "e": [], "r": [], "s": []}
    for b in out:
        e = b["e"] / b["n"]
        emb["k"].append(b["k"])
        emb["e"].append(round(e, 1))
        emb["r"].append(round(math.sqrt(max(0, b["e2"] / b["n"] - e * e)), 1))
        emb["s"].append(round(b["s"] / b["n"], 1))
    return emb


def sketch_marks(day):
    path = os.path.join(HERE, "data", f"marks_{day}.csv")
    if not os.path.exists(path):
        return []
    sod = lambda s: int(s[11:13]) * 3600 + int(s[14:16]) * 60 + float(s[17:])
    out, open_ = [], {}
    with open(path, newline="") as f:
        for row in list(csv.reader(f))[1:]:
            if len(row) < 3 or "סקיצ" not in row[2]:
                continue
            if row[1] == "start":
                open_[row[2]] = sod(row[0])
            elif row[2] in open_:
                out.append([open_.pop(row[2]), sod(row[0])])
    return out


# ---------- three.js as embedded modules ----------
def fetch(rel):
    local = os.path.join(VENDOR, rel)
    if not os.path.exists(local):
        os.makedirs(os.path.dirname(local), exist_ok=True)
        # curl, because the python.org build of Python on macOS often lacks root certificates
        subprocess.run(["curl", "-fsSL", "-o", local, THREE + rel], check=True)
    with open(local, encoding="utf-8") as f:
        return f.read()


SPEC = re.compile(r"""(\bfrom\s*|\bimport\s*\(?\s*)(['"])([^'"]+)\2""")


def data_url(code):
    return "data:text/javascript;base64," + base64.b64encode(code.encode("utf-8")).decode("ascii")


def three_importmap():
    imports = {"three": data_url(fetch("build/three.module.js"))}
    todo, done = list(ENTRY_ADDONS), set()
    while todo:
        rel = todo.pop()
        if rel in done:
            continue
        done.add(rel)
        code = fetch("examples/jsm/" + rel)

        def repl(m):
            spec = m.group(3)
            if spec.startswith("."):          # relative import → bare name the import map knows
                target = os.path.normpath(os.path.join(os.path.dirname(rel), spec)).replace(os.sep, "/")
                todo.append(target)
                spec = "three/addons/" + target
            return m.group(1) + m.group(2) + spec + m.group(2)

        imports["three/addons/" + rel] = data_url(SPEC.sub(repl, code))
    return {"imports": imports}


def main():
    if len(sys.argv) > 1:
        name = os.path.basename(sys.argv[1])
    else:
        with open(os.path.join(HERE, "data", "index.json")) as f:
            name = json.load(f)["files"][-1]
    emb = bins_from_csv(os.path.join(HERE, "data", name))
    emb["marks"] = sketch_marks(emb["day"])

    with open(os.path.join(HERE, "rings.html"), encoding="utf-8") as f:
        page = f.read()
    page, n = re.subn(r'<script type="importmap">.*?</script>',
                      lambda _: '<script type="importmap">\n' + json.dumps(three_importmap()) + "\n</script>",
                      page, count=1, flags=re.S)
    assert n == 1, "importmap not found in rings.html"
    embed = "<script>window.PENCIL_EMBED = " + json.dumps(emb, separators=(",", ":"), ensure_ascii=False) + ";</script>\n"
    page = page.replace('<script type="module">', embed + '<script type="module">', 1)

    out = os.path.join(HERE, "pencil-rings.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"{out}  ·  {os.path.getsize(out) / 1e6:.1f} MB  ·  {len(emb['k'])} points from {name}")


if __name__ == "__main__":
    main()
