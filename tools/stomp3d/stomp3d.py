"""stomp3d: one kit for every Chase-Bliss-style GreasyCratez pedal page (pedal + hidden panel, baked in 3D).

THE IDEA: a skin keeps its flat 1280 x 628 layout table exactly as it is (same positions, same order, same Q-Links).
This module turns that table into a Blender scene, and after the bake maps every flat position to where it landed on the
screen. Used from a plugin's make_skin.py; copy the whole folder to <plugin>/tools/stomp3d/. How to: README.md here.

    sc = stomp3d.Scene(slabs=[...], styles={...})        describe the boxes and knob types (flat page pixels)
    pr = sc.print                                        draw the artwork: pr.text(...), pr.d.line(...), pr.layer(...)
    sc.knob(...); sc.toggle(...); sc.led(...); ...       the hardware
    sc.export(job)                                       make_skin.py --scene  ->  tools/stomp3d/bake.py runs Blender
    ch = stomp3d.Chassis(HERE + "/chassis")              afterwards: ch.background(), ch.at(slab, x, y), ch.knob_cell(...)
MIT, (c) 2026 GreasyCratez.
"""
import json
import math
import os

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, HT = 1280, 628
K = 4                       # print pixels per flat page pixel
SS = 4
MIN_TEXT = 16               # px, printed text on the finished page
CAMERA = {"tilt": 13.0, "dist": 34.0, "zoom": 0.94, "sx": 0.0, "sy": -0.012}


def rgba(c, a=255):
    return tuple(c[:3]) + ((c[3] if len(c) > 3 else a),)


class ScaledDraw:
    """ImageDraw in flat page coordinates on a K-times larger canvas."""

    def __init__(self, im):
        self._d = ImageDraw.Draw(im)

    @staticmethod
    def _s(xy):
        if xy and isinstance(xy[0], (tuple, list)):
            return [(p[0] * K, p[1] * K) for p in xy]
        return [v * K for v in xy]

    def line(self, xy, fill, width=1, joint="curve", caps=True):
        p = self._s(xy)
        w = max(1, int(round(width * K)))
        self._d.line(p, fill=fill, width=w, joint=joint)
        if caps and w > 3:
            q = p if isinstance(p[0], tuple) else [(p[0], p[1]), (p[-2], p[-1])]
            for x, y in (q[0], q[-1]):
                self._d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=fill)

    def _shape(self, fn, xy, fill, outline, width, **kw):
        getattr(self._d, fn)(self._s(xy), fill=fill, outline=outline, width=max(1, int(round(width * K))), **kw)

    def ellipse(self, xy, fill=None, outline=None, width=1):
        self._shape("ellipse", xy, fill, outline, width)

    def rectangle(self, xy, fill=None, outline=None, width=1):
        self._shape("rectangle", xy, fill, outline, width)

    def rounded_rectangle(self, xy, radius=0, fill=None, outline=None, width=1):
        self._shape("rounded_rectangle", xy, fill, outline, width, radius=radius * K)

    def polygon(self, xy, fill=None, outline=None, width=1):
        self._shape("polygon", xy, fill, outline, width)

    def arc(self, xy, start, end, fill=None, width=1):
        self._d.arc(self._s(xy), start, end, fill=fill, width=max(1, int(round(width * K))))

    def pieslice(self, xy, start, end, fill=None, outline=None, width=1):
        self._d.pieslice(self._s(xy), start, end, fill=fill, outline=outline, width=max(1, int(round(width * K))))


class Print:
    """The artwork for all slabs, one transparent page-size canvas (enamel shows where nothing is printed).
    .im the ink, .foil metallic ink (gold, copper, silver), .relief grey 128 = flat, white = raised, black = sunk."""

    def __init__(self, sc):
        self.sc = sc
        self.im = Image.new("RGBA", (W * K, HT * K), (0, 0, 0, 0))
        self.foil = None
        self.relief = None
        self.d = ScaledDraw(self.im)
        self.texts = []

    def layer(self, opacity=1.0, blur=0.0, mask=None, foil=False):
        """with pr.layer(opacity=.4) as d: draw translucent / blurred / masked art in flat coordinates, blended properly."""
        return _Layer(self, opacity, blur, mask, foil)

    def paste(self, art, x, y, foil=False):
        """An RGBA picture drawn at K x its flat size, its top left at flat (x, y)."""
        dst = self._foil() if foil else self.im
        dst.alpha_composite(art, (int(round(x * K)), int(round(y * K))))

    def _foil(self):
        if self.foil is None:
            self.foil = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        return self.foil

    def raise_mask(self, mask, amount=90, soften=1.2):
        """Emboss: mask = "L" page-size canvas (W*K x HT*K); amount +/-127 (minus = engraved)."""
        if self.relief is None:
            self.relief = Image.new("L", self.im.size, 128)
        self.relief.paste(max(0, min(255, 128 + amount)), (0, 0), mask)
        self.relief = self.relief.filter(ImageFilter.GaussianBlur(soften * K / 4))

    def text(self, xy, s, path, size, fill, track=1.5, anchor="mm", angle=0, variation=None, foil=False, check=True, wide=False):
        """Letter-spaced text, size in flat px (cap centre on xy). angle 90 reads bottom to top. Remembered for the check
        (wide: see note())."""
        f = ImageFont.truetype(path, int(round(size * K)))
        if variation:
            f.set_variation_by_name(variation)
        ws = [f.getlength(c) for c in s]
        tot = sum(ws) + track * K * (len(s) - 1)
        cap = f.getbbox("H")
        ch = cap[3] - cap[1]
        pad = int(size * K * .5)
        im = Image.new("RGBA", (int(tot) + 2 * pad, int(ch + 2 * pad)), tuple(fill[:3]) + (0,))
        d = ImageDraw.Draw(im)
        x = pad
        for c, w in zip(s, ws):
            d.text((x, pad - cap[1]), c, font=f, fill=rgba(fill))
            x += w + track * K
        if angle:
            im = im.rotate(angle, expand=True, resample=Image.BICUBIC)
        w, h = (tot / K, ch / K) if angle % 180 == 0 else (ch / K, tot / K)
        cx = xy[0] + {"m": 0, "l": w / 2, "r": -w / 2}[anchor[0]]
        cy = xy[1]
        self.paste(im, cx - im.width / K / 2, cy - im.height / K / 2, foil)
        if check:
            self.note(s, (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), size, fill, wide)
        return w

    def mark(self, gc_mark, x, y, w, fill, foil=False):
        """The Greasy.wtf mark (pass the plugin's gc_mark module), centred on flat x, y, w px wide (60 or more)."""
        m = gc_mark.mask(w * K)
        ink = Image.new("RGBA", m.size, tuple(fill[:3]) + (255,))
        ink.putalpha(m)
        h = m.height / K
        self.paste(ink, x - w / 2, y - h / 2, foil)
        self.note("Greasy.wtf mark", (x - w / 2, y - h / 2, x + w / 2, y + h / 2), None, fill)

    def arc_text(self, cx, cy, r, mid_deg, s, path, size, fill, track=1.0, inward=False):
        """Text on a circle; mid_deg clockwise from 12 o'clock; inward=True reads along the bottom of the circle."""
        f = ImageFont.truetype(path, int(round(size * K)))
        ws = [f.getlength(c) / K for c in s]
        tot = sum(ws) + track * (len(s) - 1)
        sgn = -1 if inward else 1
        a = math.radians(mid_deg) - sgn * tot / 2 / r
        for c, w in zip(s, ws):
            aa = a + sgn * w / 2 / r
            g = Image.new("RGBA", (int(size * K * 2),) * 2, tuple(fill[:3]) + (0,))
            ImageDraw.Draw(g).text((g.width / 2, g.height / 2), c, font=f, fill=rgba(fill), anchor="mm")
            g = g.rotate(-math.degrees(aa) + (180 if inward else 0), resample=Image.BICUBIC)
            x, y = cx + r * math.sin(aa), cy - r * math.cos(aa)
            self.paste(g, x - size, y - size)
            self.note(c, (x - w / 2, y - size * .36, x + w / 2, y + size * .36), size, fill)
            a += sgn * (w + track) / r

    def note(self, s, box, size=None, fill=None, wide=False):
        """Register something that must stay readable (an icon, a scale mark, a hand-drawn word). wide=True: a wordmark that
        spans several Q-Link strips; every legibility check still applies, but Q-Link frames may cross it."""
        slab = self.sc.slab_at((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        self.texts.append(dict(t=s, slab=slab, box=[round(v, 2) for v in box], size=size, fill=list(fill[:3]) if fill else None, wide=wide))


class _Layer:
    def __init__(self, pr, op, blur, mask, foil):
        self.a = (pr, op, blur, mask, foil)

    def __enter__(self):
        self.im = Image.new("RGBA", (W * K, HT * K), (0, 0, 0, 0))
        d = ScaledDraw(self.im)
        d.im = self.im
        return d

    def __exit__(self, *e):
        pr, op, blur, mask, foil = self.a
        im = self.im
        if blur:
            im = im.filter(ImageFilter.GaussianBlur(blur * K))
        if op < 1 or mask is not None:
            al = im.getchannel("A").point(lambda v: int(v * op))
            im.putalpha(ImageChops.multiply(al, mask) if mask is not None else al)
        (pr._foil() if foil else pr.im).alpha_composite(im)


class Scene:
    def __init__(self, slabs, styles, camera=None, **opts):
        """slabs: dict(id, rect [x, y, w, h], height in, color, color2, finish powder|gloss|satin|flake|hammer|brushed,
        jacks [[-1|1, y]], dips [[x0, x1]], radius). styles: name -> dict(shape dome|spun|fluted|ring, height, skirt, cap_color,
        cap, metal). opts: key (light level), desk_value, samples."""
        self.j = dict(slabs=slabs, styles=styles, camera={**CAMERA, **(camera or {})}, knobs=[], toggles=[], stomps=[], leds=[], keys=[],
                      windows=[], faders=[], **opts)
        self.extra = []
        self.print = Print(self)

    def slab_at(self, x, y):
        for s in self.j["slabs"]:
            a, b, w, h = s["rect"]
            if a <= x <= a + w and b <= y <= b + h:
                return s["id"]
        raise SystemExit("stomp3d: (%d, %d) is on no slab" % (x, y))

    def _add(self, kind, id, x, y, kw):
        if any(o["id"] == id for o in self.j[kind]):
            raise SystemExit("stomp3d: two %s called %r" % (kind, id))
        self.j[kind].append(dict(id=id, x=x, y=y, slab=self.slab_at(x, y), **kw))

    def knob(self, id, x, y, d, style): self._add("knobs", id, x, y, dict(d=d, style=style))
    def toggle(self, id, x, y, pos=(-1, 0, 1), s=1.0): self._add("toggles", id, x, y, dict(pos=list(pos), s=s))
    def stomp(self, id, x, y, d=72, **kw): self._add("stomps", id, x, y, dict(d=d, **kw))
    def led(self, id, x, y, colors, r=8.5): self._add("leds", id, x, y, dict(colors=[list(c) for c in colors], r=r))
    def key(self, id, x, y, color, lit, **kw): self._add("keys", id, x, y, dict(color=color, lit=lit, **kw))
    def fader(self, id, x, y0, y1, w, h, color, line, **kw): self._add("faders", id, x, (y0 + y1) / 2, dict(y0=y0, y1=y1, w=w, h=h, color=color, line=line, **kw))

    def window(self, x, y, w, h, color, **kw):
        """A glass window for a live value; the value's text is checked like print."""
        self.j["windows"].append(dict(x=x, y=y, w=w, h=h, color=color, slab=self.slab_at(x, y), **kw))
        self.extra.append(dict(t="value window", slab=self.slab_at(x, y), box=[x - w / 2, y - h / 2, x + w / 2, y + h / 2], size=22, fill=None))

    def live(self, name, x, y, w, h, size=None, need=None):
        """A live label or lit legend drawn over the page (flat top left + size): checked for being hidden."""
        self.extra.append(dict(t=name, slab=self.slab_at(x + w / 2, y + h / 2), box=[x, y, x + w, y + h], size=size, fill=None, need=need, room=max(w, h)))

    def export(self, job):
        os.makedirs(job, exist_ok=True)
        for n in ("foil.png", "relief.png"):
            if os.path.exists(os.path.join(job, n)):
                os.remove(os.path.join(job, n))
        self.print.im.save(os.path.join(job, "print.png"), compress_level=1)
        if self.print.foil:
            self.print.foil.save(os.path.join(job, "foil.png"), compress_level=1)
        if self.print.relief:
            self.print.relief.save(os.path.join(job, "relief.png"), compress_level=1)
        self.j["texts"] = self.print.texts + self.extra
        with open(os.path.join(job, "scene.json"), "w", encoding="utf-8") as f:
            json.dump(self.j, f, indent=1)


def text_width(path, size, s, track=1.2):
    """Width in px of letter-spaced text (pass it as need= to Scene.live so a clipped legend is caught)."""
    f = ImageFont.truetype(path, size)
    return sum(f.getlength(c) for c in s) + track * (len(s) - 1)


def downsample(im, w, h):
    return im.resize((w, h), Image.LANCZOS)


class Chassis:
    """The baked results in tools/chassis/ (written by bake.py), read by make_skin.py. Needs no Blender."""

    def __init__(self, path):
        self.path = path
        with open(os.path.join(path, "anchors.json"), encoding="utf-8") as f:
            self.a = json.load(f)
        self.h = {k: self._homography(v) for k, v in self.a["slabs"].items()}

    @staticmethod
    def _homography(s):
        x, y, w, h = s["rect"]
        a, b = [], []
        for (u, v), (p, q) in zip(((x, y), (x + w, y), (x + w, y + h), (x, y + h)), s["quad"]):
            a += [[u, v, 1, 0, 0, 0, -u * p, -v * p], [0, 0, 0, u, v, 1, -u * q, -v * q]]
            b += [p, q]
        return np.append(np.linalg.solve(np.array(a, float), np.array(b, float)), 1).reshape(3, 3)

    def slab_at(self, x, y):
        for k, s in self.a["slabs"].items():
            a, b, w, h = s["rect"]
            if a <= x <= a + w and b <= y <= b + h:
                return k
        raise SystemExit("stomp3d: (%d, %d) is on no slab" % (x, y))

    def at(self, x, y, slab=None):
        """Flat page position (on a slab's top) -> screen pixels (floats)."""
        p = self.h[slab or self.slab_at(x, y)] @ (x, y, 1.0)
        return float(p[0] / p[2]), float(p[1] / p[2])

    def rect(self, x, y, w, h):
        """A flat rectangle -> the upright screen rectangle [x, y, w, h] around it (touch cells, Q-Link frames)."""
        s = self.slab_at(x + w / 2, y + h / 2)
        p = [self.at(u, v, s) for u in (x, x + w) for v in (y, y + h)]
        x0, y0 = min(q[0] for q in p), min(q[1] for q in p)
        return [int(round(x0)), int(round(y0)), int(round(max(q[0] for q in p) - x0)), int(round(max(q[1] for q in p) - y0))]

    def centred(self, x, y, w, h):
        """A w x h picture centred on a flat position: its screen top left. For legends and labels (no stretching)."""
        u, v = self.at(x, y)
        return int(round(u - w / 2)), int(round(v - h / 2))

    def img(self, name):
        return Image.open(os.path.join(self.path, name)).convert("RGBA")

    def background(self):
        return self.img("plate.png")

    def patch(self, kind, id):
        """A baked live part: (film strip, frames, [x, y, w, h] on the screen). kind = tog | led | key.
        led: frame 0 = dark, then its colours; key: 0 = unlit, 1 = lit; tog: its positions in order."""
        p = self.a["patches"]["%s_%s" % (kind, id)]
        return self.img(p["file"]), p["frames"], p["box"]

    # knobs --------------------------------------------------------------------------------------------------------
    def pointer_strip(self, style, d, color=(255, 255, 255), width=4.6, edge=(20, 14, 20, 200), size=None, frames=127, sweep=300.0,
                      r0=0.0, r1=99.0, glow=None):
        """The live pointer line for every knob of one style and diameter (one shared strip: less memory on the MPC). It
        follows the knob's own profile, over the edge and down the side that faces the camera. r0 / r1 trim it, in radii."""
        ks = [k for k in self.a["knobs"].values() if k["style"] == style and k["d"] == d]
        if not ks:
            raise SystemExit("stomp3d: no %s knob of %s px in the scene" % (style, d))
        v = {n: np.mean([[k[n][0] - k["c"][0], k[n][1] - k["c"][1]] for k in ks], axis=0) for n in ("ex", "ey", "ez")}
        size = size or self.knob_size(d)
        c = size / 2.0
        path = [p for p in ks[0]["path"] if p[0] <= r1]
        fine = []
        for (ra, za), (rb, zb) in zip(path, path[1:]):
            wall = abs(zb - za) > abs(rb - ra)
            for i in range(9):
                t = i / 8
                r = ra + (rb - ra) * t
                if r >= r0:
                    fine.append((r, za + (zb - za) * t, wall))
        strip = Image.new("RGBA", (size, size * frames), (0, 0, 0, 0))
        for fi in range(frames):
            ang = math.radians(-sweep / 2 + sweep * fi / (frames - 1))
            sn, cs = math.sin(ang), math.cos(ang)
            pts = [((c + v["ex"][0] * r * sn + v["ey"][0] * r * cs + v["ez"][0] * z) * SS, (c + v["ex"][1] * r * sn + v["ey"][1] * r * cs + v["ez"][1] * z) * SS)
                   for r, z, wall in fine if not wall or cs < -0.05]
            im = Image.new("RGBA", (size * SS,) * 2, tuple(color[:3]) + (0,))
            dr = ImageDraw.Draw(im)
            for wd, col in ((width + 2.4, edge), (width, rgba(color))):
                if col is None:
                    continue
                w_ = int(wd * SS)
                dr.line(pts, fill=col, width=w_, joint="curve")
                for x, y in (pts[0], pts[-1]):
                    dr.ellipse([x - w_ / 2, y - w_ / 2, x + w_ / 2, y + w_ / 2], fill=col)
            if glow:
                g = im.filter(ImageFilter.GaussianBlur(5 * SS))
                g.paste(Image.new("RGBA", g.size, rgba(glow)), (0, 0), g.getchannel("A"))
                g.alpha_composite(im)
                im = g
            strip.paste(downsample(im, size, size), (0, fi * size))
        return strip

    @staticmethod
    def knob_size(d):
        return int(math.ceil(d / 2.0)) * 2

    def knob_at(self, id):
        """Screen centre of a knob's top: where its pointer strip is centred."""
        return self.a["knobs"][id]["c"]

    def knob_cell(self, id, vx, vy, vw, vh, size=None, pad=4):
        """One touch cell round a knob and its value window (flat centre + size). Returns dict(cell=[x, y, w, h] on the screen,
        knob=[x, y, w, h] and value=[x, y, w, h] inside the cell)."""
        size = size or self.knob_size(self.a["knobs"][id]["d"])
        kx, ky = (int(round(v)) - size // 2 for v in self.knob_at(id))
        tx, ty = self.centred(vx, vy, vw, vh)
        x0, y0 = min(kx, tx) - pad, max(0, min(ky, ty))
        x1, y1 = max(kx + size, tx + vw) + pad, max(ky + size, ty + vh)
        return dict(cell=[x0, y0, x1 - x0, y1 - y0], knob=[kx - x0, ky - y0, size, size], value=[tx - x0, ty - y0, vw, vh])

    def text_on_key(self, id, lines, path, sizes, off, on, dy=0):
        """The key's strip with its words on the cap: lines = ["FREEZE"] or ["ONE-SHOT", "play it once"]."""
        strip, n, box = self.patch("key", id)
        kx, ky = self.a["keys"][id]
        h = box[3]
        for k, col in ((0, off), (1, on)):
            big = Image.new("RGBA", (box[2] * SS, h * SS), tuple(col[:3]) + (0,))
            d = ImageDraw.Draw(big)
            tot = sum(sizes) * 1.05
            y = (ky - box[1]) + dy - tot / 2
            for s, sz in zip(lines, sizes):
                f = ImageFont.truetype(path, int(sz * SS))
                d.text(((kx - box[0]) * SS, (y + sz * .5) * SS), s, font=f, fill=rgba(col), anchor="mm")
                y += sz * 1.05
            strip.alpha_composite(downsample(big, box[2], h), (0, k * h))
        return strip, n, box


def legend(text, on, w, h, path, size, fg, hi, on_fg=(255, 255, 255), rotated=False, track=1.2, outline=None):
    """A printed choice that lights up when it is selected: a smooth pill behind its word. Returns a w x h picture."""
    lw, lh = (h, w) if rotated else (w, h)
    im = Image.new("RGBA", (lw * SS, lh * SS), tuple(hi if on else fg)[:3] + (0,))
    d = ImageDraw.Draw(im)
    if on:
        d.rounded_rectangle([SS, SS, lw * SS - SS - 1, lh * SS - SS - 1], radius=min(lw, lh) * SS / 2 - SS, fill=rgba(hi), outline=outline, width=int(1.4 * SS))
    f = ImageFont.truetype(path, int(size * SS))
    x = (lw * SS - text_width(path, int(size * SS), text, track * SS)) / 2
    for c in text:
        d.text((x, lh * SS / 2 + size * SS * .35), c, font=f, fill=rgba(on_fg if on else fg), anchor="ls")
        x += f.getlength(c) + track * SS
    im = downsample(im, lw, lh)
    return im.transpose(Image.ROTATE_90) if rotated else im


def frame(strip, k, n):
    h = strip.height // n
    return strip.crop((0, k * h, strip.width, (k + 1) * h))
