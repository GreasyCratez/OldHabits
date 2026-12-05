// habit_params.h - Old Habits parameter list and its map onto the HABIT pedal's MIDI CCs.
//
// SPDX-License-Identifier: MIT
//
// PARAMETER ORDER IS FROZEN (saved projects, the skin, Q-Links and the MPC Sample knob mapping depend on it).
// Only ever append.
//
// Knobs hold the pedal's own MIDI value (0..127) and three-way toggles the pedal's position, so a plugin value is
// what the real pedal wants on its CC (Habit MIDI manual). kCC is that map; docs/CC-MAP.md and the MIDI tab print it.

#pragma once

namespace habitp {

enum P
{
    // --- pedal face: one Q-Link column per vertical strip (PEDAL tab) ---------------------------------------------
    kLevel, kModify, kModNum, kTap,             // left:    LEVEL (RAMP), MODIFY, [1 2 3], TAP/HOLD footswitch
    kRepeats, kSpread, kModBank, kPreset,       // centre:  REPEATS, SPREAD, [A OFF B], preset toggle
    kSize, kScan, kMode, kEngage,               // right:   SIZE, SCAN, [IN OUT FEED], BYPASS footswitch
    // --- hidden options and footswitch holds (HIDDEN tab) ----------------------------------------------------------
    kRampSpeed, kDryKillType, kMidiClock, kScanHold,   // ramp speed (LEVEL while ramping), DRY KILL type, clock, L hold
    kGlide, kMemDry, kRamping, kClear,                 // scan glide (plugin only), MEMORY DRY, ramping run, both hold
    kExpression, kTrails, kExpActive, kLoop,           // expression, TRAILS, "a pedal is plugged in", R hold
    // --- dip switches: CUSTOMIZE (1..8) and EXPRESSION / RAMP (1..8) ---------------------------------------------
    kDipManual, kDipCollect, kDipDryKill, kDipAlways, kDipLatch, kDipWipe, kDipSweep, kDipPolarity,
    kDipRepeats, kDipSize, kDipModify, kDipSpread, kDipScan, kDipBounce, kDipRandom, kDipShape,
    // --- MIDI / presets ---------------------------------------------------------------------------------------------
    kMidiCh, kSaveL, kSaveR,
    // --- read-only, for the screen --------------------------------------------------------------------------------
    kTapLed, kPresetLed, kBypassLed,
    // --- BENT page (0.2.0, appended): circuit bends, plugin only, all inert while Bend is down --------------------
    kBRot, kBStick, kBXor, kBGhost, kBSplice, kBLeak, kBRam, kBend,
    kNumParams
};

// CC number per parameter (-1 = plugin only). Habit MIDI manual: knobs 14-20, toggles 21-23 (values 1, 2, 3),
// bypass 102, tap 93, loop 24, scan 25, clear 26, expression 100, MIDI clock ignore/listen 51.
constexpr int kCC[kNumParams] = {
    14, 17, 21, 93,
    15, 18, 22, -1,
    16, 19, 23, 102,
    20, -1, 51, 25,
    -1, -1, -1, 26,
    100, -1, -1, 24,
    -1, -1, -1, -1, -1, -1, -1, -1,
    -1, -1, -1, -1, -1, -1, -1, -1,
    -1, -1, -1,
    -1, -1, -1,
    -1, -1, -1, -1, -1, -1, -1, -1,
};

// Three-way toggles: CC values 1, 2, 3 for the three positions.
inline int triToCC(int pos) { return pos + 1; }
inline int triFromCC(int v) { return v <= 1 ? 0 : (v == 2 ? 1 : 2); }

}  // namespace habitp
