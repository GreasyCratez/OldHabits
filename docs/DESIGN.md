# Old Habits engineering notes

Signal flow, algorithms, CPU and limits. The user guide is [MANUAL.md](MANUAL.md).

Sources: the HABIT pedal manual and its MIDI manual (for control behaviour, value ranges and the CC map). All DSP
is original code.

## Files

* `src/habit_engine.h` the DSP (no framework): memory, play heads, echo, modifiers, ramper.
* `src/habit_params.h` the frozen parameter order and the CC map.
* `src/OldHabits.cpp` parameters, ramping / expression / tap / tempo sync, CC in/out, preset slots, LEDs, worker thread.
* `tools/make_skin.py` the whole skin from code (one layout table for TUI.json, Q-Links.json and the previews).
* `tools/build_all.py`, `tools/run_tests.py`, `tests/dsp_test.cpp`.

## Engine

* **Memory.** A 180 s stereo int16 ring ("3 minutes of digital tape"), written every sample while engaged (or always,
  with ALWAYS). `valid()` counts frames since the last clear and reads further back return silence, so a clear is
  O(1). Bypass dumps it (unless COLLECT or ALWAYS). COLLECT overdubs (soft-limited sum; the manual warns that
  infinite stacking clips) and pauses the memory while bypassed (with TRAILS it keeps moving forward).
* **Play heads.** Primary offset = SCAN, secondary = SCAN + SPREAD. Offsets glide (time constant from GLIDE, rate
  capped at 24x) so moving heads scrub through the tape; a one-pole darkens fast scrubbing. MANUAL: offset =
  180 s x (knob/127)^2.2 rounded to whole SIZEs. AUTO: every max(0.5 s, min(SIZE, 4 s)) the head may leave home
  (probability 6 % + 70 % x amount^2; always at max), to a whole number of SIZEs back, up to
  (4 % + 96 % x amount^1.6) of the recorded memory, stays 0.6-3 s (rounded up to SIZEs), then snaps back (4x faster
  glide). SCAN hold = auto at max. SPREAD: 0 = off, then 30 ms .. 178 s, snapped to 1/8 .. 1 SIZE below one SIZE and to
  whole SIZEs above.
* **Echo.** A 68.5 s stereo int16 line (60 s + the reach of -4x reverse grains). It is read through a two-voice
  equal-power crossfading reader, so SIZE changes jump instead of bending pitch (the manual's "clean adjustment").
  IN: write = heads + REPEATS x modified tap. OUT: write = heads + REPEATS x clean tap, output = modified tap. FEED:
  no echo feedback; memory input += REPEATS x output (through a 150 Hz high-pass, 6.5 kHz low-pass and two short
  allpasses). LOOP: write = clean tap (feedback exactly 1), no input, output modified (OUT-style).
* **Modifiers.** Speed (A1, B1): grains of W = SIZE / 2^n <= 1.5 s, the read delay moving at (1 - speed) per sample,
  10 ms splices. Trimmer (A3): slices W = SIZE / 2^n <= 2 s; the kept part (3/4 .. 1/16, start or end) is repeated to
  fill the slice. Stability (A2): random wow up to 6 ms + 6.5 Hz flutter on the read position, two one-poles from
  14 kHz down to 2.5 kHz, gentle saturation, clockwise white noise and the odd crackle. Filter (B2): TPT SVF, LP 18 kHz
  .. 230 Hz counter-clockwise, HP 30 Hz .. 5 kHz clockwise, resonance growing with the amount. Dropper (B3): slices of
  SIZE / 2^n <= 2 s cut into 2..42 slots; each slot may drop (12-62 %) by 35-100 %, abrupt (1 ms) or smooth; the
  random side reseeds each slice, the pattern side repeats the same drops every slice.
* **Mix.** Dry at unity (DRY KILL: TRUE = never, SERIES = only when bypassed). LEVEL: (k/100)^1.6 (100 = unity) on
  echo and MEMORY DRY. MEMORY DRY: the heads heard directly, always (ON, and WIPE), or only while a head moves
  (SCANNING, the default). TRAILS: bypass lets the echo ring out; turning back on clears it (unless ALWAYS / COLLECT).
* **Ramping.** BOUNCE: triangle, RANDOM = smooth random, SHAPE = square, both = stepped random; off: one ramp when
  engaged. POLARITY = rise / fall (ramp and expression direction). SWEEP: B = the knob is the top of the range, T = the
  knob is the bottom. Ramp period 30 s (0) .. 0.1 s (127).

## Interpretations (the pedal manuals give no numbers)

* A1 steps: forward 1.5x, 2x, 3x, 4x; back 0.5x, then reverse 0.5x, 1x, 1.5x, 2x, 3x, 4x. B1: 1x .. 2x forward
  clockwise; counter-clockwise through stopped (a third of the way) to 2x reverse.
* All time curves, auto-scan behaviour, spread fractions, dropper density, stability depths, ramp speed range.
* SIZE with tempo sync: 16 note values from 1/16 to 32 bars.

## CPU and memory

x86 desktop: host_sim average 0.25 % at 44.1 kHz / 128 frames; worst-case DSP test (stability + spread + auto scan
+ OUT + memory dry) 0.4 %. About 44 MB of buffers per instance at 44.1 kHz (memory 32 MB, echo 12 MB).

## BENT page (0.2.0)

Eight parameters appended after Bypass LED (ids b_rot, b_stick, b_xor, b_ghost, b_splice, b_leak, b_ram, b_bend; no
pedal CC). The engine code is in habit_engine.h ("BENT page"): control rate every 32 samples, its own RNG (brng_), and
every hook is behind `if (bend)` so Bend down is the stock engine bit for bit (DSP test 10). Rot works on the play
head reads, Bit Stick / RAM / Ghost on the memory writes (Ring::bendLast / peekAt / blendAt), Addr XOR and Leak on the
echo read, Splice on the echo write (not while LOOP) plus a bump on the output. No new buffers. The preset-slot state
parser accepts the 0.1.x parameter count; missing slot values take the parameter defaults. MANUAL.md has the user view.

Bend references (ideas only, no code): circuit-bending hacks of 1980s digital delays with 12-bit RAM (N. Collins,
*Handmade Electronic Music*), stuck and bridged RAM data lines in digital delays, XOR on a delay read address, and
tape-loop splices.

## 3D face (0.3.0)

`tools/face3d.py` holds the artwork and the hardware of the PEDAL / HIDDEN page in flat page positions. `tools/stomp3d/`
(see its README) renders it in Blender into `tools/chassis/`, and `make_skin.py` reads those pictures, so a normal build
needs no Blender. Both tabs share `bg_pedal.png`. After a change of art or layout: `bake.py`, `check.py`, `build_all.py`.
The cables are print with relief, not geometry, because they pass behind the value windows and the lettering; `cable()` builds
one from many thin passes that shrink toward the light. The three pills beside the footswitches are printed as outlines and
lit by live pictures. Hidden knobs are 72 px and 15 px lower than before, so the notes above them are clear.

## Status (0.2.0)

All offline checks pass (25 DSP checks, Akai SDK validator 0 errors / 0 warnings, host_sim PASS). Tested on an MPC
Key 61, MPC OS 3.10.1.12, on 2026-12-05 (`tested.json`). CPU and memory on the device are not measured.
