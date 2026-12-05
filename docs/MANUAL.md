# Old Habits manual

Version 0.2.0. Old Habits is a stereo echo effect with a 3 minute memory. It is HABIT-style: the controls, dip
switches and MIDI CC values follow the HABIT pedal. Not affiliated with or endorsed by the makers of the original
hardware.

## How it works

The plugin has two parts:

- **Memory.** A stereo buffer of 3 minutes. It records the input all the time while the effect is on.
- **Echo.** A delay line of 50 ms to 60 s with feedback (REPEATS) and a modifier (MODIFY).

Two play heads read the memory. The primary head reads at the SCAN position. The secondary head reads further back,
at SCAN plus SPREAD. The heads feed the echo. When a head moves, it plays through the recorded audio.

Signal flow:

```
input --+------------------------------------------------- dry --------------------+
        +--> MEMORY (3 min) <-- FEED (output fed back) <--------------------------+
                |  primary head (SCAN), secondary head (SCAN + SPREAD)             |
                +---------------------- MEMORY DRY (heads heard directly) ---------+
                v                                                                  |
              ECHO (SIZE, REPEATS, modifier IN or OUT) -------- LEVEL -------------+--> output
```

## Pages

The plugin has five pages: PEDAL, HIDDEN, DIPS, MIDI and BENT. Touch a control to put its Q-Link bank on the
Q-Link knobs. Drag a knob to change it. Double-tap a knob to open the large editor. To set a three-way toggle, touch
its legend (for example 1, 2 or 3) or drag the lever.

### PEDAL

The pedal face. Three vertical strips. Each strip is one Q-Link bank (a column, top to bottom).

| Control | Range | Default | Function |
|---|---|---|---|
| Level | 0-127 | 80 | Sets the echo volume. 100 is unity gain. |
| Modify | 0-127 | 64 | Sets the amount of the selected modifier. 64 (noon) is neutral for all modifiers. |
| Mod Number | 1, 2, 3 | 1 | Selects the modifier in the bank. |
| Tap | button | | Two taps set SIZE. |
| Repeats | 0-127 | 50 | Sets the number of echoes. 127 (Infinite) keeps the echo at a stable level. |
| Spread | Off, 30 ms-178 s | Off | Adds a second echo from further back in the memory. Values lock to SIZE. |
| Mod Bank | A, Off, B | Off | Selects modifier bank A or B, or no modifier. |
| Preset | L, LIVE, R | LIVE | Recalls preset slot L or R. LIVE uses the controls as they are. |
| Size | 50 ms-60 s | 620 ms | Sets the echo time. A change jumps to the new time with a crossfade (no pitch bend). |
| Scan | Off, 1 %-Always | Off | Sets how often the primary head moves back into the memory. With the MANUAL dip on, it sets a fixed position from Now to 3 minutes back. |
| Mode | IN, OUT, FEED | IN | IN: the modifier is in the echo loop. OUT: the modifier is after the echo. FEED: the output goes back into the memory, and REPEATS sets that feedback. |
| Engage | on, off | on | Turns the effect on or off (bypass). |

The modifiers:

| Bank | 1 | 2 | 3 |
|---|---|---|---|
| A | Stepped speed: octaves and fifths, from 4x reverse to 4x forward | Stability: wow, flutter and darker tone; clockwise adds tape noise | Trimmer: keeps part of each slice and repeats it, synced to SIZE |
| B | Smooth speed: 2x reverse to stopped to 2x forward | Filter: low-pass (counter-clockwise) or high-pass (clockwise) with resonance | Dropper: random or pattern drop-outs |

LEDs: the left LED blinks at SIZE (amber while scanning). The centre LED shows the preset slot and flashes on save
or clear. The right LED is red when the effect is on, amber and blinking in LOOP, violet with ALWAYS, and green and
blinking when COLLECT holds audio.

The small buttons beside the footswitches are the hold functions: SCAN and CLEAR at the left, LOOP at the right.

### HIDDEN

The hidden options panel, on the same screen as the pedal face. Three Q-Link columns, top to bottom.

| Control | Range | Default | Function |
|---|---|---|---|
| Ramp Speed | 30 s-0.1 s | 1.7 s | Sets the period of ramping. |
| Dry Kill Type | True, Series | True | True: no dry signal when DRY KILL is on. Series: dry signal only while bypassed. |
| MIDI Clock | Ignore, Listen | Ignore | Listen: SIZE follows the MPC tempo in note values from 1/16 to 32 bars (60 s maximum). |
| Scan Hold | on, off | off | Moves the primary head as if SCAN is at maximum. |
| Glide | 30 ms-3 s | 300 ms | Sets how fast the play heads move to a new position. |
| Memory Dry | Off, Scanning, On | Scanning | Plays the heads directly: never, only while a head moves, or always. |
| Ramping | Stop, Run | Run | Starts or stops ramping. |
| Clear | button | | Clears the memory. |
| Expression | 0-127 | 0 | Acts as the expression pedal when Exp Active is On. |
| Trails | Off, On | Off | On: the echo continues after bypass. |
| Exp Active | Off, On | Off | On: Expression controls the ramp targets, or LEVEL if no ramp dip is on. |
| Loop | on, off | off | Freezes the echo as a loop (feedback 1). You can play over it. SIZE still changes the loop. |

### DIPS

The two dip switch strips, as on the top edge of the pedal. ON is up. Four Q-Link banks, each a row of four adjacent
switches (left to right). This page keeps rows because the dip switches are a horizontal strip.

CUSTOMIZE strip (switches 8 to 1, left to right):

| Switch | Function |
|---|---|
| Polarity | Sets the ramp and expression direction: Rise or Fall. |
| Sweep | Bottom: the knob sets the bottom of the range. Top: the knob sets the top. |
| Wipe | Mutes the echo. You hear the memory directly. |
| Latch | Hold functions latch (kept for presets and the CC map; on the screen they always latch). |
| Always | The memory records also while bypassed. |
| Dry Kill | Removes the dry signal (see Dry Kill Type). |
| Collect | The memory overdubs: new audio layers on top of old audio. The memory is kept through bypass. |
| Manual | SCAN sets a fixed position in the memory (a pre-delay) instead of auto-scan. |

EXPRESSION / RAMP strip (switches 8 to 1, left to right):

| Switch | Function |
|---|---|
| Shape | Ramp wave. Shape alone: square. Random alone: smooth random. Both: stepped random. Neither: triangle. |
| Random | See Shape. |
| Bounce | On: continuous motion. Off: one ramp when the effect turns on. |
| Ramp Scan, Ramp Spread, Ramp Modify, Ramp Size, Ramp Repeats | The knob follows the ramp or the expression. |

The dip settings are saved with each preset slot and with the project.

### MIDI

| Control | Range | Default | Function |
|---|---|---|---|
| MIDI Ch | 1-16 | 2 | The MIDI channel of the CC map. One Q-Link. |
| Save L | button | | Stores the current sound in preset slot L. |
| Save R | button | | Stores the current sound in preset slot R. |

The right half of the page shows the CC map. Every parameter value is the CC value of the hardware pedal. The MPC
sends no MIDI to effects and ignores MIDI from plugins, so the map is for reference. See [CC-MAP.md](CC-MAP.md).

### BENT

The memory board after a circuit bend. Two Q-Link banks: the top row and the bottom row, left to right. These
parameters are plugin-only (no CC). **Bend is the master switch. When Bend is down, all bends are off and the output
is identical to the stock plugin, sample for sample.** All bend knobs start at 0 (Off).

| Control | Range | Function |
|---|---|---|
| Rot | Off, 1-100 % | The older the audio a head reads, the fewer bits and the less bandwidth it has: from 16 bits / 18 kHz to 4 bits / 250 Hz at 3 minutes back. |
| Bit Stick | Off, 1-100 % | Flips single bits at random, and makes a data line stick high, stick low or invert for 10-250 ms. The damage is written into the memory and comes back when a head reads that place again. |
| Addr XOR | Off, 1-100 % | For 1-4 eighths of SIZE at a time, scrambles the echo read address. The echo jumps in power-of-two parts of SIZE, with a 5 ms crossfade. |
| Ghost | Off, 1-100 % | Up to about 3 times per second, writes 20-200 ms of the input into a random old place in the memory. Needs 1 s of recorded memory. |
| Splice | Off, 1-100 % | Each SIZE lap adds a bump and a small random level and tone step that builds up in the repeats. The level step is limited to +5 % per lap. In LOOP you hear only the bump. |
| Leak | Off, 1-100 % | The echo read point drifts slowly, up to about +-1.2 % (+-20 cents) in pitch. At 0 it goes back to its start position. |
| RAM | 16, 12, 8 | The memory word size in bits. |
| Bend | down, up | Down: stock plugin. Up: the bends are on. |

## Presets

### Preset slots

1. Set the sound.
2. On the MIDI page, touch SAVE L or SAVE R.
3. On the PEDAL page, set the Preset toggle to L or R to recall the slot.
4. Set the toggle to LIVE to go back to the controls.

The slots are saved with the project. Footswitch states (bypass, loop, scan hold) are not part of a preset.

### Programs

24 built-in programs:

| # | Name | # | Name |
|---|---|---|---|
| 1 | Init | 13 | Backwards |
| 2 | Plain Echo | 14 | Drone Wash |
| 3 | Long Memory | 15 | Multi-Tap Maker |
| 4 | Wandering | 16 | Song Collector |
| 5 | Pre-Delay | 17 | Square Size |
| 6 | Twin Taps | 18 | Random Size |
| 7 | Two Places | 19 | Aging Tape |
| 8 | Tumbling Pitch | 20 | Bent: 16-Second Grit |
| 9 | Thinning Out | 21 | Bent: Stuck Bits |
| 10 | Old Tape | 22 | Bent: Address Shuffle |
| 11 | Sliced | 23 | Bent: Haunted Memory |
| 12 | Crumble | 24 | Bent: Leaky Loop |

## Procedures

### Set the echo time with Tap

1. Touch Tap two times at the tempo you want.
2. Read the new time on the Size knob.

### Lock the echo to the MPC tempo

1. On the HIDDEN page, set MIDI Clock to Listen.
2. Turn Size to select a note value (1/16 to 32 bars).

### Play a phrase from the past

1. Play into the effect. The memory records for up to 3 minutes.
2. On the DIPS page, set Manual to on.
3. Turn Scan to set how far back the head reads (from Now to -180 s).

### Make a loop

1. Play a phrase.
2. Touch LOOP (PEDAL page, beside the right footswitch).
3. Play over the loop.
4. Touch LOOP again to release it.

### Clear the memory

1. Touch CLEAR (PEDAL page, beside the left footswitch, or HIDDEN page).

### Use the bends

1. Go to the BENT page.
2. Turn one bend knob above 0.
3. Set Bend to up.
4. Set Bend to down to hear the stock sound again.

## Differences from the pedal

- The plugin is stereo in and stereo out. The memory and the echo are stereo.
- The hold functions (LOOP, SCAN, CLEAR) are buttons on the screen.
- LEVEL stays LEVEL while ramping. Ramp Speed has its own knob on the HIDDEN page.
- The MPC has no expression input. Expression acts as the pedal when Exp Active is On.
- Glide is plugin-only.
- MIDI Clock starts at Ignore.

## Limits and CPU

- Memory: each instance uses about 44 MB at 44.1 kHz (3 minute memory plus the 60 s echo, 16-bit). Use one or two
  instances.
- CPU on a desktop computer: 0.26 % of one core in Akai's host simulator. The worst-case DSP test uses 0.43 %, and
  0.66 % with all bends at maximum. The MPC is slower. CPU on the MPC is not measured.
- Tested on an MPC Key 61 with MPC OS 3.10.1.12 (version 0.2.0). Other models are not tested.
