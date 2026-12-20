#!/usr/bin/env python3
"""Builds and runs tests/dsp_test.cpp with the SDK's zig (native), from any folder."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
SDK = os.path.abspath(os.path.join(PROJ, "..", ".."))
ZIGPY = os.path.join(SDK, ".sdk-tools", "zigenv", "Scripts", "python.exe")
if not os.path.isfile(ZIGPY):
    ZIGPY = os.path.join(SDK, ".sdk-tools", "zigenv", "bin", "python")
exe = os.path.join(PROJ, "build", "dsp_test" + (".exe" if os.name == "nt" else ""))
os.makedirs(os.path.dirname(exe), exist_ok=True)
cmd = [ZIGPY, "-m", "ziglang", "c++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Wshadow", "-Werror",
       os.path.join(PROJ, "tests", "dsp_test.cpp"), "-o", exe]
subprocess.check_call(cmd)
r = subprocess.call([exe])
if r != 0:
    sys.exit(r)

# The plugin under a busy host (tests/host_stress.cpp), once as MPC hardware gets it (no MIDI) and once as desktop
# hosts get it. A few seconds each; the header of that file says how to run it for longer under sanitizers.
for midi in ("0", "1"):
    sexe = os.path.join(PROJ, "build", "host_stress_midi" + midi + (".exe" if os.name == "nt" else ""))
    subprocess.check_call([ZIGPY, "-m", "ziglang", "c++", "-std=c++17", "-O2", "-DOLD_HABITS_HOST_MIDI=" + midi,
                           "-I", os.path.join(SDK, "framework"), "-I", os.path.join(PROJ, "src"),
                           os.path.join(PROJ, "src", "OldHabits.cpp"), os.path.join(PROJ, "tests", "host_stress.cpp"),
                           "-o", sexe])
    r = subprocess.call([sexe, "2", "4"])
    if r != 0:
        sys.exit(r)
sys.exit(0)
