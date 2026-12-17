# Old Habits: known issues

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
