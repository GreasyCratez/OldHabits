"""Old Habits' PEDAL / HIDDEN page as a stomp3d scene (0.3.0): the artwork, the hardware, in the flat page's own positions.
The yellow pedal with its patch cables and candy lettering and the navy hidden-options panel lie side by side on the desk.
make_skin.py --scene exports it, tools/stomp3d/bake.py bakes it into tools/chassis/. MIT, (c) 2026 GreasyCratez.
"""
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "stomp3d"))
import stomp3d  # noqa: E402
import gc_mark  # noqa: E402
import skin  # noqa: E402

K = stomp3d.K
SEMI = os.path.join(HERE, "fonts", "BarlowSemiCondensed-SemiBold.ttf")

FACE = (10, 6, 612, 616)
HID = (658, 6, 612, 616)
STRIP = 204
# the pedal
K1Y, K2Y, KNOB = 66, 229, 82
NAME_DY, WIN_DY = 51, 79                 # printed name / value window centres below a knob's centre
WIN_W, WIN_H = 108, 27
TOG_Y, LEG_Y = 376, 419                  # MODIFIER / BANK / ROUTING and the words under them
LET_Y = 463                              # OLD HABITS, centre line
LED_Y, FS_Y, FS = 512, 574, 64
LIVE_Y, PRE_Y = 539, 575
PILL_W, PILL_H = 56, 28                  # SCAN, CLEAR, LOOP beside the footswitches
PILLS = {"SCAN": (45, 557), "CLEAR": (45, 592), "LOOP": (587, 557)}
# the hidden panel
HK1Y, HKNOB = 83, 72
HNAME_DY, HWIN_DY, HWIN_H = 46, 72, 25
HTOG1_Y, HTOG2_Y, HLEG_DY = 249, 379, 43
KEY_Y = 552

YEL, YEL_LO = (248, 202, 44), (230, 168, 18)
NAVY = (15, 21, 56)
INK = (4, 7, 30)                         # words on the yellow: the lights lift it to the same navy
SHEATH = (255, 246, 222)
BLUE = ((14, 74, 142), (44, 146, 226), (150, 214, 255))       # a cable's shade, body and light
RED = ((136, 22, 30), (226, 60, 54), (255, 160, 142))
CREAM = ((196, 176, 132), (255, 244, 214), (255, 255, 248))
PINK = ((0.0, (255, 152, 192)), (.42, (252, 108, 166)), (1.0, (226, 62, 132)))
HID_C, HID_LO = (32, 42, 88), (16, 22, 54)
HTEXT = (232, 240, 255)
HLINE = (154, 188, 246)


def cx(panel, col):
    return panel[0] + STRIP // 2 + STRIP * col


# --- cables ------------------------------------------------------------------------------------------------------------
def bend(points, r, steps=14):
    """A polyline with rounded corners."""
    out = [points[0]]
    for i0, (p0, p1, p2) in enumerate(zip(points, points[1:], points[2:])):
        l1, l2 = math.dist(p0, p1), math.dist(p1, p2)
        rr = min(r, l1 / (2 if i0 else 1), l2 / (2 if i0 + 3 < len(points) else 1))
        a = [p1[i] + (p0[i] - p1[i]) / l1 * rr for i in (0, 1)]
        b = [p1[i] + (p2[i] - p1[i]) / l2 * rr for i in (0, 1)]
        for k in range(steps + 1):
            t = k / steps
            out.append(tuple((1 - t) ** 2 * a[i] + 2 * (1 - t) * t * p1[i] + t * t * b[i] for i in (0, 1)))
    return out + [points[-1]]


def mixc(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3)) + (255,)


def dense(pts, step=.5):
    """The path as points half a pixel apart: a stroke drawn as a run of discs has no joints to show."""
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        n = max(1, int(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    return out


def stroke(d, pts, fill, width):
    r = width / 2
    for x, y in pts:
        d.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def cast(pr, paths, clip, w=12.0):
    """The soft shadow all cables throw on the enamel, down and to the right."""
    with pr.layer(opacity=.45, blur=2.8, mask=clip) as d:
        for p in paths:
            stroke(d, [(x + 3.6, y + 3.8) for x, y in dense(p)], (96, 52, 0, 255), w + 5)


def cable(pr, pts, colours, clip, w=12.0, sheath=SHEATH, rows=None):
    """A round, glossy cable (its shadow is cast() first): navy outline, moulded sheath, then the core built from many thin passes that shrink
    toward the light (upper left), and a wet highlight. rows = (y0, y1): redraw only there (over-and-under crossings)."""
    dark, body, light = colours
    pts = dense(pts)
    m = clip
    if rows:
        m = Image.new("L", clip.size, 0)
        ImageDraw.Draw(m).rectangle([0, rows[0] * K, clip.width, rows[1] * K], fill=255)
        m = ImageChops.multiply(m, clip)
    off = lambda k: [(x - k, y - k) for x, y in pts]  # noqa: E731
    with pr.layer(mask=m) as d:
        stroke(d, pts, NAVY + (255,), w + 6.8)
        stroke(d, pts, mixc(sheath, (120, 96, 60), .34), w + 4.6)
        stroke(d, off(.5), tuple(sheath) + (255,), w + 3.4)
        stroke(d, pts, mixc(dark, (0, 0, 20), .30), w + .4)
        n = 14
        for k in range(n):
            t = k / (n - 1)
            c = mixc(dark, body, min(1, t * 2)) if t < .5 else mixc(body, light, (t - .5) * 1.1)
            stroke(d, off(.20 * w * t), c, w * (1 - .82 * t))
    with pr.layer(opacity=.9, blur=.28, mask=m) as d:
        stroke(d, off(.235 * w), (255, 255, 255, 255), 1.6)


def plug(pr, x, y, colours, clip, r=10):
    """The cable's end: a turned metal collar with the core inside."""
    with pr.layer(opacity=.42, blur=2.4, mask=clip) as d:
        d.ellipse([x - r + 3, y - r + 3.5, x + r + 3, y + r + 3.5], fill=(96, 52, 0, 255))
    d = pr.d
    d.ellipse([x - r - 1.2, y - r - 1.2, x + r + 1.2, y + r + 1.2], fill=NAVY)
    for k in range(10):
        t = k / 9
        e = r * (1 - .22 * t)
        d.ellipse([x - e - .5 * t, y - e - .5 * t, x + e - .5 * t, y + e - .5 * t], fill=mixc((150, 146, 140), (255, 252, 240), t))
    e = r * .60
    d.ellipse([x - e - .8, y - e - .8, x + e + .8, y + e + .8], fill=NAVY)
    for k in range(10):
        t = k / 9
        q = e * (1 - .7 * t)
        d.ellipse([x - q - 1.2 * t, y - q - 1.2 * t, x + q - 1.2 * t, y + q - 1.2 * t], fill=mixc(colours[0], colours[2], t * .8) if t > .5 else mixc(colours[0], colours[1], t * 2))


def tube_relief(pr, paths, clip, w=12.0):
    """The cables stand proud of the enamel, rounded in three steps."""
    for k, (f, a) in enumerate(((1.45, 34), (1.0, 66), (.55, 90))):
        m = Image.new("L", clip.size, 0)
        d = stomp3d.ScaledDraw(m)
        for p in paths:
            stroke(d, dense(p), 255, w * f)
        pr.raise_mask(ImageChops.multiply(m, clip), a, 1.0)


# --- lettering ---------------------------------------------------------------------------------------------------------
def word_mask(size, s, path, px, x, y, track, stroke=0.0):
    f = ImageFont.truetype(path, int(px * K))
    ws = [f.getlength(c) for c in s]
    tot = sum(ws) + track * K * (len(s) - 1)
    b = f.getbbox("H")
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    u, v = x * K - tot / 2, y * K - (b[1] + b[3]) / 2
    for c, w in zip(s, ws):
        d.text((u, v), c, font=f, fill=255, stroke_width=int(stroke * K), stroke_fill=255)
        u += w + track * K
    return m


def ink(pr, colour, mask):
    im = Image.new("RGBA", pr.im.size, tuple(colour) + (255,))
    im.putalpha(mask)
    pr.im.alpha_composite(im)


def ramp(size, y0, y1, stops):
    col = Image.new("RGB", (1, size[1]))
    for y in range(size[1]):
        t = min(1.0, max(0.0, (y / K - y0) / (y1 - y0)))
        for (a, c), (b, e) in zip(stops, stops[1:]):
            if t <= b:
                col.putpixel((0, y), mixc(c, e, (t - a) / (b - a))[:3])
                break
    return col.resize(size)


def candy(pr, s, x, y, px, track):
    """Pink boiled-sweet letters: navy block shadow, cream icing, a deep-to-light pink body and a glassy top light."""
    size = pr.im.size
    face = word_mask(size, s, SEMI, px, x, y, track, .8)
    icing = word_mask(size, s, SEMI, px, x, y, track, 5.2)
    block = icing
    for k in range(1, int(5.6 * K)):
        block = ImageChops.lighter(block, ImageChops.offset(icing, int(k * .85), k))
    ink(pr, NAVY, block)
    ink(pr, (226, 206, 168), icing)
    ink(pr, SHEATH, ImageChops.multiply(icing, ImageChops.offset(icing, -3, -4)))
    ink(pr, (176, 34, 100), word_mask(size, s, SEMI, px, x, y, track, 1.5))        # a fine dark rim keeps the letters crisp
    cap = px * .36
    art = ramp(size, y - cap, y + cap, PINK).convert("RGBA")
    art.putalpha(face)
    pr.im.alpha_composite(art)
    inner = face.filter(ImageFilter.MinFilter(2 * int(1.3 * K) + 1))
    top = Image.new("L", size, 0)                                                  # the glassy light: upper part, a wavy lower edge
    b = face.getbbox()
    pts = [(b[0], b[1])] + [(u, (y - 3.0 + 1.6 * math.sin(u / K / 9)) * K) for u in range(b[0], b[2] + 1, 4)] + [(b[2], b[1])]
    ImageDraw.Draw(top).polygon(pts, fill=255)
    ink(pr, (255, 226, 240), ImageChops.multiply(inner, top).filter(ImageFilter.GaussianBlur(.25 * K)).point(lambda v: int(v * .5)))
    low = ImageChops.multiply(face, ImageChops.invert(ImageChops.offset(face, -int(1.4 * K), -int(1.6 * K))))
    ink(pr, (190, 40, 112), low.filter(ImageFilter.GaussianBlur(.4 * K)).point(lambda v: int(v * .55)))      # shade on the lower right edges
    pr.raise_mask(icing, 40)
    pr.raise_mask(face, 84)
    b = icing.getbbox()
    pr.note(s, (b[0] / K, b[1] / K, b[2] / K + 4.8, b[3] / K + 5.6), None, SHEATH, wide=True)


def build(widgets):
    """widgets = make_skin.face_widgets(): every live control in flat positions."""
    sc = stomp3d.Scene(
        slabs=[dict(id="face", rect=list(FACE), height=.95, radius=30, color=YEL, color2=YEL_LO, finish="gloss",
                    jacks=[[-1, 330], [-1, 440], [1, 330], [1, 440]], dips=[[148, 300], [332, 484]]),
               dict(id="hidden", rect=list(HID), height=.42, radius=24, color=HID_C, color2=HID_LO, finish="flake", bevel=.07,
                    flake_color=(120, 156, 236), finish_opts=dict(flake_amount=.12))],
        styles={"white": dict(shape="dome", height=.30, skirt=(206, 204, 198), cap_color=(230, 227, 220), cap=.76)})
    pr = sc.print
    size = pr.im.size
    clip = Image.new("L", size, 0)
    ImageDraw.Draw(clip).rounded_rectangle([v * K for v in (FACE[0] + 5, FACE[1] + 5, FACE[0] + FACE[2] - 5, FACE[1] + FACE[3] - 5)], radius=26 * K, fill=255)
    c0, c1, c2 = (cx(FACE, c) for c in range(3))
    y1, y2 = K1Y + WIN_DY, K2Y + WIN_DY                                   # the cables run behind the value windows
    # ---- the patch cables: blue from the top edge, past LEVEL, behind MODIFY's window, down between the strips, behind the
    # name and up the right side into SCAN; red from the top behind SIZE and down the right side; the two twist together
    wx, amp, lam, y0 = 597.5, 8.6, 56.0, 419.0
    weave = lambda y, s: wx + s * amp * math.sin(math.pi * (y0 - y) / lam)  # noqa: E731
    blue = bend([(27, 2), (27, y2), (214, y2), (214, LET_Y), (wx - amp, LET_Y), (wx - amp, 447)], 24)
    blue += [(weave(y, 1), y) for y in range(446, 249, -2)]
    blue += bend([(weave(249, 1), 249), (wx - 8, K2Y + 2), (c2 + 30, K2Y + 2)], 16)
    red = bend([(c2 - 44, 2), (c2 - 44, y1), (wx + amp, y1), (wx + amp, 222)], 24)
    red += [(weave(y, -1), y) for y in range(223, 448, 2)] + [(wx + amp, 498)]
    cream = bend([(184, y1), (c1 - 6, y1), (c1 - 6, K2Y - 20)], 16)
    stub = bend([(195, 93), (195, 46), (c0 + 26, 46)], 18)
    tube_relief(pr, [blue, red, cream, stub], clip)
    cast(pr, [blue, red, cream, stub], clip)
    cable(pr, red, RED, clip)
    cable(pr, blue, BLUE, clip)
    for y in (y0, y0 - 2 * lam):                                          # over and under
        cable(pr, red, RED, clip, rows=(y - lam / 2, y + lam / 2))
    cable(pr, cream, CREAM, clip, w=10.5, sheath=(64, 156, 228))
    cable(pr, stub, RED, clip, w=10.5)
    plug(pr, wx + amp, 498, RED, clip)
    plug(pr, 184, y1, CREAM, clip, 9)
    plug(pr, 195, 93, RED, clip, 9)
    candy(pr, "OLD HABITS", c1, LET_Y, 62, 3.7)
    # names and captions, all clear of the cables
    for c, names in ((c0, ("LEVEL (RAMP)", "MODIFY")), (c1, ("REPEATS", "SPREAD")), (c2, ("SIZE", "SCAN"))):
        for y, t in zip((K1Y, K2Y), names):
            pr.text((c, y + NAME_DY), t, SEMI, 23, INK, track=1.0 if len(t) > 9 else 1.8)
    for c, t in ((c0, "MODIFIER"), (c1, "BANK"), (c2, "ROUTING")):
        pr.text((c, TOG_Y - 38), t, SEMI, 18, INK, track=1.6)
    pr.text((c0 + 19, LED_Y), "TAP / HOLD", SEMI, 17.5, INK, track=.3, anchor="lm")
    pr.text((c2 - 21, LED_Y), "BYPASS", SEMI, 17.5, INK, track=1, anchor="rm")
    pr.text((c1, 606), "PRESET", SEMI, 17.5, INK, track=1)
    pr.text((45, 531), "HOLD", SEMI, 17.5, INK, track=1)
    pr.text((587, 531), "HOLD", SEMI, 17.5, INK, track=1)
    for x, y in PILLS.values():
        pr.d.rounded_rectangle([x - PILL_W / 2 + 1, y - PILL_H / 2, x + PILL_W / 2 - 1, y + PILL_H / 2], radius=PILL_H / 2, fill=(255, 220, 92), outline=NAVY, width=2)
    pr.mark(gc_mark, c1 - 69, 601, 56, NAVY)
    # ---- the hidden panel: midnight flake with a double pinstripe
    d = pr.d
    d.rounded_rectangle([HID[0] + 6, HID[1] + 6, HID[0] + HID[2] - 6, HID[1] + HID[3] - 6], radius=19, outline=HLINE, width=1.4)
    c0, c1, c2 = (cx(HID, c) for c in range(3))
    for c in (1, 2):
        for y in range(36, 604, 9):
            if abs(y - (HTOG1_Y - 66)) > 10:
                d.ellipse([HID[0] + STRIP * c - 1.1, y, HID[0] + STRIP * c + 1.1, y + 2.2], fill=(92, 122, 190))
    pr.text((HID[0] + 23, 530), "HIDDEN OPTIONS", SEMI, 17.5, HLINE, track=3.4, angle=90)
    for x, note, name, a, b, hold in ((c0, "= LEVEL WHILE RAMPING", "RAMP SPEED", "DRY KILL", "MIDI CLOCK", "TAP HOLD"),
                                      (c1, "SCAN TRAVEL (PLUGIN)", "GLIDE", "MEMORY DRY", "RAMPING", "BOTH HOLD"),
                                      (c2, "WHEN EXP PEDAL IS ON", "EXPRESSION", "TRAILS", "EXP PEDAL", "BYPASS HOLD")):
        pr.text((x + (3 if x == c0 else 0), HK1Y - 58), note, SEMI, 17.5, HLINE, track=.1)
        pr.text((x, HK1Y + HNAME_DY), name, SEMI, 20, HTEXT, track=1.4)
        pr.text((x, HTOG1_Y - 38), a, SEMI, 19, HTEXT, track=1.6)
        pr.text((x, HTOG2_Y - 38), b, SEMI, 19, HTEXT, track=1.6)
        pr.text((x, KEY_Y - 62), hold, SEMI, 18, HTEXT, track=1.6)
    y, mid = HTOG1_Y - 66, HID[0] + HID[2] / 2                             # the pedal's own way to these six switches
    w = pr.text((mid, y), "ON THE PEDAL: HOLD BOTH FOOTSWITCHES + MIDDLE TOGGLES", SEMI, 17.5, HLINE, track=.5, wide=True)
    for a, b in ((HID[0] + 22, mid - w / 2 - 10), (mid + w / 2 + 10, HID[0] + HID[2] - 22)):
        d.line([(a, y), (b, y)], fill=(112, 146, 214), width=1.4)
    # ---- hardware from the live table
    on_face = lambda w: w["cx"] < 640  # noqa: E731
    skin.scene(sc, widgets, SEMI, window=lambda w: (255, 241, 206) if on_face(w) else (9, 13, 36),
               rim=lambda w: (30, 38, 78) if on_face(w) else (92, 116, 176), key=(20, 28, 64))
    return sc
