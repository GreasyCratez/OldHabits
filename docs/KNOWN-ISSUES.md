# Old Habits: known issues

## Still crashing on the 64-bit MPCs with 0.2.3 (open; 0.2.4 is a test build, 2026-12-19)

**Symptom.** Two users report that the MPC crashes shortly after Old Habits is loaded on a track: on an MPC Live III
(MPC OS 3.10 and 3.11, versions up to 0.2.2) and on an MPC One G2 (3.11, with 0.2.3, GitHub issue #2). Both are
64-bit MPCs. Our own tests run on an MPC Key 61, which is 32-bit and loads a different library file, and it has not
crashed there. **The cause is not confirmed**: we have no 64-bit MPC to try it on. 0.2.4 also runs on the Key 61 without trouble (2026-12-20), which says nothing about the 64-bit MPCs. **GitHub issue #2 stays open until someone on a 64-bit MPC confirms 0.2.4.**

**If you have a Live III, XL, One G2 or Key 37 G2**, please tell us in the GitHub issue or on
[Discord](https://greasy.wtf/discord):

* the Old Habits version your MPC shows, and your MPC OS version
* whether it crashes by itself a few seconds after loading, or only once you touch a knob or a switch
* whether 0.2.4 still does it

### What we checked

* The 0.2.3 files on GitHub are the ones we built (same checksums), so the 0.2.3 fix below did ship.
* 0.2.3 ran without a memory error under a busy test host on a 64-bit PC (`tests/host_stress.cpp`, built with the
  address and undefined-behaviour sanitizers): about 120,000 audio blocks while a second thread changed the sample
  rate, parameters, programs and state. The thread sanitizer found one fault of ours, the second point below.
* What Old Habits did that no other GreasyCratez plugin does: it told the host that it takes and sends MIDI, and it
  handed the host a MIDI message (the pedal's CC) on every knob move, and sometimes when a track is prepared. The
  MPC is documented to accept plugin MIDI and discard it, but that was observed on the 32-bit MPCs.

### What 0.2.4 changes

* **No MIDI on MPC hardware.** Built for an MPC (32-bit or 64-bit), the plugin no longer says it takes or sends
  MIDI and makes no MIDI call to the host. Nothing is lost on an MPC, which sends effects no MIDI and ignores theirs.
  Desktop hosts keep the CC map both ways.
* **The background thread starts later and stops earlier.** It used to start while the plugin was still being put
  together and to run for a moment while it was already being taken apart. Neither is known to have caused a crash;
  the second could only matter when a plugin is removed.

Still unchanged, and the next thing to look at if 0.2.4 crashes too: the three LED parameters (tap, preset, bypass)
are reported to the MPC from the audio thread a few times a second, starting 2 s after the plugin opens.

The sound, parameters, programs, saved projects and the MPC Sample knob mapping are unchanged.

## Crash shortly after adding Old Habits to a track (fixed in 0.2.3, 2026-12-16)

**Symptom.** A user reported that the MPC sometimes crashes right after Old Habits is added to a track as an insert.
It does not happen every time. Versions 0.1.0 to 0.2.2 are affected.

**Have you seen it?** If your MPC froze or rebooted while adding Old Habits (or within a few seconds of adding it),
tell us on [Discord](https://greasy.wtf/discord) or in a GitHub issue on this repository. Please say:

* your MPC model and firmware (for example Key 61, 3.10.1)
* the Old Habits version (shown in the plugin list or in `version.xml`)
* whether it happened while adding it, while loading a project, or while changing the sample rate / audio settings
* whether 0.2.3 still does it

That tells us whether other people hit it, and whether other GreasyCratez plugins need the same fix (see the end of
this page).

### Cause

Two thread-safety faults, both in the plugin (not the MPC):

1. **Two threads building the 3 minute memory at once (the crash).** Old Habits keeps about 46 MB of tape (3 minutes
   of memory plus the echo line). Up to 0.2.2 it allocated that in `prepare()`. When a plugin is added to a track, the
   MPC can call `prepare()` / resume on its UI thread while its audio thread is already calling `process()`; the SDK
   allowed for this (host contract). The SDK's lazy prepare then started
   `prepare()` on both threads together, and both threads reallocated the same buffers. That corrupts memory, and the
   MPC crashes. Zeroing 46 MB takes tens of milliseconds on the MPC's ARM CPU, so the window is wide, but whether it
   hits depends on timing, which is why it happens only sometimes.
2. **Host calls from the plugin's own thread.** The worker thread that runs the LEDs, the momentary buttons and the
   preset toggle called the host (`audioMasterAutomate`) directly from its own thread, starting about a second after
   load. The tap LED blinks on every echo, so this was a steady stream of calls, made while the MPC may still be
   setting the new insert up. It did not cause the crash in our test, but it is not a safe pattern either.

### Reproduction (on a PC)

A small test host runs the MPC's "add to track" order: open, set the block size, start the audio thread, then set the
sample rate and resume from the UI thread three times while audio is running. 40 plugins are opened and closed this
way per run.

| Build | Result |
|---|---|
| 0.2.2 | crashed (segmentation fault) in 3 of 3 runs, after 1 to 6 plugins |
| 0.2.3 | 3 runs of 40 plugins, no crash |

With safe ordering (prepare before audio, 3 s of audio): 0.2.2 made 38 host calls, all 38 from its own worker thread;
0.2.3 made 22, none from a foreign thread.

### Fix (0.2.3)

* The whole tape is allocated once, in the constructor, for up to 48 kHz (the MPC runs at 44.1 or 48 kHz).
  `Engine::prepare()` reuses that storage and never allocates at those rates (`Ring::fit`).
* `prepare()` and `reset()` only leave a note; the audio thread applies it at the start of its next block, so only
  one thread ever touches the engine. This is the same pattern Lost Habits uses.
* The worker thread no longer calls the host. It raises a flag; the audio thread reports at most 8 parameters a block,
  and nothing in the first 2 s after the plugin opens or a project loads (the same rules as `gc_preset_report.h`).
* `process()` ignores a block with missing buffers instead of reading them.

The sound, parameters, programs, saved projects and the MPC Sample knob mapping are unchanged.
Cost: the memory is allocated when the plugin is created instead of when it is first prepared. The amount is the same
(about 46 MB per instance).

### Other GreasyCratez plugins

Any plugin that allocates in `prepare()`, or calls the host from a thread of its own, can have the same fault. An
audit of all 96 plugins (2026-12-16, PC only, same race test) is in
`GreasyCratez-Handbook/audits/prepare-race-2026-12.md`:

* crashed in the race test (allocation in `prepare()`): Minicosm, Control98, Paint98, Revolver, The Lost Hertz,
  Murmur, HyperNova, GreasyDrumz, Murmur FX, Pimp. ChipCore has the fault but did not crash.
* a thread of their own that calls the host: steadily (Paint98, Milkcratez), in bursts on open (TouchEQ 8, Wavez), or
  only on an action (Revolver, Murmur, HyperNova, Control98, Grit, Loopsy, Strain, Choruz, Skullcrushz).
* none of these is fixed yet. The audit recommends fixing the root cause once in the SDK (`framework/mpc_plugin.h`),
  then rebuilding these plugins.

Lost Habits was already built the safe way: it starts no threads and allocates in its constructor.
