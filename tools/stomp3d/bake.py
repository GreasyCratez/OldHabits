#!/usr/bin/env python3
"""Bake a stomp3d page: python tools/stomp3d/bake.py [--check | --draft]     (from the plugin's folder)

1. runs tools/make_skin.py --scene build/s3   (the plugin writes its scene and print)
2. runs Blender on it, one Blender at a time on this PC (a lock file: many agents may bake at once)
3. LEGIBILITY GATE: every printed word, live legend and value window is ray-cast from the camera; text that hardware hides,
   that is too small, that overlaps other text or that lacks contrast is listed. Hidden text is an error.
4. full bake: cuts the live parts out of the renders into tools/chassis/ (plate.png, patches, anchors.json)
--check: steps 1-3 without rendering (a few seconds). --draft: one quick picture, build/s3/out/draft.png.
MIT, (c) 2026 GreasyCratez.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
PROJ = os.path.dirname(TOOLS)
sys.path.insert(0, HERE)
import stomp3d  # noqa: E402

BLENDER = os.environ.get("BLENDER") or r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
LOCK = os.path.join(tempfile.gettempdir(), "stomp3d-blender.lock")


def lock():
    t0, told = time.time(), False
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return
        except (FileExistsError, PermissionError):
            try:
                if time.time() - os.path.getmtime(LOCK) > 900:        # a crashed bake
                    os.remove(LOCK)
                    continue
            except OSError:
                pass
            if not told:
                print("bake: waiting for another bake to finish", flush=True)
                told = True
            if time.time() - t0 > 3600:
                sys.exit("bake: waited an hour for %s" % LOCK)
            time.sleep(2)


def lum(c):
    v = [(x / 255) / 12.92 if x / 255 <= .04045 else ((x / 255 + .055) / 1.055) ** 2.4 for x in c[:3]]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def gate(job, picture):
    """Returns the number of errors; prints every finding."""
    sc = json.load(open(os.path.join(job, "scene.json"), encoding="utf-8"))
    an = json.load(open(os.path.join(job, "out", "anchors.json"), encoding="utf-8"))
    ch = stomp3d.Chassis(os.path.join(job, "out"))
    err = warn = 0
    for h in an["hidden_text"]:
        bad = h["part"] > .01
        err += bad
        print("  %s hidden: %-22r %3d %% behind %s at flat %s" % ("ERROR" if bad else "warn ", h["text"], h["part"] * 100, h["by"], [round(v) for v in h["box"]]))
    texts = sc["texts"]
    px = None
    if picture and os.path.exists(picture):
        px = np.asarray(Image.open(picture).convert("RGB"), np.float32)
    for t in texts:
        x0, y0, x1, y1 = t["box"]
        s = next(s for s in sc["slabs"] if s["id"] == t["slab"])["rect"]
        if x0 < s[0] + 6 or y0 < s[1] + 6 or x1 > s[0] + s[2] - 6 or y1 > s[1] + s[3] - 6:
            err += 1
            print("  ERROR off the edge: %r at flat %s" % (t["t"], [round(v) for v in t["box"]]))
        a, b = ch.at(x0, y0, t["slab"]), ch.at(x1, y1, t["slab"])
        scale = (b[0] - a[0]) / max(1e-6, x1 - x0)
        if t.get("size") and t["size"] * scale < stomp3d.MIN_TEXT - .6 and len(t["t"]) > 0:
            err += 1
            print("  ERROR too small: %r is %.1f px on the page (min %d)" % (t["t"], t["size"] * scale, stomp3d.MIN_TEXT))
        if t.get("need") and t["need"] > t["room"] - 6:
            err += 1
            print("  ERROR clipped: %r needs %.0f px, its cell has %d" % (t["t"], t["need"] + 6, t["room"]))
        if px is not None and t.get("fill"):
            r = px[max(0, int(a[1]) - 2):int(b[1]) + 3, max(0, int(a[0]) - 2):int(b[0]) + 3].reshape(-1, 3)
            if len(r):
                l = np.array([lum(c) for c in r])
                lo, hi = np.percentile(l, 4), np.percentile(l, 96)
                k = (hi + .05) / (lo + .05)
                if k < 4.0:
                    err += k < 3.0
                    warn += k >= 3.0
                    print("  %s low contrast: %r %.1f:1" % ("ERROR" if k < 3.0 else "warn ", t["t"], k))
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            p, q = a["box"], b["box"]
            ox, oy = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1])
            win = 2.5 if "value window" in (a["t"], b["t"]) else 0           # a window's rim stands proud of the face
            if ox > 1 and oy > -1.5 - win and a["slab"] == b["slab"] and not (a.get("need") and b.get("need") and oy <= 1):
                err += 1
                print("  ERROR %s: %r and %r at flat %d, %d" % ("overlap" if oy > 1 else "crowded",a["t"], b["t"], max(p[0], q[0]), max(p[1], q[1])))
    e = an["extent"]
    if e[0] < 12 or e[1] < 8 or e[2] > 1268 or e[3] > 622:
        err += 1
        print("  ERROR framing: the boxes reach", [round(v) for v in e], "- leave wood round them (camera zoom / sx / sy)")
    for st in {(k["style"], k["d"]) for k in an["knobs"].values()}:
        g = [k for k in an["knobs"].values() if (k["style"], k["d"]) == st]
        for n in ("ex", "ey", "ez"):
            v = np.array([[k[n][0] - k["c"][0], k[n][1] - k["c"][1]] for k in g])
            if n == "ez":
                v = v * max(z for _, z in g[0]["path"])
            if np.abs(v - v.mean(axis=0)).max() > 2.0:
                warn += 1
                print("  warn  pointer %s is %.1f px off on one %s knob" % (n, np.abs(v - v.mean(axis=0)).max(), st))
    print("legibility gate: %d texts, %d errors, %d warnings; boxes at %s" % (len(texts), err, warn, [round(v) for v in e]))
    return err


def cut(job, chassis):
    out = os.path.join(job, "out")
    sc = json.load(open(os.path.join(job, "scene.json"), encoding="utf-8"))
    an = json.load(open(os.path.join(out, "anchors.json"), encoding="utf-8"))
    pic = {f[:-4]: np.asarray(Image.open(os.path.join(out, f)).convert("RGB"), np.float32) for f in os.listdir(out) if f.endswith(".png") and f != "draft.png"}
    base = pic["base"]
    if os.path.isdir(chassis):
        shutil.rmtree(chassis)
    os.makedirs(chassis)
    Image.fromarray(base.astype(np.uint8)).save(os.path.join(chassis, "plate.png"), optimize=True)
    an["patches"] = {}
    ch = stomp3d.Chassis(out)
    an["texts"] = [[round(v, 1) for v in (*ch.at(*t["box"][:2], t["slab"]), *ch.at(*t["box"][2:], t["slab"]))] for t in sc["texts"] if not t.get("wide")]

    def strip(name, frames, cx, cy, w, h, glow=None, r=0):
        w, h = int(w), int(h)
        x0, y0 = max(0, int(round(cx - w / 2))), max(0, int(round(cy - h / 2)))
        w, h = min(w, 1280 - x0), min(h, 628 - y0)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        fe = np.clip((np.minimum(np.minimum(xx, w - 1 - xx), np.minimum(yy, h - 1 - yy)) + .5) / 6.0, 0, 1)
        im = Image.new("RGBA", (w, h * len(frames)))
        for i, f in enumerate(frames):
            p = f[y0:y0 + h, x0:x0 + w]
            # only what differs from the plate is kept: neighbours and print under the patch stay the plate's own
            dif = np.abs(p - base[y0:y0 + h, x0:x0 + w]).max(axis=2)
            al = np.clip((dif - 3) / 9, 0, 1)
            m = Image.fromarray((al * 255).astype(np.uint8))
            from PIL import ImageFilter
            m = m.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
            al = np.asarray(m, np.float32) / 255 * fe
            if glow and i:                                            # the light a camera sees round a lit LED
                dist = np.hypot(xx + x0 - cx, yy + y0 - cy) / r
                g = (np.exp(-(np.maximum(dist - .7, 0) / 1.15) ** 2) * .62 * (dist > .9) * fe)[..., None]
                p = p + g * np.array(glow[i - 1], np.float32) * (1 - p / 255)
                al = np.maximum(al, np.clip(g[..., 0] * 3, 0, 1) * fe)
            im.paste(Image.fromarray(np.dstack([np.clip(p, 0, 255), al * 255]).astype(np.uint8), "RGBA"), (0, i * h))
        fn = name.replace(" ", "_").replace("/", "-").lower() + ".png"
        im.save(os.path.join(chassis, fn), optimize=True)
        an["patches"][name] = dict(file=fn, frames=len(frames), box=[x0, y0, w, h])

    for t in sc["toggles"]:
        c = an["toggles"][t["id"]]
        s = t.get("s", 1.0)
        strip("tog_" + t["id"], [pic["bat%d" % k] for k in range(len(t["pos"]))], c[0], c[1] - 6 * s, 92 * s, 72 * s)
    for q in sc["leds"]:
        r = q.get("r", 8.5)
        strip("led_" + q["id"], [base] + [pic["lit%d" % (k + 1)] for k in range(len(q["colors"]))], *an["leds"][q["id"]], r * 7.5, r * 7.5, q["colors"], r)
    for q in sc["keys"]:
        w, h = (q["d"], q["d"]) if "d" in q else (q["w"], q["h"])
        strip("key_" + q["id"], [base, pic["lit1"]], *an["keys"][q["id"]], w * .95 + 26, h * .95 + 30)
    for q in sc["faders"]:
        f = an["faders"][q["id"]]
        cx, cy = (f["top"][0] + f["bottom"][0]) / 2, (f["top"][1] + f["bottom"][1]) / 2
        strip("fad_" + q["id"], [pic["bat0"]], cx + 3, cy + 6, q["w"] + 34, q["h"] + 46)
    json.dump(an, open(os.path.join(chassis, "anchors.json"), "w", encoding="utf-8"), indent=1)


def main():
    job = os.path.join(PROJ, "build", "s3")
    os.makedirs(os.path.join(job, "out"), exist_ok=True)
    desk = os.path.join(tempfile.gettempdir(), "stomp3d-desk")          # drawn once, shared by every plugin
    params = os.path.join(PROJ, "build", "params.json")
    subprocess.check_call([sys.executable, os.path.join(TOOLS, "make_skin.py"), params, os.path.join(job, "unused"), "--scene", job])
    if not os.path.exists(os.path.join(desk, "desk_height.png")):
        tmp = desk + ".%d" % os.getpid()
        os.makedirs(tmp, exist_ok=True)
        subprocess.check_call([sys.executable, os.path.join(HERE, "desk_wood.py"), "--out", tmp])
        try:
            os.rename(tmp, desk)
        except OSError:
            pass                                                    # another bake finished it first
    mode = [a for a in sys.argv[1:] if a in ("--check", "--draft")]
    log = os.path.join(job, "blender.log")
    if "--check" not in mode:
        lock()
    try:
        t0 = time.time()
        with open(log, "w", encoding="utf-8") as f:
            subprocess.call([BLENDER, "-b", "--python-exit-code", "3", "-P", os.path.join(HERE, "s3_bake.py"), "--", job, "--desk=" + desk] + mode, stdout=f, stderr=subprocess.STDOUT)
        txt = open(log, encoding="utf-8", errors="replace").read()
        if "S3 EXTENT" not in txt or "Traceback" in txt or "Error:" in txt.split("S3 EXTENT")[-1]:
            sys.exit("bake: Blender failed, see %s\n%s" % (log, txt[-2500:]))
    finally:
        if "--check" not in mode and os.path.exists(LOCK):
            os.remove(LOCK)
    print("blender: %.0f s" % (time.time() - t0))
    errs = gate(job, None if "--check" in mode else os.path.join(job, "out", "base.png"))
    if not mode:
        cut(job, os.path.join(TOOLS, "chassis"))
        print("chassis written: tools/chassis/")
    elif "--draft" in mode:
        print("look at build/s3/out/draft.png")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
