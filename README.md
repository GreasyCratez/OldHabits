# Old Habits

An echo effect with a 3 minute memory for Akai MPC standalones. HABIT-style: the screen is laid out like the pedal.

![Old Habits on the MPC screen](docs/screenshots/old-habits.png)

Not affiliated with or endorsed by the makers of the original hardware.

## Requirements

- MPC OS 3.10.1 or later.
- On the MPC, go to **Preferences > Enhancements (Beta)**. Turn on **Enable Enhancements** and **External Plugin
  Support**.

## Install

- **OpenMPC Plugin Manager:** find "Old Habits" (id `old-habits`) and install it.
- **By hand:** download `Old-Habits-<version>-mpc-sdk.zip` from the Releases page. Unzip it. Copy the folder
  `GreasyCratez - VST - Old Habits` into the folder `VST2 Plugins` at the root of an MPC drive. Restart the MPC.
- Add it as an insert effect: **External VST Plugins > GreasyCratez > Old Habits**.

## MPC Sample (Knob FX)

Old Habits also runs on the MPC Sample as Knob FX.

1. Install firmware 1.4.0 or later.
2. Go to **MIDI Config > Dev Enhancements (Beta)** and turn on **Custom Plug-In Support**.
3. Copy the plugin folder to the microSD card (SD Card Access mode).

| Knob | Normal | Shift |
|---|---|---|
| 1 | Level | Modify |
| 2 | Repeats | Spread |
| 3 | Size | Scan |

## Pages and Q-Links

Five pages. Each Q-Link bank is four controls. The tables list each bank in Q-Link order.

**PEDAL** (the pedal face; banks are columns, top to bottom):

| Bank 1 (left) | Bank 2 (centre) | Bank 3 (right) |
|---|---|---|
| Level | Repeats | Size |
| Modify | Spread | Scan |
| Mod Number (1 2 3) | Mod Bank (A OFF B) | Mode (IN OUT FEED) |
| Tap | Preset (L LIVE R) | Engage (bypass) |

**HIDDEN** (the hidden options panel on the same screen; banks are columns, top to bottom):

| Bank 1 | Bank 2 | Bank 3 |
|---|---|---|
| Ramp Speed | Glide | Expression |
| Dry Kill Type | Memory Dry | Trails |
| MIDI Clock | Ramping | Exp Active |
| Scan Hold | Clear | Loop |

**DIPS** (two strips of eight dip switches; banks are rows, left to right):

| Bank | Controls, left to right |
|---|---|
| 1 (CUSTOMIZE, switches 8-5) | Polarity, Sweep, Wipe, Latch |
| 2 (CUSTOMIZE, switches 4-1) | Always, Dry Kill, Collect, Manual |
| 3 (EXPRESSION / RAMP, switches 8-5) | Shape, Random, Bounce, Ramp Scan |
| 4 (EXPRESSION / RAMP, switches 4-1) | Ramp Spread, Ramp Modify, Ramp Size, Ramp Repeats |

**MIDI** (MIDI channel, preset save, CC chart): one Q-Link, MIDI Ch.

**BENT** (the circuit-bent memory board; banks are rows, left to right):

| Bank | Controls, left to right |
|---|---|
| 1 (top row) | Rot, Bit Stick, Addr XOR, Ghost |
| 2 (bottom row) | Splice, Leak, RAM, Bend |

Program mode Q-Links: 13-16 Level, Repeats, Size, Modify; 9-12 Spread, Scan, Mod Number, Mod Bank; 5-8 Mode,
Engage, Loop, Scan Hold; 1-4 Ramp Speed, Glide, Expression, Clear.

The full manual is in [docs/MANUAL.md](docs/MANUAL.md).

## Gallery

| | |
|---|---|
| ![PEDAL](docs/skin-preview/Old%20Habits%20-%20PEDAL.png) | ![DIPS](docs/skin-preview/Old%20Habits%20-%20DIPS.png) |
| ![HIDDEN](docs/skin-preview/Old%20Habits%20-%20HIDDEN.png) | ![BENT](docs/skin-preview/Old%20Habits%20-%20BENT.png) |

## Tested on

| Version | Device | MPC OS | Date |
|---|---|---|---|
| 0.2.0 | MPC Key 61 | 3.10.1.12 | 2026-12-05 |
| 0.2.1 | MPC Key 61 | 3.10.1.12 | 2026-12-06 |
| 0.2.2 | MPC Key 61 | 3.10.1.12 | 2026-12-12 |
| 0.2.3 | MPC Key 61 | 3.11.0.12 | 2026-12-17 |
| 0.2.4 | MPC Key 61 (32-bit) | 3.11.0.12 | 2026-12-20 |
| 0.3.0 | MPC Key 61 | 3.11.0.12 | 2026-12-22 |

Source: [tested.json](tested.json). Other MPC models are not tested: the 64-bit MPCs (Live III, XL, One G2, Key 37 G2) in particular are untested, and one crash report from them is still open (see [docs/KNOWN-ISSUES.md](docs/KNOWN-ISSUES.md)).

## Build from source

Put this folder in `plugins/` of Akai's MPC Plugin SDK. Run `python tools/build_all.py` (needs Pillow).

## Contact

Found a bug? Open an issue here with the plugin version, your MPC model and MPC OS version.
Anything else: [support@greasy.wtf](mailto:support@greasy.wtf). New releases and announcements:
[Discord](https://greasy.wtf/discord). Made something with it? We love being tagged:
[X @GreasyCratez](https://x.com/GreasyCratez) · [Instagram @greasy.wtf](https://instagram.com/greasy.wtf),
or post it in #show-and-tell on [Discord](https://greasy.wtf/discord).
All GreasyCratez plugins: [greasy.wtf/cratez](https://greasy.wtf/cratez).

## Licence

MIT, see [LICENSE](LICENSE). Skin fonts: Barlow Semi Condensed and Sedgwick Ave (SIL Open Font License 1.1, licence
files in `tools/fonts/`). All DSP is original.

## Changes

- 0.3.0 (2026-12-22): the pedal and its hidden panel are drawn in 3D: yellow enamel, round glossy patch cables that twist together down the right side, candy OLD HABITS lettering, white knobs, a midnight blue hidden panel. No cable runs under a word any more and the small words are larger. Every control keeps its place, order and Q-Link. Sound and parameters unchanged. The crash reported on 64-bit MPCs (GitHub issue #2) stays open and unconfirmed. Tested on the MPC Key 61 (MPC OS 3.11.0.12) on 2026-12-22.
- 0.2.4 (2026-12-20, test build for a still-open problem): for the crash still reported on the 64-bit MPCs (Live III, One G2) with 0.2.3. On MPC hardware the plugin no longer says it takes or sends MIDI, and no longer hands the MPC a MIDI message on every knob move (the MPC never used either; desktop hosts keep the CC map). Its background thread now starts only once the plugin is fully loaded and stops before it is unloaded. **Not confirmed as the cause, and GitHub issue #2 is NOT closed by this release**: we have no 64-bit MPC, so please report whether 0.2.4 still crashes. It runs on an MPC Key 61 (32-bit, MPC OS 3.11.0.12), which never crashed with 0.2.3 either. Sound, parameters and projects unchanged. Details: [docs/KNOWN-ISSUES.md](docs/KNOWN-ISSUES.md).
- 0.2.3 (2026-12-16): crash fix. Adding Old Habits to a track could occasionally crash the MPC: two threads set up its 3 minute memory at the same time. The memory is now allocated once when the plugin is created, and the plugin no longer calls the MPC from its own background thread. Sound, parameters and projects unchanged. Details: [docs/KNOWN-ISSUES.md](docs/KNOWN-ISSUES.md).
- 0.2.2 (2026-12-12): picking a preset in the MPC's PRESET menu now moves the knobs on the screen to the preset's values. Before, the sound changed but the knobs kept showing the old settings. Sound and parameters unchanged.
- 0.2.0 (2026-12-05): BENT page with six bends, the RAM word size and a BEND master switch. Five "Bent:" programs.
- 0.2.1 (2026-12-06): Level-matched: switching it on no longer jumps in volume against the dry signal (LEVEL set in Old Tape, Multi-Tap Maker, Aging Tape, Bent: Stuck Bits).
- 0.1.0 (2026-12-04): first version.
