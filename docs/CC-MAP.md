# Old Habits: CC map

This map comes from the HABIT pedal's MIDI manual. Each plugin parameter value is the CC value of the pedal. A MIDI
track on the MPC can send the same values to the hardware pedal through a MIDI interface. The default MIDI channel is 2.
The MPC sends no MIDI to effect plugins and ignores MIDI from them, so on the MPC the plugin does not send or receive
these CCs.

| CC | Control | Values |
|---|---|---|
| 14 | LEVEL | 0-127 |
| 15 | REPEATS | 0-127 |
| 16 | SIZE | 0-127 |
| 17 | MODIFY | 0-127 |
| 18 | SPREAD | 0-127 |
| 19 | SCAN | 0-127 |
| 20 | RAMP (speed) | 0-127 |
| 21 | MOD NUMBER | 1, 2, 3 |
| 22 | MOD BANK | 1 = A, 2 = OFF, 3 = B |
| 23 | MODE | 1 = IN, 2 = OUT, 3 = FEED |
| 24 | LOOP (right hold) | 0 off, 1+ on |
| 25 | SCAN (left hold) | 0 off, 1+ on |
| 26 | CLEAR (both hold) | any value |
| 51 | MIDI CLOCK | 0 ignore, 1+ listen |
| 93 | TAP TEMPO | any value |
| 100 | EXPRESSION | 0-127 |
| 102 | BYPASS / ENGAGE | 0 off, 1+ on |
| PC | presets | PC 0 = live, 1 = right slot, 2 = left slot (save: PC while holding both switches) |

The MIDI manual has no CCs for the dip switches or the hidden options. In the plugin they are normal parameters:
you can automate them, and the project and the preset slots save them.

Toggle readings: 0 or 1 = first position, 2 = middle, 3 or more = last.
