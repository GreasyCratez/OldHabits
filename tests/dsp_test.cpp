// dsp_test.cpp - offline checks of habit_engine.h (no plugin framework).
//
// SPDX-License-Identifier: MIT
//
// Build and run (from the project folder):  python tools/run_tests.py

#include "../src/habit_engine.h"

#include <chrono>
#include <cmath>
#include <cstdio>
#include <vector>

using namespace habit;

static int g_fail = 0;
#define CHECK(cond, ...) do { if (!(cond)) { std::printf("FAIL  " __VA_ARGS__); std::printf("\n"); ++g_fail; } else { std::printf("ok    " __VA_ARGS__); std::printf("\n"); } } while (0)

constexpr float FS = 48000.0f;
constexpr int BLK = 128;

struct Rig
{
    Engine e;
    Settings s;
    std::vector<float> outL, outR;
    Rig() { s.memDry = 0; e.prepare(FS); e.set(s); }
    // runs n frames of input from gen(t) (t in frames since the start of this call), records the output
    template <class G> void run(int n, G gen)
    {
        std::vector<float> iL(BLK), iR(BLK), oL(BLK), oR(BLK);
        for (int pos = 0; pos < n; pos += BLK)
        {
            const int k = std::min(BLK, n - pos);
            for (int i = 0; i < k; ++i) { iL[i] = gen(pos + i); iR[i] = iL[i]; }
            e.set(s);
            e.process(iL.data(), iR.data(), oL.data(), oR.data(), k);
            outL.insert(outL.end(), oL.begin(), oL.begin() + k);
            outR.insert(outR.end(), oR.begin(), oR.begin() + k);
        }
    }
    void silence(int n) { run(n, [](int) { return 0.0f; }); }
    float rms(int from, int to) const
    {
        double a = 0; to = std::min<int>(to, (int)outL.size());
        for (int i = from; i < to; ++i) a += outL[i] * outL[i];
        return to > from ? (float)std::sqrt(a / (to - from)) : 0.0f;
    }
    float peak(int from, int to) const
    {
        float p = 0; to = std::min<int>(to, (int)outL.size());
        for (int i = from; i < to; ++i) p = std::max(p, std::fabs(outL[i]));
        return p;
    }
    bool finite() const
    {
        for (size_t i = 0; i < outL.size(); ++i) if (!std::isfinite(outL[i]) || !std::isfinite(outR[i])) return false;
        return true;
    }
};

static float tone(int t, float hz = 440.0f, float a = 0.5f) { return a * std::sin(2.0f * kPi * hz * (float)t / FS); }

int main()
{
    // 1. echo time: impulse, repeats 0, dry killed -> one echo at SIZE
    {
        Rig r; r.s.dryKill = true; r.s.repeats = 0; r.s.level = 100; r.s.sizeSec = 0.25;
        r.e.set(r.s); r.e.reset();
        r.run(48000, [](int t) { return t == 1000 ? 1.0f : 0.0f; });
        int at = 0; float pk = 0;
        for (int i = 0; i < (int)r.outL.size(); ++i) if (std::fabs(r.outL[i]) > pk) { pk = std::fabs(r.outL[i]); at = i; }
        CHECK(std::abs(at - (1000 + 12000)) <= 1, "echo arrives after SIZE (at %d, want %d)", at, 13000);
        CHECK(pk > 0.7f, "single echo near unity at LEVEL 100 (%.3f)", pk);
        CHECK(r.peak(14000, 48000) < 1e-3f, "REPEATS 0 gives a single echo (%.5f after)", r.peak(14000, 48000));
    }
    // 2. infinite repeats: a burst keeps repeating without growing or dying
    {
        Rig r; r.s.dryKill = true; r.s.repeats = 127; r.s.level = 100; r.s.sizeSec = 0.5;
        r.e.set(r.s); r.e.reset();
        r.run(24000, [](int t) { return tone(t, 330.0f, 0.3f); });
        r.silence(48000 * 10);
        const float a = r.rms(48000 * 2, 48000 * 3), b = r.rms(48000 * 9, 48000 * 10);
        CHECK(a > 0.1f && b > 0.1f && std::fabs(20 * std::log10(b / a)) < 1.0f, "REPEATS max is stable (%.3f -> %.3f rms)", a, b);
        CHECK(r.peak(0, 48000 * 11) <= 1.01f, "infinite repeats stay below full scale (%.3f)", r.peak(0, 48000 * 11));
    }
    // 3. memory + MANUAL scan: a tone played 0..1 s comes back as a pre-delayed echo
    {
        Rig r; r.s.dryKill = true; r.s.manual = true; r.s.repeats = 0; r.s.level = 100; r.s.sizeSec = 0.1; r.s.scan = 0;
        r.s.glide = 0;
        r.e.set(r.s); r.e.reset();
        r.run(48000, [](int t) { return tone(t); });
        r.silence(48000 * 2);                 // t = 3 s; the tone sits 2..3 s back in memory
        const double want = 2.5;              // scan back 2.5 s
        r.s.scan = 127.0f * (float)std::pow(want / kMemSec, 1.0 / 2.2);
        r.silence(48000);
        const float lvl = r.rms(48000 * 3 + 9600, 48000 * 4);
        CHECK(lvl > 0.1f, "MANUAL scan plays the memory (%.3f rms)", lvl);
        r.e.clearMemory();
        r.silence(48000);
        CHECK(r.rms(48000 * 4 + 12000, 48000 * 5) < 1e-3f, "clear empties the memory");
    }
    // 4. bypass dumps the memory, COLLECT keeps it
    for (int collect = 0; collect < 2; ++collect)
    {
        Rig r; r.s.dryKill = true; r.s.manual = true; r.s.repeats = 0; r.s.level = 100; r.s.sizeSec = 0.1; r.s.glide = 0;
        r.s.collect = collect != 0;
        r.e.set(r.s); r.e.reset();
        r.run(48000, [](int t) { return tone(t); });
        r.s.engaged = false; r.silence(4800);
        r.s.engaged = true;
        r.s.scan = 127.0f * (float)std::pow(0.6 / kMemSec, 1.0 / 2.2);   // ~0.6 s back: the tone (memory paused)
        r.silence(48000);
        const float lvl = r.rms(48000 + 4800 + 24000, 48000 + 4800 + 48000);
        if (collect) CHECK(lvl > 0.05f, "COLLECT keeps the memory through bypass (%.3f)", lvl);
        else CHECK(lvl < 1e-3f, "bypass dumps the memory (%.5f)", lvl);
    }
    // 5. loop: frozen, new input does not enter it
    {
        Rig r; r.s.dryKill = true; r.s.repeats = 0; r.s.level = 100; r.s.sizeSec = 0.5;
        r.e.set(r.s); r.e.reset();
        r.run(24000, [](int t) { return tone(t, 220.0f, 0.3f); });
        r.s.loop = true;
        r.silence(48000 * 3);
        const float a = r.rms(48000, 48000 * 2);
        r.run(48000 * 2, [](int t) { return tone(t, 1000.0f, 0.5f); });
        const float b = r.rms(48000 * 4, 48000 * 5);
        CHECK(a > 0.05f && std::fabs(20 * std::log10(b / a)) < 1.5f, "loop holds (%.3f) and ignores new input (%.3f)", a, b);
    }
    // 6. auto scan wanders when there is memory, and stays home at 0
    {
        Rig r; r.s.scan = 127; r.s.sizeSec = 0.2; r.s.glide = 20;
        r.e.set(r.s); r.e.reset();
        r.run(48000 * 4, [](int t) { return tone(t, 300.0f, 0.2f); });
        bool away = false;
        for (int k = 0; k < 40 && !away; ++k) { r.silence(4800); away = r.e.scanning(); }
        CHECK(away, "auto scan at max wanders into the memory");
    }
    // 7. every modifier x routing x extreme knobs: finite and bounded
    {
        bool ok = true; float worst = 0;
        for (int mod = 0; mod <= kDropper; ++mod)
            for (int mode = 0; mode < 3; ++mode)
                for (float modify : { 0.0f, 20.0f, 64.0f, 100.0f, 127.0f })
                    for (float rep : { 60.0f, 127.0f })
                    {
                        Rig r; r.s.mod = mod; r.s.mode = mode; r.s.modify = modify; r.s.repeats = rep; r.s.sizeSec = 0.13;
                        r.s.spread = 40; r.s.scan = 50; r.s.memDry = 1;
                        r.e.set(r.s); r.e.reset();
                        uint32_t seed = 1;
                        r.run(48000 * 3, [&](int t) { seed = seed * 1664525u + 1013904223u; return t < 48000 ? 0.4f * ((float)(seed >> 8) / 8388608.0f - 1.0f) : 0.0f; });
                        r.s.sizeSec = 1.7; r.silence(48000 * 2);
                        ok = ok && r.finite();
                        worst = std::max(worst, r.peak(0, (int)r.outL.size()));
                    }
        CHECK(ok, "all modifiers / routings stay finite");
        CHECK(worst < 4.0f, "all modifiers / routings stay bounded (peak %.2f)", worst);
    }
    // 8. reverse (A1 at -1x): reversed grains carry the signal
    {
        Rig r; r.s.dryKill = true; r.s.mod = kStepSpeed; r.s.modify = 63.5f - 0.4f * 63.5f; r.s.mode = kOut; r.s.repeats = 0;
        r.s.level = 100; r.s.sizeSec = 0.5;
        CHECK(stepSpeed(bipolar(r.s.modify)) == -1.0f, "A1 position %.0f is reverse 1x", r.s.modify);
        r.e.set(r.s); r.e.reset();
        r.run(48000 * 2, [](int t) { return tone(t, 440.0f, 0.4f); });
        CHECK(r.rms(48000, 96000) > 0.1f, "reverse echoes are audible (%.3f)", r.rms(48000, 96000));
    }
    // 10. BENT page: Bend down = bit-identical to stock; everything up = finite and bounded; each bend audible
    {
        auto setup = [](Settings& st) {
            st.scan = 60; st.spread = 40; st.sizeSec = 0.2; st.repeats = 80; st.memDry = 1; st.mod = kStability; st.modify = 90;
        };
        auto src = [](uint32_t& seed) {
            return [&seed](int t) {
                seed = seed * 1664525u + 1013904223u;
                return 0.3f * std::sin(2.0f * kPi * 220.0f * (float)t / FS) + 0.1f * ((float)(seed >> 8) / 8388608.0f - 1.0f);
            };
        };
        auto bentAll = [](Settings& st) {
            st.bRot = 127; st.bStick = 127; st.bXor = 127; st.bGhost = 127; st.bSplice = 127; st.bLeak = 127; st.bRam = 2;
        };
        // a) knobs at max but Bend down: the stock engine, sample for sample
        Rig a, b;
        setup(a.s); setup(b.s); bentAll(b.s); b.s.bend = false;
        a.e.set(a.s); a.e.reset(); b.e.set(b.s); b.e.reset();
        uint32_t sa = 7, sb = 7;
        a.run(48000 * 4, src(sa)); b.run(48000 * 4, src(sb));
        bool same = a.outL.size() == b.outL.size();
        for (size_t i = 0; same && i < a.outL.size(); ++i) same = a.outL[i] == b.outL[i] && a.outR[i] == b.outR[i];
        CHECK(same, "Bend down: output bit-identical to the stock engine with every bend knob at max");
        // b) everything bent, every routing / modifier / RAM size, loop and FEED: finite and bounded
        bool ok = true; float worst = 0;
        for (int mode = 0; mode < 3; ++mode)
            for (int mod = 0; mod <= kDropper; mod += 2)
                for (int ram = 0; ram < 3; ++ram)
                {
                    Rig r; setup(r.s); bentAll(r.s); r.s.bend = true; r.s.mode = mode; r.s.mod = mod; r.s.bRam = ram;
                    r.s.repeats = 127; r.s.collect = ram == 1;
                    r.e.set(r.s); r.e.reset();
                    uint32_t sd = 11 + ram;
                    r.run(48000 * 3, src(sd));
                    r.s.loop = true; r.silence(48000);
                    r.s.loop = false; r.s.sizeSec = 3.0; r.silence(48000);
                    ok = ok && r.finite();
                    worst = std::max(worst, r.peak(0, (int)r.outL.size()));
                }
        CHECK(ok, "all bends at max stay finite in every routing / modifier / RAM size");
        CHECK(worst < 4.0f, "all bends at max stay bounded (peak %.2f)", worst);
        // c) each bend alone changes the sound (Bend up, the rest at 0; the memory fills for a few seconds first)
        Rig ref; setup(ref.s); ref.s.bend = true;
        ref.e.set(ref.s); ref.e.reset();
        uint32_t sr = 3;
        ref.run(48000 * 6, src(sr));
        const char* names[7] = { "rot", "bit stick", "addr xor", "ghost", "splice", "leak", "ram 8" };
        for (int k = 0; k < 7; ++k)
        {
            Rig r; setup(r.s); r.s.bend = true;
            switch (k)
            {
                case 0: r.s.bRot = 127; break;
                case 1: r.s.bStick = 127; break;
                case 2: r.s.bXor = 127; break;
                case 3: r.s.bGhost = 127; break;
                case 4: r.s.bSplice = 127; break;
                case 5: r.s.bLeak = 127; break;
                default: r.s.bRam = 2; break;
            }
            r.e.set(r.s); r.e.reset();
            uint32_t sd = 3;
            r.run(48000 * 6, src(sd));
            double d = 0;
            for (size_t i = 0; i < r.outL.size(); ++i) d += std::fabs(r.outL[i] - ref.outL[i]);
            d /= (double)r.outL.size();
            CHECK(d > 1e-3 && r.finite(), "%s changes the sound (mean diff %.5f)", names[k], d);
        }
    }
    // 9. CPU: worst case (spread + auto scan + OUT + stability), 48 kHz, 128-frame blocks
    {
        Rig r; r.s.mod = kStability; r.s.modify = 127; r.s.mode = kOut; r.s.spread = 60; r.s.scan = 100; r.s.sizeSec = 0.4;
        r.s.repeats = 90; r.s.memDry = 2;
        r.e.set(r.s); r.e.reset();
        r.run(48000 * 4, [](int t) { return tone(t, 200.0f, 0.3f); });
        const int N = 48000 * 20;
        std::vector<float> iL(BLK, 0.1f), iR(BLK, 0.1f), oL(BLK), oR(BLK);
        const auto t0 = std::chrono::steady_clock::now();
        for (int pos = 0; pos < N; pos += BLK) r.e.process(iL.data(), iR.data(), oL.data(), oR.data(), BLK);
        const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        std::printf("info  CPU worst case: %.2f %% of one core (this computer)\n", 100.0 * sec / 20.0);
    }
    // 11. CPU with every bend up (same worst case)
    {
        Rig r; r.s.mod = kStability; r.s.modify = 127; r.s.mode = kOut; r.s.spread = 60; r.s.scan = 100; r.s.sizeSec = 0.4;
        r.s.repeats = 90; r.s.memDry = 2;
        r.s.bend = true; r.s.bRot = 127; r.s.bStick = 127; r.s.bXor = 127; r.s.bGhost = 127; r.s.bSplice = 127; r.s.bLeak = 127; r.s.bRam = 1;
        r.e.set(r.s); r.e.reset();
        r.run(48000 * 4, [](int t) { return tone(t, 200.0f, 0.3f); });
        const int N = 48000 * 20;
        std::vector<float> iL(BLK, 0.1f), iR(BLK, 0.1f), oL(BLK), oR(BLK);
        const auto t0 = std::chrono::steady_clock::now();
        for (int pos = 0; pos < N; pos += BLK) r.e.process(iL.data(), iR.data(), oL.data(), oR.data(), BLK);
        const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        std::printf("info  CPU worst case, all bends up: %.2f %% of one core (this computer)\n", 100.0 * sec / 20.0);
    }
    std::printf(g_fail ? "\n%d FAILED\n" : "\nall DSP tests passed\n", g_fail);
    return g_fail ? 1 : 0;
}
