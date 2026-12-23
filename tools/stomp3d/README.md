# stomp3d: one kit for 3D pedal pages (pedal + hidden panel)

First used on MoodRing 0.4.0 (2026-12-22). A skin keeps its flat 1280 x 628 layout table (positions, order, Q-Links). The kit
builds the pedal and the hidden panel as two real boxes in one Blender scene on the butcher-block desk, bakes the page, and
maps every flat position to where it landed. Copy this folder to `<plugin>/tools/stomp3d/`. The normal build needs only
Pillow, numpy and the checked-in `tools/chassis/`.

| File | Job |
|---|---|
| `stomp3d.py` | `Scene` (boxes, hardware), `Print` (artwork at 4x, flat coordinates), `Chassis` (positions, pointer strips, patches) |
| `skin.py` | widget table -> scene, screen boxes, film strips, TUI parts, preview, Q-Link frames |
| `bake.py` | runs `make_skin.py --scene`, Blender (one at a time on this PC, lock file), the legibility gate, cuts the live parts |
| `check.py` | quick loop: skin + previews, Q-Link map identical, frames cut no print, logo check |
| `s3_bake.py` | the Blender side |

## Loop

    python tools/stomp3d/bake.py --check     5 s, no render: hidden / clipped / overlapping / tiny text, framing
    python tools/stomp3d/bake.py --draft     about 10 s: build/s3/out/draft.png, to judge colour and light
    python tools/stomp3d/bake.py             about 40 s: full bake into tools/chassis/, plus the contrast check
    python tools/stomp3d/check.py            10 s: skin, previews in build/prev/, Q-Links, frames, logo
    python tools/build_all.py                the real build; last

Get `--check` clean before any render. Batch your fixes: one render per round, not one per fix.

## The legibility gate (errors must be zero)

Every word drawn with `pr.text`, every live legend and every value window is ray-cast from the camera against all hardware,
with toggle bats in every position. Errors: more than 1 % hidden; under 16 px on the page; clipped by its own cell; touching
other text or a window rim; off the face; contrast under 3:1. Icons and hand-drawn words are not text: register them with
`pr.note(name, box, size, colour)` or they are not checked. Then LOOK at the pictures; the gate cannot judge beauty.

## Numbers that work

- Slabs: pedal `[10, 6, 612, 616]` height .95, panel `[658, 6, 612, 616]` height .42. Knobs 78 to 84 px, height .28 to .32.
- A knob hides about 10 px behind its top edge. Name 51 px below the knob centre, value window 79 below, 108 x 27.
- Text above a knob needs its centre 64 px over the knob's centre. Print size x 0.94 = size on the page: use 17.5 or more.
- Never let light ink meet a light shape, or dark meet dark, half way through a word: give it a plate of its own.
- Finishes: `powder`, `satin`, `gloss`, `flake` (sparkle), `hammer`, `brushed` (bare metal). Knob shapes: `dome`, `spun`
  (turned metal), `fluted`, `ring`. `pr.layer(foil=True)` / `pr.text(foil=True)` = metallic ink; `pr.raise_mask` = embossing.
- LED colours are made purer when lit; give plain ones such as (255, 70, 60).
- One pointer strip serves every knob of a style and size: fewer styles and sizes = faster loading on the MPC.

## Traps

- ImageDraw does not blend on RGBA. Translucent or blurred art goes in `with pr.layer(opacity=..) as d:`.
- A light standing where a flat top mirrors it at the lens washes the print out. The key light is placed to avoid it.
- Q-Link frames come from `skin.qrect(face, params, ch=CH)`: knobs stand up, so flat rectangles would cut their tops.
