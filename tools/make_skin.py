#!/usr/bin/env python3
"""Old Habits skin: writes Plugin Skins (TUI.json, Q-Links.json, every PNG) from code, plus screen previews.

Five tabs (function keys), laid out like the MoodRing skin:
  PEDAL   the pedal face as three vertical strips, like the real enclosure:
            left   LEVEL, MODIFY, [1 2 3] toggle, TAP/HOLD footswitch
            centre REPEATS, SPREAD, [A OFF B] toggle, preset toggle
            right  SIZE, SCAN, [IN OUT FEED] toggle, BYPASS footswitch
          Each strip is one Q-Link bank (a column of four). To its right the HIDDEN OPTIONS panel.
  HIDDEN  the same screen; the Q-Links drive the hidden panel's three columns.
  DIPS    the two red dip switch banks (CUSTOMIZE, EXPRESSION / RAMP), as on the pedal's top edge.
  MIDI    MIDI channel, preset save, the pedal's CC chart.
  BENT    (0.2.0) the memory board after a circuit bender got to it: six bend knobs, the RAM word size, the BEND
          toggle (tools/bent_board.py draws it, the same look across the GreasyCratez family; tools/bent_spec.py
          says what is on this board).

One layout table drives both TUI.json and the preview renders.

Usage:  make_skin.py <build/params.json> <out skins dir> [--preview <dir>] [--marker-font sedgwick|<path>]
"""
import argparse
import json
import math
import os
import shutil
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))   # <sdk>/tools (this project lives in <sdk>/plugins)
from gen_ui import (Obj, obj, dump_json, entry, component_definition, action,  # noqa: E402
                    knob_filmstrip_data, button_data, knob_overlay_data, menu_overlay_data, overlay_component)
import bent_board  # noqa: E402  the BENT page (0.2.0), shared look across the GreasyCratez family
import bent_spec   # noqa: E402
import face3d      # noqa: E402  the PEDAL / HIDDEN page as a 3D scene (tools/stomp3d)
import stomp3d     # noqa: E402
import skin        # noqa: E402  (tools/stomp3d/skin.py)

CHASSIS = os.path.join(HERE, "chassis")
CH = None           # stomp3d.Chassis, loaded in main()

FONT_SEMI = os.path.join(HERE, "fonts", "BarlowSemiCondensed-SemiBold.ttf")
FONT_MED = os.path.join(HERE, "fonts", "BarlowSemiCondensed-Medium.ttf")

# ------------------------------------------------------------------------------------------------------------------
# Parameters: a mirror of src/habit_params.h (checked against build/params.json)
# ------------------------------------------------------------------------------------------------------------------
PARAMS = ["Level", "Modify", "Mod Number", "Tap", "Repeats", "Spread", "Mod Bank", "Preset",
          "Size", "Scan", "Mode", "Engage",
          "Ramp Speed", "Dry Kill Type", "MIDI Clock", "Scan Hold", "Glide", "Memory Dry", "Ramping", "Clear",
          "Expression", "Trails", "Exp Active", "Loop",
          "Manual", "Collect", "Dry Kill", "Always", "Latch", "Wipe", "Sweep", "Polarity",
          "Ramp Repeats", "Ramp Size", "Ramp Modify", "Ramp Spread", "Ramp Scan", "Bounce", "Random", "Shape",
          "MIDI Ch", "Save Left", "Save Right", "Tap LED", "Preset LED", "Bypass LED",
          "Rot", "Bit Stick", "Addr XOR", "Ghost", "Splice", "Leak", "RAM", "Bend"]
P = {n: i for i, n in enumerate(PARAMS)}
CHOICES = {"Mod Number": ["1", "2", "3"], "Mod Bank": ["A", "Off", "B"], "Preset": ["Left", "Live", "Right"],
           "Mode": ["In", "Out", "Feed"], "Dry Kill Type": ["True", "Series"], "MIDI Clock": ["Ignore", "Listen"],
           "Memory Dry": ["Off", "Scanning", "On"], "Ramping": ["Stop", "Run"], "Trails": ["Off", "On"],
           "Exp Active": ["Off", "On"], "Sweep": ["Bottom", "Top"], "Polarity": ["Rise", "Fall"],
           "Tap LED": ["Off", "On", "Scan"], "Preset LED": ["Off", "Left", "Right", "Flash"],
           "Bypass LED": ["Off", "On", "Loop", "Always", "Collect"], "RAM": ["16", "12", "8"]}
BOOLS = ["Tap", "Engage", "Scan Hold", "Clear", "Loop", "Manual", "Collect", "Dry Kill", "Always", "Latch", "Wipe",
         "Ramp Repeats", "Ramp Size", "Ramp Modify", "Ramp Spread", "Ramp Scan", "Bounce", "Random", "Shape",
         "Save Left", "Save Right", "Bend"]


def H(name):
    return "Parameter %d" % P[name]


# ------------------------------------------------------------------------------------------------------------------
# Palette: the yellow enclosure, navy print, blue / red / cream tubing, pink lettering
# ------------------------------------------------------------------------------------------------------------------
BODY_HI = (255, 214, 52)
BODY_LO = (240, 184, 18)
BODY_EDGE = (176, 124, 8)
PRINT = (26, 34, 70)          # navy print
PRINT_SOFT = (60, 66, 104)
CAP = (238, 236, 230)         # white knob cap
CAP_HI = (255, 255, 255)
CAP_LO = (170, 168, 166)
TUBE_BLUE = (48, 150, 228)
TUBE_RED = (228, 64, 58)
TUBE_CREAM = (255, 246, 222)
PINK = (255, 112, 168)
PINK_HI = (255, 176, 206)
HID_BG_TOP, HID_BG_BOT = (30, 40, 84), (14, 20, 48)
HID_LINE = (128, 168, 236)
HID_TEXT = (224, 234, 255)
DIP_RED = (210, 46, 44)
DIP_RED_HI = (232, 78, 70)
DIP_RED_LO = (150, 26, 28)
W, HT = 1280, 628
SS = 4

FACE_X, HID_X, STRIP = face3d.FACE[0], face3d.HID[0], face3d.STRIP
TOG = 62
PILL_DY = 22                  # value pill below a knob, on the MIDI page

def cx_of(panel_x, col):
    return panel_x + STRIP // 2 + STRIP * col


def font(path, size):
    return ImageFont.truetype(path, size)


def rgba(rgb, a=255):
    return tuple(rgb) + (a,)


def argb(rgb, a=255):
    return "%02x%02x%02x%02x" % (a, rgb[0], rgb[1], rgb[2])


def mix(c1, c2, t):
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * t)) for i in range(3))


def tracked(d, xy, text, fnt, fill, track=1.5, anchor="mm"):
    """Text with letter spacing. anchor 'mm' = centred on xy."""
    widths = [d.textlength(ch, font=fnt) for ch in text]
    total = sum(widths) + track * (len(text) - 1)
    x = xy[0] - total / 2 if anchor[0] == "m" else (xy[0] - total if anchor[0] == "r" else xy[0])
    asc, desc = fnt.getmetrics()
    y = xy[1] - (asc + desc) / 2 + desc * 0.35 if anchor[1] == "m" else xy[1]
    for ch, w_ in zip(text, widths):
        d.text((x, y), ch, font=fnt, fill=fill)
        x += w_ + track
    return total


def rotated_text(text, fnt, fill, track=1.5, pad=4):
    """Text rotated 90 degrees counter-clockwise (reads bottom to top), as an RGBA image."""
    tmp = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    widths = [tmp.textlength(ch, font=fnt) for ch in text]
    total = int(sum(widths) + track * (len(text) - 1)) + 2 * pad
    asc, desc = fnt.getmetrics()
    im = Image.new("RGBA", (total, asc + desc + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    tracked(d, (pad, pad), text, fnt, fill, track, anchor="lt")
    return im.rotate(90, expand=True, resample=Image.BICUBIC)


def downsample(im, w, h):
    return im.resize((w, h), Image.LANCZOS)


def radial(size, inner, outer, centre=(0.5, 0.5), power=1.0):
    im = Image.new("RGB", (size, size))
    px = im.load()
    cx, cy = centre[0] * size, centre[1] * size
    r = size / 2
    for y in range(size):
        for x in range(size):
            t = min(1.0, math.hypot(x - cx, y - cy) / r) ** power
            px[x, y] = mix(inner, outer, t)
    return im


def linear(w, h, c1, c2, angle_deg=90):
    """Linear gradient; angle 90 = top to bottom, 0 = left to right."""
    im = Image.new("RGB", (w, h))
    px = im.load()
    a = math.radians(angle_deg)
    dx, dy = math.cos(a), math.sin(a)
    proj = [x * dx + y * dy for x, y in ((0, 0), (w, 0), (0, h), (w, h))]
    lo, hi = min(proj), max(proj)
    for y in range(h):
        for x in range(w):
            px[x, y] = mix(c1, c2, (x * dx + y * dy - lo) / (hi - lo))
    return im


def circle_mask(size, r, cx=None, cy=None):
    m = Image.new("L", (size, size), 0)
    cx = size / 2 if cx is None else cx
    cy = size / 2 if cy is None else cy
    ImageDraw.Draw(m).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    return m


# ------------------------------------------------------------------------------------------------------------------
# Hardware pieces
# ------------------------------------------------------------------------------------------------------------------
def knob_strip(size, frames=127, sweep=300.0):
    """The pedal's knob: a white cap with a knurled skirt and a dark pointer line, fixed top-left lighting."""
    big = size * SS
    base = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    sh = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([big * 0.06, big * 0.10, big * 0.96, big * 1.0], fill=(70, 40, 0, 120))
    base = Image.alpha_composite(base, sh.filter(ImageFilter.GaussianBlur(big * 0.035)))
    rim_r = big * 0.46
    c, cy = big / 2, big * 0.48
    rim = linear(big, big, mix(CAP_HI, CAP, 0.3), CAP_LO, 55)
    base.paste(rim, (0, 0), circle_mask(big, rim_r, c, cy))
    d = ImageDraw.Draw(base)
    d.ellipse([c - rim_r, cy - rim_r, c + rim_r, cy + rim_r], outline=(120, 118, 116, 220), width=int(SS * 1.2))
    for k in range(48):   # knurling
        a = 2 * math.pi * k / 48
        r0, r1 = rim_r * 0.84, rim_r * 0.985
        col = (255, 255, 255, 70) if math.cos(a + 0.8) > 0 else (80, 78, 76, 60)
        d.line([(c + math.cos(a) * r0, cy + math.sin(a) * r0), (c + math.cos(a) * r1, cy + math.sin(a) * r1)], fill=col, width=SS)
    top_r = big * 0.35
    top = radial(big, CAP_HI, CAP, centre=(0.40, 0.36), power=0.9)
    base.paste(top, (0, 0), circle_mask(big, top_r, c, cy))
    d = ImageDraw.Draw(base)
    d.ellipse([c - top_r, cy - top_r, c + top_r, cy + top_r], outline=rgba(CAP_LO, 170), width=int(SS * 1.0))
    d.arc([c - top_r - SS * 2, cy - top_r - SS * 2, c + top_r + SS * 2, cy + top_r + SS * 2], 200, 340, fill=(255, 255, 255, 150), width=SS * 2)
    strip = Image.new("RGBA", (size, size * frames), (0, 0, 0, 0))
    for fi in range(frames):
        v = fi / (frames - 1)
        ang = math.radians(-90 - sweep / 2 + sweep * v)
        im = base.copy()
        dd = ImageDraw.Draw(im)
        p0 = (c + math.cos(ang) * top_r * 0.15, cy + math.sin(ang) * top_r * 0.15)
        p1 = (c + math.cos(ang) * top_r * 0.95, cy + math.sin(ang) * top_r * 0.95)
        w_ = int(big * 0.045)
        dd.line([p0, p1], fill=rgba(PRINT), width=w_)
        for p in (p0, p1):
            dd.ellipse([p[0] - w_ / 2, p[1] - w_ / 2, p[0] + w_ / 2, p[1] + w_ / 2], fill=rgba(PRINT))
        strip.paste(downsample(im, size, size), (0, fi * size))
    return strip


def chrome(big, r, cx, cy, light=(245, 245, 248), dark=(120, 118, 124)):
    layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    g = linear(big, big, light, dark, 60)
    layer.paste(g, (0, 0), circle_mask(big, r, cx, cy))
    return layer


def hex_points(cx, cy, r, rot=0.0):
    return [(cx + r * math.cos(math.radians(60 * k + rot)), cy + r * math.sin(math.radians(60 * k + rot))) for k in range(6)]


def toggle_strip(size, positions):
    """Mini bat toggle seen from above. positions: lever direction per frame: -1 left, 0 centre, 1 right."""
    big = size * SS
    c = big / 2
    base = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    sh = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon(hex_points(c + SS * 2, c + SS * 4, big * 0.34, 30), fill=(70, 40, 0, 110))
    base = Image.alpha_composite(base, sh.filter(ImageFilter.GaussianBlur(SS * 3)))
    nut = linear(big, big, (232, 232, 236), (122, 120, 128), 50)
    m = Image.new("L", (big, big), 0)
    ImageDraw.Draw(m).polygon(hex_points(c, c, big * 0.34, 30), fill=255)
    base.paste(nut, (0, 0), m)
    d = ImageDraw.Draw(base)
    d.polygon(hex_points(c, c, big * 0.34, 30), outline=(90, 88, 96, 255), width=SS)
    base = Image.alpha_composite(base, chrome(big, big * 0.21, c, c, (210, 210, 216), (90, 88, 96)))
    d = ImageDraw.Draw(base)
    d.ellipse([c - big * 0.13, c - big * 0.13, c + big * 0.13, c + big * 0.13], fill=(40, 36, 44, 255))
    strip = Image.new("RGBA", (size, size * len(positions)), (0, 0, 0, 0))
    for fi, pos in enumerate(positions):
        im = base.copy()
        dd = ImageDraw.Draw(im)
        if pos:
            tip = (c + pos * big * 0.30, c)
            for k in range(14, 0, -1):
                t = k / 14
                w_ = big * (0.075 + 0.04 * (1 - t))
                px_ = c + (tip[0] - c) * t
                col = mix((250, 250, 252), (130, 128, 136), 0.25 + 0.5 * (1 - t))
                dd.ellipse([px_ - w_, c - w_, px_ + w_, c + w_], fill=rgba(col))
            dd.ellipse([tip[0] - big * 0.10, tip[1] - big * 0.10, tip[0] + big * 0.10, tip[1] + big * 0.10], fill=(236, 236, 240, 255),
                       outline=(110, 108, 116, 255), width=SS)
            dd.ellipse([tip[0] - big * 0.05, tip[1] - big * 0.07, tip[0] + big * 0.02, tip[1] - big * 0.01], fill=(255, 255, 255, 200))
        else:
            im = Image.alpha_composite(im, chrome(big, big * 0.12, c, c, (255, 255, 255), (130, 128, 136)))
            dd = ImageDraw.Draw(im)
            dd.ellipse([c - big * 0.12, c - big * 0.12, c + big * 0.12, c + big * 0.12], outline=(100, 98, 106, 255), width=SS)
            dd.ellipse([c - big * 0.06, c - big * 0.08, c + big * 0.01, c - big * 0.02], fill=(255, 255, 255, 220))
        strip.paste(downsample(im, size, size), (0, fi * size))
    return strip


def stomp(size, pressed=False):
    """3PDT footswitch from above: dark nut, chrome ring, domed chrome cap."""
    big = size * SS
    c = big / 2
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    sh = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([big * 0.04, big * 0.08, big * 0.98, big * 1.0], fill=(70, 40, 0, 140))
    im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(big * 0.03)))
    d = ImageDraw.Draw(im)
    d.ellipse([big * 0.03, big * 0.03, big * 0.97, big * 0.97], fill=(28, 26, 30, 255))
    im = Image.alpha_composite(im, chrome(big, big * 0.40, c, c, (238, 238, 242), (96, 94, 102)))
    d = ImageDraw.Draw(im)
    d.ellipse([c - big * 0.40, c - big * 0.40, c + big * 0.40, c + big * 0.40], outline=(70, 68, 76, 255), width=SS)
    capr = big * (0.27 if not pressed else 0.255)
    im = Image.alpha_composite(im, chrome(big, capr, c, c + (SS * 2 if pressed else 0), (252, 252, 254), (140, 138, 146)))
    d = ImageDraw.Draw(im)
    for k, a in enumerate((0.22, 0.16)):
        d.ellipse([c - big * a, c - big * a, c + big * a, c + big * a], outline=(150, 148, 156, 160 - 40 * k), width=SS)
    d.ellipse([c - big * 0.15, c - big * 0.20, c - big * 0.02, c - big * 0.10], fill=(255, 255, 255, 170))
    return downsample(im, size, size)


def led_strip(size, colours):
    """LED: chrome bezel and a lens per frame (None = dark)."""
    big = size * SS
    c = big / 2
    strip = Image.new("RGBA", (size, size * len(colours)), (0, 0, 0, 0))
    for fi, col in enumerate(colours):
        im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        if col:
            glow = Image.new("RGBA", (big, big), (0, 0, 0, 0))
            ImageDraw.Draw(glow).ellipse([c - big * 0.48, c - big * 0.48, c + big * 0.48, c + big * 0.48], fill=rgba(col, 150))
            im = Image.alpha_composite(im, glow.filter(ImageFilter.GaussianBlur(big * 0.10)))
        im = Image.alpha_composite(im, chrome(big, big * 0.27, c, c, (240, 240, 244), (100, 98, 106)))
        d = ImageDraw.Draw(im)
        lens = col if col else (90, 70, 40)
        d.ellipse([c - big * 0.17, c - big * 0.17, c + big * 0.17, c + big * 0.17], fill=rgba(lens))
        if col:
            d.ellipse([c - big * 0.09, c - big * 0.09, c + big * 0.09, c + big * 0.09], fill=rgba(mix(col, (255, 255, 255), 0.6)))
        d.ellipse([c - big * 0.10, c - big * 0.13, c - big * 0.01, c - big * 0.06], fill=(255, 255, 255, 150))
        strip.paste(downsample(im, size, size), (0, fi * size))
    return strip


def label_button(text, on, w, h, colours, size=15, rotated=False):
    """A printed legend that lights up when its position is selected (touch to select)."""
    big = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    fg, hi_bg, hi_fg = colours
    fnt = font(FONT_SEMI, size * SS)
    d = ImageDraw.Draw(big)
    if on:
        d.rounded_rectangle([SS, SS, w * SS - SS, h * SS - SS], radius=min(w, h) * SS // 2 - SS, fill=rgba(hi_bg, 240))
        col = rgba(hi_fg)
    else:
        col = rgba(fg)
    if rotated:
        t = rotated_text(text, fnt, col, track=1.6 * SS)
        big.alpha_composite(t, ((w * SS - t.width) // 2, (h * SS - t.height) // 2))
    else:
        tracked(d, (w * SS / 2, h * SS / 2), text, fnt, col, track=1.2 * SS)
    return downsample(big, w, h)


def round_button(size, label, on, colour, ring, off_fill, off_text, label_on=(20, 24, 50)):
    big = size * SS
    c = big / 2
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    if on:
        glow = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([big * 0.02, big * 0.02, big * 0.98, big * 0.98], fill=rgba(colour, 150))
        im = Image.alpha_composite(im, glow.filter(ImageFilter.GaussianBlur(big * 0.06)))
    d = ImageDraw.Draw(im)
    d.ellipse([big * 0.08, big * 0.08, big * 0.92, big * 0.92], fill=rgba(colour) if on else rgba(off_fill),
              outline=rgba(ring), width=int(SS * 2.5))
    fnt = font(FONT_SEMI, int(big * (0.17 if len(label) <= 6 else 0.14)))
    tracked(d, (c, c), label, fnt, rgba(label_on) if on else rgba(off_text), track=SS)
    return downsample(im, size, size)


def pill_button(text, on, w, h, colour, text_on=(255, 255, 255), off_bg=(255, 255, 255, 70)):
    big = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle([SS, SS, w * SS - SS, h * SS - SS], radius=h * SS / 2 - SS,
                        fill=rgba(colour) if on else off_bg, outline=rgba(colour), width=int(SS * 2))
    tracked(d, (w * SS / 2, h * SS / 2), text, font(FONT_SEMI, int(h * SS * 0.46)),
            rgba(text_on) if on else rgba(colour), track=SS * 1.2)
    return downsample(big, w, h)


def dip_switch(on, w, h):
    """One slot of a red dip switch bank: a dark recess with a white slider (ON = slider up, as on HABIT)."""
    big = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    bw, bh = w * SS, h * SS
    d.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=SS * 4, fill=rgba(DIP_RED_LO))
    d.rounded_rectangle([SS * 2, SS * 2, bw - SS * 2, bh - SS * 2], radius=SS * 3, fill=(110, 18, 20, 255))
    sh = int(bh * 0.46)
    y0 = SS * 3 if on else bh - SS * 3 - sh
    d.rounded_rectangle([SS * 4, y0 + SS * 2, bw - SS * 4, y0 + sh + SS * 2], radius=SS * 3, fill=(60, 8, 10, 160))
    d.rounded_rectangle([SS * 4, y0, bw - SS * 4, y0 + sh], radius=SS * 3, fill=(248, 246, 244, 255))
    for k in range(3):
        yy = y0 + sh * (0.35 + 0.15 * k)
        d.line([(SS * 8, yy), (bw - SS * 8, yy)], fill=(200, 196, 196, 255), width=SS)
    return downsample(big, w, h)


# ------------------------------------------------------------------------------------------------------------------
# Backgrounds
# ------------------------------------------------------------------------------------------------------------------
def enclosure(im, x0, y0, w, h, top, bot, outline, radius=30):
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0 + 3, y0 + 6, x0 + w + 3, y0 + h + 6], radius=radius, fill=(0, 0, 0, 130))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(7)))
    body = linear(w, h, top, bot, 90).convert("RGBA")
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    im.paste(body, (x0, y0), m)
    d = ImageDraw.Draw(im, "RGBA")
    d.rounded_rectangle([x0, y0, x0 + w - 1, y0 + h - 1], radius=radius, outline=rgba(outline, 220), width=2)
    d.rounded_rectangle([x0 + 3, y0 + 3, x0 + w - 4, y0 + h - 4], radius=radius - 3, outline=(255, 255, 255, 60), width=1)
    return m


def draw_pedal_tab():
    return CH.background()


# --- DIPS ---------------------------------------------------------------------------------------------------------
DIP_W, DIP_H, DIP_PITCH = 50, 104, 60
DIP_Y = 250
# as on the pedal's top edge: left block CUSTOMIZATION, right block EXPRESSION / RAMP, switch 8 .. 1 left to right
DIP_BANKS = [
    ("CUSTOMIZE", ["Polarity", "Sweep", "Wipe", "Latch", "Always", "Dry Kill", "Collect", "Manual"],
     ["POLARITY", "SWEEP", "WIPE", "LATCH", "ALWAYS", "DRY KILL", "COLLECT", "MANUAL"]),
    ("EXPRESSION / RAMP", ["Shape", "Random", "Bounce", "Ramp Scan", "Ramp Spread", "Ramp Modify", "Ramp Size", "Ramp Repeats"],
     ["SHAPE", "RANDOM", "BOUNCE", "SCAN", "SPREAD", "MODIFY", "SIZE", "REPEATS"]),
]
BLOCK_W = 8 * DIP_PITCH + 22
BLOCK_X = [(W - 2 * BLOCK_W - 56) // 2, (W - 2 * BLOCK_W - 56) // 2 + BLOCK_W + 56]


def dip_x(bank, k):
    return BLOCK_X[bank] + 11 + k * DIP_PITCH + (DIP_PITCH - DIP_W) // 2


DIP_NOTES = [
    ("MANUAL", "SCAN picks a spot in memory (pre-delay) instead of auto-scanning"),
    ("COLLECT", "Memory overdubs: what you played 3 min ago layers with now"),
    ("DRY KILL", "No dry signal (TRUE, or SERIES: dry only when bypassed)"),
    ("ALWAYS", "Memory records even while bypassed"),
    ("LATCH", "Loop / scan holds latch (on the screen they always latch)"),
    ("WIPE", "Mutes the echo: hear the memory directly"),
    ("REPEATS ... SCAN", "Knobs that ramp / follow expression"),
    ("BOUNCE", "On: continuous motion. Off: one ramp when engaged"),
    ("RANDOM / SHAPE", "Wave: triangle, random, square, or both = stepped random"),
    ("SWEEP", "B: knob sets the top of the range.  T: knob sets the bottom"),
    ("POLARITY", "Ramp / expression direction: rise or fall"),
    ("", "Dip settings are saved with each preset"),
]


def draw_dips_tab():
    im = Image.new("RGBA", (W, HT), (0, 0, 0, 255))
    im.alpha_composite(linear(W, HT, mix(BODY_HI, (0, 0, 0), 0.05), mix(BODY_LO, (0, 0, 0), 0.30), 90).convert("RGBA"))
    d = ImageDraw.Draw(im, "RGBA")
    tracked(d, (W / 2, 28), "DIP SWITCHES", font(FONT_SEMI, 24), rgba(PRINT), track=4)
    tracked(d, (W / 2, 52), "THE PEDAL'S TOP EDGE  -  SAVED WITH EACH PRESET", font(FONT_MED, 14), rgba(PRINT_SOFT), track=2)
    lab = font(FONT_SEMI, 17)
    for b, (bank, _, legends) in enumerate(DIP_BANKS):
        bx = BLOCK_X[b]
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([bx + 4, DIP_Y - 18 + 8, bx + BLOCK_W + 4, DIP_Y + DIP_H + 40 + 8], radius=8, fill=(60, 20, 0, 140))
        im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)))
        body = linear(BLOCK_W, DIP_H + 58, DIP_RED_HI, DIP_RED, 90).convert("RGBA")
        m = Image.new("L", body.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, body.size[0] - 1, body.size[1] - 1], radius=8, fill=255)
        im.paste(body, (bx, DIP_Y - 18), m)
        d = ImageDraw.Draw(im, "RGBA")
        d.rounded_rectangle([bx, DIP_Y - 18, bx + BLOCK_W - 1, DIP_Y + DIP_H + 39], radius=8, outline=rgba(DIP_RED_LO), width=2)
        for k in range(8):
            x = dip_x(b, k)
            tracked(d, (x + DIP_W / 2, DIP_Y + DIP_H + 12), str(8 - k), font(FONT_SEMI, 14), (255, 225, 220, 230), track=0)
            col = (255, 246, 250) if bank == "CUSTOMIZE" else (210, 232, 255)
            t = rotated_text(legends[k], lab, rgba(col), track=1.4)
            pill = Image.new("RGBA", (t.width + 8, t.height + 10), (0, 0, 0, 0))
            ImageDraw.Draw(pill).rounded_rectangle([0, 0, pill.width - 1, pill.height - 1], radius=10, fill=rgba(PRINT, 230))
            pill.alpha_composite(t, (4, 5))
            im.alpha_composite(pill, (int(x + DIP_W / 2 - pill.width / 2), DIP_Y - 28 - pill.height))
            d = ImageDraw.Draw(im, "RGBA")
        tracked(d, (bx + BLOCK_W / 2, DIP_Y - 9), "ON", font(FONT_SEMI, 13), (255, 225, 220, 220), track=3)
        d.text((bx - 34, DIP_Y + 4), "ON", font=font(FONT_SEMI, 15), fill=rgba(PRINT))
        d.text((bx - 40, DIP_Y + DIP_H - 22), "OFF", font=font(FONT_SEMI, 15), fill=rgba(PRINT))
        yy = DIP_Y + DIP_H + 58
        d.line([(bx + 10, yy), (bx + BLOCK_W - 10, yy)], fill=rgba(PRINT, 200), width=2)
        tracked(d, (bx + BLOCK_W / 2, yy + 18), bank, font(FONT_SEMI, 18), rgba(PRINT), track=4)
        if bank == "CUSTOMIZE":
            for k, txt in ((0, "RISE / FALL"), (1, "B / T")):
                tracked(d, (dip_x(b, k) + DIP_W / 2, DIP_Y + DIP_H + 46), txt, font(FONT_SEMI, 11), (255, 225, 220, 255), track=0.5)
    nf, bf = font(FONT_MED, 15), font(FONT_SEMI, 15)
    y0 = DIP_Y + DIP_H + 104
    for i, (k, txt) in enumerate(DIP_NOTES):
        col, row = i // 6, i % 6
        x = 34 + col * 630
        y = y0 + row * 21
        d.text((x, y), k, font=bf, fill=rgba(PRINT))
        d.text((x + 132, y), txt, font=nf, fill=rgba(PRINT_SOFT))
    return im


# --- MIDI ---------------------------------------------------------------------------------------------------------
MIDI_KNOB_X, MIDI_KNOB_Y = 140, 170
MIDI_KNOB = 84
CC_ROWS = [("14", "LEVEL"), ("15", "REPEATS"), ("16", "SIZE"), ("17", "MODIFY"), ("18", "SPREAD"), ("19", "SCAN"),
           ("20", "RAMP SPEED"), ("21", "MOD NUMBER 1/2/3"), ("22", "MOD BANK A/OFF/B"), ("23", "IN / OUT / FEED"),
           ("24", "LOOP 0 / 1+"), ("25", "SCAN HOLD 0 / 1+"), ("26", "CLEAR (any)"), ("51", "MIDI CLOCK 0 / 1+"),
           ("93", "TAP (any)"), ("100", "EXPRESSION"), ("102", "BYPASS 0 / 1+"), ("PC", "1 = R, 2 = L, 0 = LIVE")]


def draw_midi_tab():
    im = Image.new("RGBA", (W, HT), (0, 0, 0, 255))
    im.alpha_composite(linear(W, HT, (30, 34, 48), (10, 12, 18), 90).convert("RGBA"))
    enclosure(im, 10, 6, 640, HT - 12, BODY_HI, BODY_LO, BODY_EDGE)
    enclosure(im, 668, 6, 602, HT - 12, HID_BG_TOP, HID_BG_BOT, HID_LINE)
    d = ImageDraw.Draw(im, "RGBA")
    tracked(d, (330, 34), "MIDI  &  PRESETS", font(FONT_SEMI, 22), rgba(PRINT), track=4)
    tracked(d, (MIDI_KNOB_X, MIDI_KNOB_Y + 54), "MIDI CH", font(FONT_SEMI, 18), rgba(PRINT), track=1.5)
    d.rounded_rectangle([30, 78, 630, 290], radius=22, outline=rgba(PRINT_SOFT, 200), width=2)
    tracked(d, (440, 112), "SAVE PRESET SLOT", font(FONT_SEMI, 16), rgba(PRINT), track=2)
    tiny = font(FONT_MED, 14)
    notes = ["SAVE L / SAVE R store the current sound in the preset toggle's slots.",
             "Flip the toggle to L or R to recall; LIVE returns to what you had.",
             "Footswitch states (bypass, loop, scan hold) are not part of a preset.",
             "",
             "The MPC gives effects no MIDI. The CC chart is for driving a real",
             "HABIT from a MIDI track (via a MIDIBox): plugin value = CC value.",
             "Three-way toggles use CC values 1, 2, 3.  Default channel 2.",
             "MIDI CLOCK = LISTEN (hidden panel): SIZE follows the MPC tempo."]
    for i, t in enumerate(notes):
        d.text((40, 318 + i * 24), t, font=tiny, fill=rgba(PRINT))
    tracked(d, (969, 34), "HABIT  CC MAP", font(FONT_SEMI, 20), rgba(HID_TEXT), track=3)
    tracked(d, (969, 56), "MIDI CH 2 BY DEFAULT  -  VALUE = PLUGIN VALUE", font(FONT_MED, 12), rgba(HID_LINE, 200), track=1.5)
    cf, nf = font(FONT_SEMI, 15), font(FONT_MED, 15)
    for i, (c, n) in enumerate(CC_ROWS):
        col, row = i // 9, i % 9
        x = 690 + col * 290
        y = 86 + row * 56
        d.rounded_rectangle([x, y, x + 54, y + 30], radius=8, fill=rgba(HID_LINE, 45))
        tracked(d, (x + 27, y + 15), c, cf, rgba(HID_TEXT), track=0.5)
        d.text((x + 64, y + 6), n, font=nf, fill=rgba(HID_TEXT, 230))
    return im


# ------------------------------------------------------------------------------------------------------------------
# Layout table: every live control, shared by TUI.json and the previews
# ------------------------------------------------------------------------------------------------------------------
FACE_COLS = [["Level", "Modify", "Mod Number", "Tap"], ["Repeats", "Spread", "Mod Bank", "Preset"],
             ["Size", "Scan", "Mode", "Engage"]]
HID_COLS = [["Ramp Speed", "Dry Kill Type", "MIDI Clock", "Scan Hold"], ["Glide", "Memory Dry", "Ramping", "Clear"],
            ["Expression", "Trails", "Exp Active", "Loop"]]


def face_widgets():
    """PEDAL / HIDDEN tabs (same screen), in FLAT page positions: tools/face3d.py builds the 3D scene from this table
    and skin.place() moves every control to where it landed on the baked page. strip_id = (panel, column), for the Q-Link frames."""
    F, wg = face3d, []

    def add(where, **w):
        wg.append(dict(w, strip_id=where))

    def knob(s, p, x, y, size, wy, wh):
        add(s, kind="knob", param=p, cx=x, cy=y, wy=wy, size=size, style="white", ww=F.WIN_W, wh=wh)

    def switch(s, p, x, y, ly, legends, fg, hi, on_fg, img, scale=1.0):
        """A toggle and its words: (text, dx, width). Touch a word to select it; drag the lever too."""
        n = len(legends)
        add(s, kind="lever", param=p, cx=x, cy=y, pos=(-1, 0, 1) if n == 3 else (-1, 1), s=scale, frames=n)
        for k, (t, dx, w) in enumerate(legends):
            add(s, kind="legend", param=p, idx=k, n=n, x=int(x + dx - w / 2), y=int((ly[k] if isinstance(ly, tuple) else ly) - 14), w=w, h=28,
                img="%s_%d" % (img, k), text=t, fg=fg, hi=hi, on_fg=on_fg, size=17 if p == "Mode" else 18, track=.6 if p == "Mode" else 1.0)

    left, mid, right = (cx_of(FACE_X, c) for c in range(3))
    # LEDs first, so their glow never lies over a switch and takes its taps; the colours are the LED parameters' own steps
    add((0, 0), kind="led", param="Tap LED", cx=left, cy=F.LED_Y, colors=[(170, 205, 255), (255, 170, 40)], strip="led_tap.png", frames=3)
    add((0, 1), kind="led", param="Preset LED", cx=mid, cy=F.LED_Y, r=6.5, colors=[(80, 160, 255), (255, 70, 60), (255, 255, 255)], strip="led_preset.png", frames=4)
    add((0, 2), kind="led", param="Bypass LED", cx=right, cy=F.LED_Y, colors=[(255, 60, 50), (255, 170, 40), (150, 120, 255), (70, 230, 110)], strip="led_bypass.png", frames=5)
    face_knobs = (("Level", "Modify"), ("Repeats", "Spread"), ("Size", "Scan"))
    yellow = F.YEL
    for col, (p, words) in enumerate((("Mod Number", (("1", -54, 50), ("2", 0, 50), ("3", 54, 50))),
                                      ("Mod Bank", (("A", -54, 50), ("OFF", 0, 54), ("B", 54, 50))),
                                      ("Mode", (("IN", -61, 46), ("OUT", -13, 48), ("FEED", 36, 46))))):
        x = cx_of(FACE_X, col)
        for q, y in zip(face_knobs[col], (F.K1Y, F.K2Y)):
            knob((0, col), q, x, y, F.KNOB, y + F.WIN_DY, F.WIN_H)
        switch((0, col), p, x, F.TOG_Y, F.LEG_Y, words, F.NAVY, F.NAVY, yellow, "lg_f%d" % col)
    switch((0, 1), "Preset", mid, F.PRE_Y, (F.PRE_Y, F.LIVE_Y, F.PRE_Y), (("L", -58, 34), ("LIVE", 0, 58), ("R", 58, 34)), F.NAVY, F.NAVY, yellow, "lg_preset", .8)
    # footswitches
    for col, x, p in ((0, left, "Tap"), (2, right, "Engage")):
        add((0, col), kind="stomp", param=p, cx=x, cy=F.FS_Y, size=F.FS)
    # hold functions beside the footswitches: the outlined pills are print, these light them up
    for col, p, t in ((0, "Scan Hold", "SCAN"), (0, "Clear", "CLEAR"), (2, "Loop", "LOOP")):
        x, y = F.PILLS[t]
        add((0, col), kind="legend", param=p, idx=1, n=1, x=x - 26, y=y - 14, w=52, h=28, img="pill_f" + t.lower(), text=t,
            fg=F.NAVY, hi=F.NAVY, on_fg=yellow, size=16.5, track=.2)
    # hidden panel: knobs, two toggle rows, hold buttons
    for col, p in enumerate(("Ramp Speed", "Glide", "Expression")):
        knob((1, col), p, cx_of(HID_X, col), F.HK1Y, F.HKNOB, F.HK1Y + F.HWIN_DY, F.HWIN_H)
    two = lambda a, b: ((a, -42, 78), (b, 42, 78))  # noqa: E731
    rows = ((F.HTOG1_Y, (("Dry Kill Type", two("TRUE", "SERIES")), ("Memory Dry", (("OFF", -71, 46), ("SCANNING", 0, 92), ("ON", 70, 42))), ("Trails", two("OFF", "ON")))),
            (F.HTOG2_Y, (("MIDI Clock", two("IGNORE", "LISTEN")), ("Ramping", two("STOP", "RUN")), ("Exp Active", two("OFF", "ON")))))
    for y, row in rows:
        for col, (p, words) in enumerate(row):
            switch((1, col), p, cx_of(HID_X, col), y, y + F.HLEG_DY, words, F.HLINE, (132, 170, 238), (12, 18, 48), "lg_h_" + p.replace(" ", "").lower())
    for col, (p, t, lit) in enumerate((("Scan Hold", "SCAN", (255, 170, 40)), ("Clear", "CLEAR", (236, 240, 255)), ("Loop", "LOOP", (255, 120, 176)))):
        add((1, col), kind="button", param=p, cx=cx_of(HID_X, col), cy=F.KEY_Y, size=92, text=t, lit=lit, ink=F.HTEXT, ink_on=(16, 20, 50),
            on="btn_%s_on.png" % t.lower(), off="btn_%s_off.png" % t.lower())
    return wg


def dips_widgets():
    wg = []
    for b, (_, params, _) in enumerate(DIP_BANKS):
        for k, p in enumerate(params):
            wg.append(dict(kind="dip", param=p, x=dip_x(b, k), y=DIP_Y, w=DIP_W, h=DIP_H))
    return wg


def midi_widgets():
    return [dict(kind="knob", param="MIDI Ch", cx=MIDI_KNOB_X, cy=MIDI_KNOB_Y, size=MIDI_KNOB, strip="knob_mid.png", pill=PILL_DY + 14, vcol=PRINT),
            dict(kind="pill", param="Save Left", idx=1, n=1, x=330, y=150, w=104, h=48, img="pill_savel", text="SAVE L"),
            dict(kind="pill", param="Save Right", idx=1, n=1, x=448, y=150, w=104, h=48, img="pill_saver", text="SAVE R")]


# ------------------------------------------------------------------------------------------------------------------
# TUI
# ------------------------------------------------------------------------------------------------------------------
FONT_NAME = "Titillium Web"
VAL_H = 22


def value_col(wd):
    return face3d.NAVY if wd["strip_id"][0] == 0 else HID_TEXT


def label(kind, colour, height, just="horizontallyCentred verticallyCentred", style="SemiBold", text=None, handle="Data"):
    pairs = [("version", 1),
             ("textStyle", obj(("version", 1),
                               ("font", obj(("version", 1), ("name", FONT_NAME), ("style", style), ("height", float(height)))),
                               ("colour", colour), ("justification", just), ("case", "Original"))),
             ("type", kind), ("handleName", handle)]
    if text is not None:
        pairs.append(("text", text))
    return Obj(pairs)


def focus_child(w, h, accent=(255, 255, 255)):
    return entry("focus", "Focus", obj(("version", 1), ("backgroundColour", "18ffffff"), ("outlineColour", argb(accent)),
                                       ("backgroundInset", 2.0), ("outlineThickness", 1.0)),
                 "0 0 %d %d" % (w, h), "No", "Show", "WhenFocussed")


def acts(overlay, qlink=True, double_click=True):
    a = []
    if qlink:
        a.append(action("Mouse Down", "Q-Link", "Data", ""))
    if double_click:
        a.append(action("Double Click", "Show Overlay", "Data", overlay))
    a.append(action("Enter Pressed", "Show Overlay", "Data", overlay))
    return a


def knob_cell_def(strip, size, vcol, pill_dy):
    """Knob + value readout. The printed name and the value pill are in the background."""
    w = max(size + 40, 150)
    h = size + pill_dy + VAL_H
    kx = (w - size) // 2
    children = [focus_child(w, h),
                entry("knob", "Knob", knob_filmstrip_data(strip, 127), "%d 0 %d %d" % (kx, size, size), "No", "Show", "Always"),
                entry("value", "Label", label("Value", argb(vcol), 21.0), "%d %d %d %d" % ((w - 110) // 2, size + pill_dy - 1, 110, VAL_H),
                      "No", "Show", "Always")]
    return component_definition(acts("knob overlay"), children, "00000000"), w, h


def lever_def(strip, size, frames):
    children = [focus_child(size, size),
                entry("lever", "Knob", knob_filmstrip_data(strip, frames, drag="Horizontal"), "0 0 %d %d" % (size, size),
                      "No", "Show", "Always")]
    return component_definition(acts("menu overlay"), children, "00000000")


cell_defs_size = {}


def cell_name(wd):
    return "knob_%s_%d_%d" % (wd["strip"].split(".")[0], wd["size"], wd["pill"]) + ("_dark" if wd["vcol"] == HID_TEXT else "")


def build_tui(widgets_by_tab, cell_defs):
    defs = list(cell_defs.items())
    bgc = "ff10131c"
    defs.append(("knob overlay", overlay_component("KnobOverlay", knob_overlay_data(False), bgc)))
    defs.append(("menu overlay", overlay_component("MenuOverlay", menu_overlay_data(), bgc)))

    def children_for(widgets):
        ch = []
        for wd in widgets:
            p = wd["param"]
            remap = [("Data", H(p))]
            k = wd["kind"]
            if skin.baked(wd):
                ch.append(skin.entry_for(wd, H, remap))
            elif k == "knob":
                name = cell_name(wd)
                cw, chh = cell_defs_size[name]
                ch.append(entry(p, name, obj(("version", 1), ("handleName", "Data")),
                                "%d %d %d %d" % (wd["cx"] - cw // 2, wd["cy"] - wd["size"] // 2, cw, chh), "Yes", "Hide", "Always", remap=remap))
            elif k == "lever":
                size = wd.get("size", TOG)
                name = "lever_%s_%d" % (wd["strip"].split(".")[0], size)
                ch.append(entry(p + " lever", name, obj(("version", 1), ("handleName", "Data")),
                                "%d %d %d %d" % (wd["cx"] - size // 2, wd["cy"] - size // 2, size, size), "Yes", "Hide", "Always", remap=remap))
            elif k in ("legend", "pill"):
                bid, n = (wd["idx"], wd["n"]) if wd["n"] > 1 else (1, 1)
                ch.append(entry("%s %d" % (p, wd["idx"]), "Button", button_data(wd["img"] + "_on.png", wd["img"] + "_off.png", bid, n),
                                "%d %d %d %d" % (wd["x"], wd["y"], wd["w"], wd["h"]), "No", "Hide", "Always", remap=remap))
            elif k in ("stomp", "button"):
                s = wd["size"]
                on, off = (("stomp_on.png", "stomp_off.png") if k == "stomp" else (wd["on"], wd["off"]))
                ch.append(entry(p, "Button", button_data(on, off, 1, 1),
                                "%d %d %d %d" % (wd["cx"] - s // 2, wd["cy"] - s // 2, s, s), "No", "Hide", "Always", remap=remap))
            elif k == "led":
                s = wd["size"]
                strip = obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"), ("image", wd["strip"]),
                            ("numFrames", wd["frames"]), ("handleName", "Data"))
                ch.append(entry(p, "Image", strip, "%d %d %d %d" % (wd["cx"] - s // 2, wd["cy"] - s // 2, s, s), "No", "Hide", "Always", remap=remap))
            elif k == "dip":
                ch.append(entry(p, "Button", button_data("dip_on.png", "dip_off.png", 1, 1),
                                "%d %d %d %d" % (wd["x"], wd["y"], wd["w"], wd["h"]), "No", "Hide", "Always", remap=remap))
        return ch

    tabs = []
    specs = [("PEDAL", 0, "bg_pedal.png", widgets_by_tab["face"], [strip_qrect(widgets_by_tab["face"], 0, c) for c in range(3)]),
             ("HIDDEN", 1, "bg_pedal.png", widgets_by_tab["face"], [strip_qrect(widgets_by_tab["face"], 1, c) for c in range(3)]),
             ("DIPS", 2, "bg_dips.png", widgets_by_tab["dips"], [dip_qrect(g) for g in range(4)]),
             ("MIDI", 3, "bg_midi.png", widgets_by_tab["midi"], [midi_qrect()])]
    for name, fk, bg, widgets, rects in specs:
        tabs.append(obj(("version", 1), ("tabName", name), ("fnKeyIndex", fk), ("fnKeySubIndex", 0),
                        ("componentDefinition", component_definition([], children_for(widgets), bgc, bg_image=bg)),
                        ("qlinkBoundsData", rects)))
    bdefs, bchildren, brects = bent_board.tui_page(bent_spec.SPEC, H)
    defs.extend(bdefs.items())
    tabs.append(obj(("version", 1), ("tabName", "BENT"), ("fnKeyIndex", 4), ("fnKeySubIndex", 0),
                    ("componentDefinition", component_definition([], bchildren, bgc, bg_image="bg_bent.png")),
                    ("qlinkBoundsData", brects)))
    replacements = []
    for n, ch in CHOICES.items():
        replacements.append(obj(("key", H(n)), ("value", list(ch))))
    for n in BOOLS:
        replacements.append(obj(("key", H(n)), ("value", ["Off", "On"])))
    page = obj(("version", 1),
               ("componentDefinitions", obj(("version", 2), ("importFiles", []),
                                            ("localComponentDefinitions", [obj(("key", k), ("value", v)) for k, v in defs]))),
               ("replacementStrings", replacements),
               ("info", obj(("version", 1), ("type", "CompleteDescription"))),
               ("tabs", tabs))
    return obj(("pageData", page))


def strip_qrect(face, panel, col):
    """The strip's Q-Link rectangle round all its controls, as they landed on the baked page."""
    mine = [w for w in face if w["strip_id"] == (panel, col)]
    return skin.qrect(mine, {w["param"] for w in mine}, ch=CH)


def dip_qrect(g):
    b, k0 = g // 2, (g % 2) * 4
    x0 = dip_x(b, k0) - 6
    x1 = dip_x(b, k0 + 3) + DIP_W + 6
    return "%d %d %d %d" % (x0, DIP_Y - 6, x1 - x0, DIP_H + 12)


def midi_qrect():
    return "%d %d %d %d" % (MIDI_KNOB_X - 84, MIDI_KNOB_Y - 52, 168, 160)


def build_qlinks():
    def qmap_cols(cols):
        m = {}
        for c, params in enumerate(cols):
            for r, p in enumerate(params):
                m[13 + c - 4 * r] = P[p]
        return Obj(("Q-Link %d" % q, m.get(q, -1)) for q in range(1, 17))

    def qmap_rows(rows):
        m = {}
        for r, params in enumerate(rows):
            for c, p in enumerate(params):
                m[13 + c - 4 * r] = P[p]
        return Obj(("Q-Link %d" % q, m.get(q, -1)) for q in range(1, 17))

    dips = [DIP_BANKS[0][1][0:4], DIP_BANKS[0][1][4:8], DIP_BANKS[1][1][0:4], DIP_BANKS[1][1][4:8]]
    entries = [obj(("Tab", 1), ("SubTab", 1), ("Bank Direction", "Column"), ("Q-Links", qmap_cols(FACE_COLS))),
               obj(("Tab", 2), ("SubTab", 1), ("Bank Direction", "Column"), ("Q-Links", qmap_cols(HID_COLS))),
               obj(("Tab", 3), ("SubTab", 1), ("Bank Direction", "RowTopDown"), ("Q-Links", qmap_rows(dips))),
               obj(("Tab", 4), ("SubTab", 1), ("Bank Direction", "RowTopDown"), ("Q-Links", qmap_rows([["MIDI Ch"]]))),
               obj(("Tab", 5), ("SubTab", 1), ("Bank Direction", "RowTopDown"),
                   ("Q-Links", qmap_rows(bent_board.qlink_rows(bent_spec.SPEC))))]
    prog = qmap_rows([["Level", "Repeats", "Size", "Modify"], ["Spread", "Scan", "Mod Number", "Mod Bank"],
                      ["Mode", "Engage", "Loop", "Scan Hold"], ["Ramp Speed", "Glide", "Expression", "Clear"]])
    return obj(("version", 4), ("info", obj(("version", 1), ("type", "CompleteDescription"))),
               ("Screen Mode Q-Links", obj(("version", 4), ("map", entries))),
               ("Program Mode Q-Links", prog))


# ------------------------------------------------------------------------------------------------------------------
# Previews
# ------------------------------------------------------------------------------------------------------------------
DEMO = {"Level": 80, "Modify": 92, "Mod Number": 0, "Repeats": 72, "Spread": 28, "Mod Bank": 2, "Preset": 1,
        "Size": 45, "Scan": 40, "Mode": 0, "Engage": 1, "Ramp Speed": 64, "Dry Kill Type": 0, "MIDI Clock": 0,
        "Glide": 64, "Memory Dry": 1, "Ramping": 1, "Expression": 0, "Trails": 0, "Exp Active": 0,
        "Collect": 1, "Ramp Size": 1, "Bounce": 1, "MIDI Ch": 2, "Tap LED": 1, "Preset LED": 0, "Bypass LED": 1}
KNOB_RANGE = {"MIDI Ch": (1, 16)}
DEMO_TEXT = {"Level": "80", "Modify": "Fwd 1.4x", "Repeats": "72", "Spread": "150 ms", "Size": "620 ms", "Scan": "31%",
             "Ramp Speed": "1.73 s", "Glide": "300 ms", "Expression": "0", "MIDI Ch": "2"}


def norm_of(p):
    v = DEMO.get(p, 0)
    if p in CHOICES:
        return v / max(1, len(CHOICES[p]) - 1)
    if p in BOOLS:
        return float(v)
    lo, hi = KNOB_RANGE.get(p, (0, 127))
    return (v - lo) / (hi - lo)


def frame(img, k, frames):
    hh = img.height // frames
    return img.crop((0, k * hh, img.width, (k + 1) * hh))


def render_preview(bg, widgets, assets, qrect=None):
    im = bg.copy()
    d = ImageDraw.Draw(im, "RGBA")
    vf = font(FONT_SEMI, 17)
    for wd in widgets:
        p, k = wd["param"], wd["kind"]
        if skin.baked(wd):
            skin.preview(im, wd, assets, norm_of, DEMO_TEXT.get(p, str(DEMO.get(p, ""))), font(FONT_SEMI, 21), value_col)
        elif k == "knob":
            s = wd["size"]
            fi = int(round(norm_of(p) * 126))
            im.alpha_composite(frame(assets[wd["strip"]], fi, 127), (wd["cx"] - s // 2, wd["cy"] - s // 2))
            py_ = wd["cy"] - s // 2 + s + wd["pill"]
            tracked(d, (wd["cx"], py_ + VAL_H / 2), DEMO_TEXT.get(p, str(DEMO.get(p, ""))), vf, rgba(wd["vcol"]), track=0.5)
        elif k == "lever":
            s = wd.get("size", TOG)
            n = wd["frames"]
            fi = int(round(norm_of(p) * (n - 1)))
            im.alpha_composite(frame(assets[wd["strip"]], fi, n), (wd["cx"] - s // 2, wd["cy"] - s // 2))
        elif k in ("legend", "pill"):
            on = (int(round(norm_of(p) * (wd["n"] - 1))) == wd["idx"]) if wd["n"] > 1 else norm_of(p) >= 0.5
            im.alpha_composite(assets[wd["img"] + ("_on.png" if on else "_off.png")], (wd["x"], wd["y"]))
        elif k in ("stomp", "button"):
            s = wd["size"]
            on = norm_of(p) >= 0.5
            img = assets["stomp_on.png" if on else "stomp_off.png"] if k == "stomp" else assets[wd["on"] if on else wd["off"]]
            im.alpha_composite(img, (wd["cx"] - s // 2, wd["cy"] - s // 2))
        elif k == "led":
            s = wd["size"]
            im.alpha_composite(frame(assets[wd["strip"]], int(DEMO.get(p, 0)), wd["frames"]), (wd["cx"] - s // 2, wd["cy"] - s // 2))
        elif k == "dip":
            im.alpha_composite(assets["dip_on.png" if DEMO.get(p, 0) else "dip_off.png"], (wd["x"], wd["y"]))
    if qrect:
        x, y, w, h = map(int, qrect.split())
        d.rounded_rectangle([x, y, x + w, y + h], radius=10, outline=(255, 120, 20, 255), width=3)
    return im


# ------------------------------------------------------------------------------------------------------------------
def check_params(params_json):
    with open(params_json, encoding="utf-8") as f:
        params = json.load(f)["params"]
    names = [p["name"] for p in params]
    if names != PARAMS:
        for i, (a, b) in enumerate(zip(names, PARAMS)):
            if a != b:
                sys.exit('make_skin: parameter %d is "%s", the skin expects "%s"' % (i, a, b))
        sys.exit("make_skin: the plugin has %d parameters, the skin expects %d" % (len(names), len(PARAMS)))
    for p in params:
        if p["name"] in CHOICES and p.get("choices") and p["choices"] != CHOICES[p["name"]]:
            sys.exit("make_skin: choices of %s differ: %s" % (p["name"], p["choices"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("params")
    ap.add_argument("out")
    ap.add_argument("--preview")
    ap.add_argument("--scene", help="only write the 3D scene for tools/stomp3d/bake.py into this folder")
    ap.add_argument("--marker-font", default="sedgwick", help="sedgwick (ships) or a path to a font for mock-ups only")
    a = ap.parse_args()
    if a.marker_font != "sedgwick":
        bent_board.set_marker_font("slopdogz", a.marker_font)
    check_params(a.params)
    if a.scene:
        face3d.build(face_widgets()).export(a.scene)
        return
    global CH
    CH = stomp3d.Chassis(CHASSIS)
    fw, mw = skin.place(CH, face_widgets()), midi_widgets()
    if os.path.isdir(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)
    assets = {}

    def save(name, im):
        assets[name] = im
        im.save(os.path.join(a.out, name), optimize=True)

    save("knob_mid.png", knob_strip(MIDI_KNOB))
    skin.save_parts(CH, fw, save, {"white": dict(color=(24, 32, 74), width=4.6, edge=(255, 255, 255, 150))}, FONT_SEMI)
    for wd in mw:
        if wd["kind"] == "pill":
            save(wd["img"] + "_on.png", pill_button(wd["text"], True, wd["w"], wd["h"], PRINT, text_on=BODY_HI))
            save(wd["img"] + "_off.png", pill_button(wd["text"], False, wd["w"], wd["h"], PRINT, off_bg=rgba(BODY_HI, 200)))
    save("dip_on.png", dip_switch(True, DIP_W, DIP_H))
    save("dip_off.png", dip_switch(False, DIP_W, DIP_H))
    pills = {}
    for name, rgba_ in (("light", (255, 250, 230, 150)), ("dark", (255, 255, 255, 26))):
        big = Image.new("RGBA", (110 * SS, VAL_H * SS), (0, 0, 0, 0))
        ImageDraw.Draw(big).rounded_rectangle([0, 0, 110 * SS - 1, VAL_H * SS - 1], radius=VAL_H * SS // 2, fill=rgba_)
        pills[name] = downsample(big, 110, VAL_H)

    bg_pedal = draw_pedal_tab()
    bg_dips, bg_midi = draw_dips_tab(), draw_midi_tab()
    # value pills are printed into the backgrounds (an Image widget under the value label is not drawn on the MPC)
    for bg, widgets in ((bg_midi, mw),):
        for wd in widgets:
            if wd["kind"] == "knob":
                pill = pills["dark" if wd["vcol"] == HID_TEXT else "light"]
                bg.alpha_composite(pill, (wd["cx"] - 55, wd["cy"] - wd["size"] // 2 + wd["size"] + wd["pill"]))
    for n, im in (("bg_pedal.png", bg_pedal), ("bg_dips.png", bg_dips), ("bg_midi.png", bg_midi)):
        im.convert("RGB").save(os.path.join(a.out, n), optimize=True)
        assets[n] = im

    # BENT page: the circuit-bent memory board (tools/bent_board.py + tools/bent_spec.py)
    bg_bent = bent_board.render_page(bent_spec.SPEC)
    bg_bent.save(os.path.join(a.out, "bg_bent.png"), optimize=True)
    for n, im in bent_board.make_assets(bent_spec.SPEC).items():
        save(n, im)

    cell_defs = {}
    for wd in mw:
        if wd["kind"] == "knob":
            name = cell_name(wd)
            if name not in cell_defs:
                cd, cw, chh = knob_cell_def(wd["strip"], wd["size"], wd["vcol"], wd["pill"])
                cell_defs[name] = cd
                cell_defs_size[name] = (cw, chh)
        if wd["kind"] == "lever":
            size = wd.get("size", TOG)
            cell_defs["lever_%s_%d" % (wd["strip"].split(".")[0], size)] = lever_def(wd["strip"], size, wd["frames"])
    cell_defs.update(skin.defs(fw, value_col))
    tui = build_tui({"face": fw, "dips": dips_widgets(), "midi": mw}, cell_defs)
    with open(os.path.join(a.out, "TUI.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(dump_json(tui) + "\n")
    with open(os.path.join(a.out, "Q-Links.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(dump_json(build_qlinks()) + "\n")

    if a.preview:
        os.makedirs(a.preview, exist_ok=True)
        for name, bg, wg, qr in (("PEDAL (clean)", bg_pedal, fw, None), ("PEDAL", bg_pedal, fw, strip_qrect(fw, 0, 0)),
                                 ("HIDDEN", bg_pedal, fw, strip_qrect(fw, 1, 1)),
                                 ("DIPS", bg_dips, dips_widgets(), dip_qrect(0)),
                                 ("MIDI", bg_midi, mw, midi_qrect())):
            render_preview(bg, wg, assets, qr).convert("RGB").save(os.path.join(a.preview, "Old Habits - %s.png" % name))
        bent_board.page_with_widgets(bg_bent, bent_spec.SPEC, assets, bent_spec.DEMO).convert("RGB").save(
            os.path.join(a.preview, "Old Habits - BENT.png"))
    total = sum(os.path.getsize(os.path.join(a.out, n)) for n in os.listdir(a.out))
    print("make_skin: %d files, %.1f KB" % (len(os.listdir(a.out)), total / 1024))


if __name__ == "__main__":
    main()
