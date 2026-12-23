"""stomp3d.skin: the glue between a flat widget table and the baked page. make_skin.py uses four calls:

    face = skin.place(ch, face_widgets(), win=(WIN_W, WIN_H))      flat widgets -> widgets with screen boxes
    skin.save_parts(ch, face, save, pointers, FONT)                every film strip / picture of the baked page
    cell_defs.update(skin.defs(face, colour))                      component definitions
    ch_.append(skin.entry_for(wd, H, remap))                       a TUI child, for every widget where skin.baked(wd)
    skin.preview(im, wd, assets, norm_of, text, font)              the same in render_preview

Widget kinds (positions are FLAT page pixels, the ones the old skin used):
  knob    param cx cy size style wy [wx ww wh]      wy = centre of its value window
  lever   param cx cy pos [s]                       pos = lean per choice: (-1, 0, 1), (1, 0, -1), (-1, 1)
  legend  param idx n x y w h img text fg hi size [rotated track on_fg]
  stomp   param cx cy size                          clear button over the rendered switch
  led     param cx cy colors strip frames           frames = 1 + the colours the PARAMETER itself steps through
  ledover param also base img [frame]               a further colour of LED `base`, shown while param and also are on
  button  param cx cy size (round) or w h, text or lines, sizes, ink, ink_on, on, off
Anything else is left alone: place it yourself with ch.at / ch.rect / ch.centred. Two controls of one parameter: give an "id".
MIT, (c) 2026 GreasyCratez.
"""
from gen_ui import Obj, obj, entry, component_definition, action, knob_filmstrip_data, button_data
from PIL import Image

import stomp3d

FONT_NAME = "Titillium Web"


def ident(w):
    return w.get("id", w["param"])


def _file(kind, w):
    return "%s_%s.png" % (kind, "".join(c if c.isalnum() else "_" for c in ident(w)).lower())


def scene(sc, widgets, font, window, rim=(110, 80, 114), key=(50, 46, 54), knob_style=None):
    """Put the table's hardware into the scene. window / rim: a colour or f(widget) -> colour; key likewise."""
    col = lambda c, w: c(w) if callable(c) else c  # noqa: E731
    for w in widgets:
        k = w["kind"]
        if k == "knob":
            sc.knob(ident(w), w["cx"], w["cy"], w["size"], w.get("style", knob_style))
            if w.get("wy") is not None:
                sc.window(w.get("wx", w["cx"]), w["wy"], w["ww"], w["wh"], col(window, w), rim=col(rim, w))
        elif k == "lever":
            sc.toggle(ident(w), w["cx"], w["cy"], w["pos"], w.get("s", 1.0))
        elif k == "legend":
            sc.live(w["param"] + " " + w["text"], w["x"], w["y"], w["w"], w["h"], w["size"],
                    need=stomp3d.text_width(font, w["size"], w["text"], w.get("track", 1.2)))
        elif k == "stomp":
            sc.stomp(ident(w), w["cx"], w["cy"], w["size"])
        elif k == "led":
            sc.led(ident(w), w["cx"], w["cy"], w["colors"], w.get("r", 8.5))
        elif k == "button":
            dims = dict(w=w["w"], h=w["h"]) if "w" in w else dict(d=w["size"])
            sc.key(ident(w), w["cx"], w["cy"], col(w.get("color", key), w), w["lit"], glow=w.get("glow", .8), **dims)


def place(ch, widgets, val_h=26):
    out = []
    for w in widgets:
        w = dict(w)
        k = w["kind"]
        if k == "knob":
            if w.get("wy") is None:
                s = ch.knob_size(w["size"])
                x, y = (int(round(v)) - s // 2 for v in ch.knob_at(ident(w)))
                w.update(cell=[x, max(0, y), s, s], knob=[0, min(0, y), s, s], value=None)
            else:
                w.update(ch.knob_cell(ident(w), w.get("wx", w["cx"]), w["wy"], w["ww"] - 6, val_h))
            w["strip"] = w.get("strip") or "ptr_%s_%d.png" % (w["style"], w["size"])
        elif k == "lever":
            _, w["frames"], w["box"] = ch.patch("tog", ident(w))
            w["strip"] = _file("tog", w)
        elif k in ("led", "ledover"):
            w["box"] = ch.patch("led", w.get("base") or ident(w))[2]
        elif k == "stomp":
            r = w["size"] / 2 + 3
            w["box"] = ch.rect(w["cx"] - r, w["cy"] - r - 3, 2 * r, 2 * r)
        elif k == "button":
            w["box"] = ch.patch("key", ident(w))[2]
        elif k == "legend":
            w["x"], w["y"] = ch.centred(w["x"] + w["w"] / 2, w["y"] + w["h"] / 2, w["w"], w["h"])
        out.append(w)
    return out


def baked(w):
    return "box" in w or "cell" in w


def save_parts(ch, face, save, pointers, font):
    """pointers: {style: dict(color, width, edge, ...)} for Chassis.pointer_strip."""
    save("clear.png", Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    done = set()
    for w in face:
        k = w["kind"]
        if k == "knob" and w["strip"] not in done:
            done.add(w["strip"])
            save(w["strip"], ch.pointer_strip(w["style"], w["size"], **pointers[w["style"]]))
        elif k == "lever":
            save(w["strip"], ch.patch("tog", ident(w))[0])
        elif k == "led":
            st, n, _ = ch.patch("led", ident(w))
            save(w["strip"], st.crop((0, 0, st.width, st.height // n * w["frames"])))
        elif k == "ledover":
            st, n, _ = ch.patch("led", w["base"])
            save(w["img"], stomp3d.frame(st, w.get("frame", 2), n))
        elif k == "button":
            lines = w.get("lines") or [w["text"]]
            st, _, _ = ch.text_on_key(ident(w), lines, font, w.get("sizes", [18.5] * len(lines)), w["ink"], w["ink_on"])
            save(w["off"], stomp3d.frame(st, 0, 2))
            save(w["on"], stomp3d.frame(st, 1, 2))
        elif k == "legend":
            for on in (0, 1):
                save(w["img"] + ("_on.png" if on else "_off.png"),
                     stomp3d.legend(w["text"], on, w["w"], w["h"], font, w["size"], w["fg"], w["hi"], w.get("on_fg", (255, 255, 255)),
                                    w.get("rotated", False), w.get("track", 1.2)))


def _argb(c):
    return "ff%02x%02x%02x" % tuple(c[:3])


def _label(colour, height):
    return obj(("version", 1), ("textStyle", obj(("version", 1),
               ("font", obj(("version", 1), ("name", FONT_NAME), ("style", "SemiBold"), ("height", float(height)))), ("colour", _argb(colour)),
               ("justification", "horizontallyCentred verticallyCentred"), ("case", "Original"))), ("type", "Value"), ("handleName", "Data"))


def _focus(w, h):
    return entry("focus", "Focus", obj(("version", 1), ("backgroundColour", "18ffffff"), ("outlineColour", "ffffffff"),
                                       ("backgroundInset", 2.0), ("outlineThickness", 1.0)), "0 0 %d %d" % (w, h), "No", "Show", "WhenFocussed")


def _acts(overlay):
    return [action("Mouse Down", "Q-Link", "Data", ""), action("Double Click", "Show Overlay", "Data", overlay),
            action("Enter Pressed", "Show Overlay", "Data", overlay)]


R = "%d %d %d %d"


def defs(face, colour, height=22.0):
    """colour: the live value text, a colour or f(widget) -> colour. Needs "knob overlay" and "menu overlay" in the page."""
    d = {}
    for w in face:
        if "cell" in w:
            cw, ch_ = w["cell"][2:]
            kids = [_focus(cw, ch_), entry("knob", "Knob", knob_filmstrip_data(w["strip"], 127), R % tuple(w["knob"]), "No", "Show", "Always")]
            if w["value"]:
                kids.append(entry("value", "Label", _label(colour(w) if callable(colour) else colour, height), R % tuple(w["value"]), "No", "Show", "Always"))
            d["cell " + ident(w)] = component_definition(_acts(w.get("overlay", "knob overlay")), kids, "00000000")
        elif w["kind"] == "lever":
            bw, bh = w["box"][2:]
            d["lever " + ident(w)] = component_definition(_acts("menu overlay"), [_focus(bw, bh),
                entry("lever", "Knob", knob_filmstrip_data(w["strip"], w["frames"], drag="Horizontal"), "0 0 %d %d" % (bw, bh), "No", "Show", "Always")], "00000000")
    return d


def entry_for(w, H, remap):
    k, p, i = w["kind"], w["param"], ident(w)
    data = obj(("version", 1), ("handleName", "Data"))
    if k == "knob":
        return entry(i, "cell " + i, data, R % tuple(w["cell"]), "Yes", "Hide", "Always", remap=remap)
    if k == "lever":
        return entry(i + " lever", "lever " + i, data, R % tuple(w["box"]), "Yes", "Hide", "Always", remap=remap)
    if k in ("stomp", "button"):
        on, off = ("clear.png", "clear.png") if k == "stomp" else (w["on"], w["off"])
        return entry(i, "Button", button_data(on, off, w.get("idx", 1), w.get("n", 1)), R % tuple(w["box"]), "No", "Hide", "Always", remap=remap)
    if k == "led":
        return entry(i, "Image", obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"), ("image", w["strip"]), ("numFrames", w["frames"]),
                                     ("handleName", "Data")), R % tuple(w["box"]), "No", "Hide", "Always", remap=remap)
    if k == "ledover":
        img = obj(("version", 2), ("imageType", "Regular"), ("colour", "0"), ("image", w["img"]))
        return entry(p + " led", "Image", img, R % tuple(w["box"]), "No", "Show", "Always",
                     invalidating=["IndexedEnabling/1/2/%s" % H(p), "IndexedEnabling/1/2/%s" % H(w["also"])])
    raise SystemExit("stomp3d.skin: no TUI entry for kind %r" % k)


def preview(im, w, assets, norm_of, text, font, colour):
    """Draw one baked widget at its demo value on an RGBA page. text = its value text; font = an ImageFont of about 21 px."""
    from PIL import ImageDraw
    k, v = w["kind"], norm_of(w["param"])
    fr = lambda n: stomp3d.frame(assets[w["strip"]], int(round(v * (n - 1))), n)  # noqa: E731
    if k == "knob":
        x, y = w["cell"][:2]
        im.alpha_composite(fr(127), (x + w["knob"][0], max(0, y + w["knob"][1])))
        if w["value"]:
            a, b, c, d = w["value"]
            ImageDraw.Draw(im).text((x + a + c / 2, y + b + d / 2 + 1), text, font=font, fill=tuple(colour(w) if callable(colour) else colour) + (255,), anchor="mm")
    elif k in ("lever", "led"):
        im.alpha_composite(fr(w["frames"]), tuple(w["box"][:2]))
    elif k == "ledover":
        if v >= .5 and norm_of(w["also"]) >= .5:
            im.alpha_composite(assets[w["img"]], tuple(w["box"][:2]))
    elif k == "button":
        im.alpha_composite(assets[w["on"] if v >= .5 else w["off"]], tuple(w["box"][:2]))


def qrect(face, params, pad=6, ch=None):
    """The Q-Link frame round a set: encloses every live part of these parameters as they landed, with even gaps.
    With ch (the Chassis) it also grows to take in whole any printed word it would otherwise cut through."""
    b = []
    for w in face:
        if w["param"] in params and w["kind"] != "ledover":
            x, y, cw, h = w.get("cell") or w.get("box") or (w["x"], w["y"], w["w"], w["h"])
            b.append((x, y, x + cw, y + h))
    x0, y0 = max(2, min(v[0] for v in b) - pad), max(2, min(v[1] for v in b) - pad)
    x1, y1 = min(1278, max(v[2] for v in b) + pad), min(626, max(v[3] for v in b) + pad)
    for a, c, e, f in (ch.a["texts"] * 3 if ch else ()):
        if x0 < (a + e) / 2 < x1 and c < y1 and f > y0:
            x0, y0, x1, y1 = min(x0, int(a) - 3), min(y0, int(c) - 3), max(x1, int(e) + 4), max(y1, int(f) + 4)
    return "%d %d %d %d" % (x0, y0, x1 - x0, y1 - y0)
