#!/usr/bin/env python3
"""Old Habits: test, build and check everything with Akai's MPC Plugin SDK.

    python tools/build_all.py          DSP tests, native build, skin + previews, native + arm32 + arm64, host_sim
    python tools/build_all.py test     DSP tests only

Run it with a Python that has Pillow (the skin is drawn from code). The project lives in <sdk>/plugins/Old Habits.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
SDK = os.path.abspath(os.path.join(PROJ, "..", ".."))
SLUG = "old-habits"


def step(title, cmd, cwd=None):
    print("== " + title, flush=True)
    r = subprocess.call(cmd, cwd=cwd)
    if r != 0:
        sys.exit("FAILED: " + title)


def main():
    step("DSP tests", [sys.executable, os.path.join(HERE, "run_tests.py")])
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        return
    step("native build (parameter list for the skin)",
         [sys.executable, os.path.join(SDK, "tools", "build.py"), PROJ, "--target", "native"])
    step("skin: pedal face, hidden options, dip switches, MIDI page",
         [sys.executable, os.path.join(HERE, "make_skin.py"), os.path.join(PROJ, "build", "params.json"),
          os.path.join(PROJ, "skins"), "--preview", os.path.join(PROJ, "docs", "skin-preview")])
    step("native + arm32 + arm64, validate", [sys.executable, os.path.join(SDK, "tools", "build.py"), PROJ])
    ext = ".dll" if os.name == "nt" else (".dylib" if sys.platform == "darwin" else ".so")
    host = os.path.join(SDK, ".sdk-tools", "host_sim" + (".exe" if os.name == "nt" else ""))
    step("host_sim (the MPC host's load sequence and quirks)",
         [host, os.path.join(PROJ, "build", "native", SLUG + ext), "test", "--wav", os.path.join(PROJ, "build", "test.wav")])
    print("\nOutput: " + os.path.join(PROJ, "build", "GreasyCratez - VST - Old Habits"))


if __name__ == "__main__":
    main()
