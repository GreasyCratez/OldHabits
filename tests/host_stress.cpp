// host_stress.cpp - Old Habits under a busy host (0.2.4, after issue #2: crashes on the 64-bit MPCs).
//
// SPDX-License-Identifier: MIT
//
// One audio thread processes blocks of changing size while a "UI" thread does everything a host may do at the same
// time: sample rate / block size / resume, parameter writes (with the MPC's parameter-0 nudge), value text, programs,
// state save and load. The host callback checks every MIDI event list the plugin hands over, and that no host call
// comes from a thread of the plugin's own.
//
// Built with the plugin's source in one program, once per MIDI setting:
//   -DOLD_HABITS_HOST_MIDI=0   what MPC hardware gets: the plugin must claim no MIDI and make no MIDI call
//   -DOLD_HABITS_HOST_MIDI=1   desktop hosts: MIDI out on knob moves, every event well formed
// python tools/run_tests.py runs both for a few seconds. For a real check, build it on Linux with sanitizers:
//   g++ -std=c++17 -O1 -g -fsanitize=address,undefined -DOLD_HABITS_HOST_MIDI=0 -I<sdk>/framework -Isrc \
//       src/OldHabits.cpp tests/host_stress.cpp -o stress -lpthread && ./stress 3 6
//   (and again with -fsanitize=thread; run that one as `setarch -R ./stress 2 6`)
// Arguments: rounds (plugins opened and closed), seconds per round.
#include "mpc_vst2_abi.h"
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>

#ifndef OLD_HABITS_HOST_MIDI
#define OLD_HABITS_HOST_MIDI 1
#endif

extern "C" AEffect* VSTPluginMain(audioMasterCallback host);

static std::atomic<int> gAutomate{0}, gMidiCalls{0}, gMidiEvents{0}, gBadMidi{0}, gForeign{0};
static std::atomic<std::thread::id> gAudioTid{}, gUiTid{};
static VstTimeInfo gTime;

static VstIntPtr hostCb(AEffect*, VstInt32 op, VstInt32, VstIntPtr, void* ptr, float)
{
    switch (op)
    {
        case audioMasterVersion: return 2400;
        case audioMasterGetSampleRate: return 44100;
        case audioMasterGetBlockSize: return 128;
        case audioMasterGetTime: return (VstIntPtr)&gTime;
        case audioMasterAutomate:
        case audioMasterProcessEvents:
        {
            const auto t = std::this_thread::get_id();
            if (t != gAudioTid.load() && t != gUiTid.load()) ++gForeign;
            if (op == audioMasterAutomate) { ++gAutomate; return 0; }
            ++gMidiCalls;
            const VstEvents* evs = (const VstEvents*)ptr;
            if (evs == nullptr || evs->numEvents <= 0 || evs->numEvents > 1024) { ++gBadMidi; return 0; }
            for (int i = 0; i < evs->numEvents; ++i)
            {
                const VstMidiEvent* me = (const VstMidiEvent*)evs->events[i];
                if (me == nullptr || me->type != kVstMidiType || me->byteSize != (VstInt32)sizeof(VstMidiEvent) ||
                    me->deltaFrames < 0 || ((unsigned char)me->midiData[0] & 0x80) == 0)
                    ++gBadMidi;
                ++gMidiEvents;
            }
            return 1;
        }
        default: return 0;
    }
}

static uint32_t rngState = 12345;
static uint32_t rnd() { rngState ^= rngState << 13; rngState ^= rngState >> 17; rngState ^= rngState << 5; return rngState; }

int main(int argc, char** argv)
{
    const int rounds = argc > 1 ? atoi(argv[1]) : 3;
    const int seconds = argc > 2 ? atoi(argv[2]) : 6;
    std::memset(&gTime, 0, sizeof gTime);
    gTime.sampleRate = 44100; gTime.tempo = 120; gTime.flags = kVstTempoValid | kVstTransportPlaying;
    gUiTid = std::this_thread::get_id();
    for (int r = 0; r < rounds; ++r)
    {
        AEffect* e = VSTPluginMain(&hostCb);
        if (!e) { std::printf("no effect\n"); return 2; }
        const int np = e->numParams;
        e->dispatcher(e, effOpen, 0, 0, nullptr, 0.0f);
        {   // what the plugin tells the host about MIDI
            char q1[] = "sendVstMidiEvent", q2[] = "receiveVstMidiEvent";
            const bool sends = e->dispatcher(e, effCanDo, 0, 0, q1, 0.0f) == 1;
            const bool takes = e->dispatcher(e, effCanDo, 0, 0, q2, 0.0f) == 1;
            const bool outCh = e->dispatcher(e, effGetNumMidiOutputChannels, 0, 0, nullptr, 0.0f) > 0;
            const bool inCh = e->dispatcher(e, effGetNumMidiInputChannels, 0, 0, nullptr, 0.0f) > 0;
            const bool want = OLD_HABITS_HOST_MIDI != 0;
            if (sends != want || takes != want || outCh != want || inCh != want)
            {
                std::printf("FAIL  MIDI claims: sends %d takes %d out channels %d in channels %d, expected %d\n",
                            sends, takes, outCh, inCh, want);
                return 4;
            }
        }
        e->dispatcher(e, effSetBlockSize, 0, 512, nullptr, 0.0f);
        std::atomic<bool> run{true};
        std::atomic<long> blocks{0};
        std::thread audio([&] {
            gAudioTid = std::this_thread::get_id();
            std::vector<float> l(512), rr(512);
            uint32_t s = 777;
            const int sizes[6] = { 32, 64, 128, 256, 512, 100 };
            long b = 0;
            while (run.load())
            {
                const int n = sizes[b % 6];
                for (int i = 0; i < n; ++i) { s = s * 1664525u + 1013904223u; l[i] = rr[i] = ((int)(s >> 16) - 32768) / 65536.0f; }
                float* in[2] = { l.data(), rr.data() };
                float* out[2] = { l.data(), rr.data() };   // in place, like the MPC
                e->processReplacing(e, in, out, n);
                for (int i = 0; i < n; ++i) if (!(l[i] == l[i]) || !(rr[i] == rr[i])) { std::printf("NaN out\n"); std::abort(); }
                ++b; blocks = b;
                if ((b & 15) == 0) std::this_thread::sleep_for(std::chrono::microseconds(300));
            }
        });
        const auto start = std::chrono::steady_clock::now();
        const auto end = start + std::chrono::seconds(seconds);
        long ui = 0;
        std::vector<char> chunkCopy;
        while (std::chrono::steady_clock::now() < end)
        {
            const uint32_t k = rnd() % 100;
            if (k < 3)
            {   // prepare, as the MPC does it: rate, block size, resume, then the parameter-0 nudge
                e->dispatcher(e, effSetSampleRate, 0, 0, nullptr, (rnd() & 1) ? 48000.0f : 44100.0f);
                e->dispatcher(e, effSetBlockSize, 0, (rnd() & 1) ? 128 : 512, nullptr, 0.0f);
                e->dispatcher(e, effMainsChanged, 0, 1, nullptr, 0.0f);
                const float p0 = e->getParameter(e, 0);
                e->setParameter(e, 0, p0 > 0.5f ? 0.0f : 1.0f);
                e->setParameter(e, 0, p0);
            }
            else if (k < 70)
            {   // knobs, switches, buttons (tap, clear, save, preset toggle, bends ...)
                const int p = (int)(rnd() % (uint32_t)np);
                e->setParameter(e, p, (float)(rnd() % 1001) / 1000.0f);
                (void)e->getParameter(e, p);
            }
            else if (k < 85)
            {
                char buf[256] = {};
                const int p = (int)(rnd() % (uint32_t)np);
                e->dispatcher(e, effGetParamDisplay, p, 0, buf, 0.0f);
                e->dispatcher(e, effGetParamName, p, 0, buf, 0.0f);
            }
            else if (k < 90)
                e->dispatcher(e, effSetProgram, 0, (VstIntPtr)(rnd() % (uint32_t)(e->numPrograms > 0 ? e->numPrograms : 1)), nullptr, 0.0f);
            else if (k < 96)
            {
                void* data = nullptr;
                const VstIntPtr n = e->dispatcher(e, effGetChunk, 0, 0, &data, 0.0f);
                if (n > 0 && data) chunkCopy.assign((char*)data, (char*)data + n);
            }
            else if (!chunkCopy.empty() && std::chrono::steady_clock::now() - start < std::chrono::milliseconds(400))
                // state loads only early on: each one starts the plugin's 2 s without host reports again
                e->dispatcher(e, effSetChunk, 0, (VstIntPtr)chunkCopy.size(), chunkCopy.data(), 0.0f);
            ++ui;
            if ((ui & 7) == 0) std::this_thread::sleep_for(std::chrono::microseconds(500));
        }
        run = false; audio.join();
        e->dispatcher(e, effMainsChanged, 0, 0, nullptr, 0.0f);
        e->dispatcher(e, effClose, 0, 0, nullptr, 0.0f);
        std::printf("round %d: %ld blocks, %ld UI calls\n", r + 1, blocks.load(), ui);
        std::fflush(stdout);
    }
    std::printf("host calls: automate %d, MIDI out %d (%d events, %d malformed), from a thread of the plugin's own %d\n",
                gAutomate.load(), gMidiCalls.load(), gMidiEvents.load(), gBadMidi.load(), gForeign.load());
    int fail = 0;
    if (gBadMidi.load() != 0) { std::printf("FAIL  malformed MIDI events\n"); ++fail; }
    if (gForeign.load() != 0) { std::printf("FAIL  host calls from a thread of the plugin's own\n"); ++fail; }
    if (OLD_HABITS_HOST_MIDI == 0 && gMidiCalls.load() != 0) { std::printf("FAIL  MIDI out with MIDI switched off\n"); ++fail; }
    if (OLD_HABITS_HOST_MIDI != 0 && gMidiCalls.load() == 0) { std::printf("FAIL  no MIDI out with MIDI switched on\n"); ++fail; }
    std::printf(fail ? "host_stress: FAILED\n" : "host_stress: PASS (MIDI %s)\n", OLD_HABITS_HOST_MIDI ? "on" : "off");
    return fail ? 3 : 0;
}
