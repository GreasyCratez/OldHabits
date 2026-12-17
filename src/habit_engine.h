// habit_engine.h - Old Habits DSP: a 3 minute memory that is always recording, two play heads that scan it, and an
// echo with six modifiers, in the style of the HABIT echo pedal. No framework dependency, so the
// DSP tests build it on their own.
//
// SPDX-License-Identifier: MIT
//
// Signal flow (the pedal manual's p.50 diagram):
//
//   input ─┬───────────────────────────────────────────────────────────────── dry (DRY KILL) ──┐
//          └─► MEMORY (3 min, stereo int16; COLLECT = overdub) ◄── FEED (output fed back) ◄───┤
//                 │ primary play head   (offset = SCAN: manual position or auto-scan)         │
//                 │ secondary play head (offset = SCAN + SPREAD, rhythmically locked to SIZE) │
//                 ├──────────────────────────────── MEMORY DRY (heard directly) ─────────────┤
//                 ▼                                                                           │
//               ECHO  (delay line SIZE 50 ms..60 s, REPEATS feedback; MODIFIER inside the     │
//                      loop = IN, after it = OUT; FEED: no echo feedback, the whole system    │
//                      recirculates through the memory instead)                               │
//                 └───────────────────────────── LEVEL ───────────────────────────────────► output
//
// Every modifier works on where the echo is read from (speed, trimmer, stability wow) or on the read signal
// (filter, dropper, stability tone/noise). Reads go through a two-voice crossfading reader, so SIZE changes,
// speed grains and trimmer slices never click. All buffers are allocated in prepare(); process() never allocates.

#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace habit {

constexpr float kPi = 3.14159265358979f;
constexpr double kMemSec = 180.0;        // the memory: "always 3 minutes long"
constexpr double kSizeMinSec = 0.05;     // SIZE: 50 ms ..
constexpr double kSizeMaxSec = 60.0;     //        .. 60 s (manual p.7)
constexpr double kGrainMaxSec = 1.5;     // longest speed-modifier grain
constexpr double kSliceMaxSec = 2.0;     // longest trimmer / dropper window
constexpr double kEchoSec = kSizeMaxSec + 5.0 * kGrainMaxSec + 1.0;   // SIZE + the -4x reverse reach + margin

// ------------------------------------------------------------------------------------------------------------------
// Small helpers
// ------------------------------------------------------------------------------------------------------------------
struct Rng
{
    uint32_t s = 0x2545F491u;
    uint32_t next() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s; }
    float uni() { return (float)(next() >> 8) * (1.0f / 16777216.0f); }   // 0..1
    float bi() { return uni() * 2.0f - 1.0f; }                             // -1..1
};

inline uint32_t hash32(uint32_t x)
{
    x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; x ^= x >> 16;
    return x;
}

// Soft limiter: transparent below 0.85, approaches +-1. Keeps infinite repeats and overdubs from exploding.
inline float sat(float x)
{
    const float a = std::fabs(x);
    if (a <= 0.85f) return x;
    const float t = (a - 0.85f) * (1.0f / 0.15f);
    const float y = 0.85f + 0.15f * t / (1.0f + t);
    return x < 0.0f ? -y : y;
}

// Equal-power crossfade table: fadeTab()[i] = sin(pi/2 * i/256)
inline const float* fadeTab()
{
    static float t[257];
    static bool init = false;
    if (!init)
    {
        for (int i = 0; i <= 256; ++i) t[i] = std::sin(0.5f * kPi * (float)i / 256.0f);
        init = true;
    }
    return t;
}

// ------------------------------------------------------------------------------------------------------------------
// Stereo 16-bit ring buffer ("digital tape"). valid() counts frames written since the last clear; reads further back
// than that return silence, so clearing is O(1) (no memset on the audio thread).
// ------------------------------------------------------------------------------------------------------------------
class Ring
{
public:
    void allocate(int frames)
    {
        len_ = std::max(frames, 16);
        d_.assign((size_t)len_ * 2, 0);
        w_ = 0; valid_ = 0;
    }
    // Use `frames` of the storage, reallocating only if it is too small (0.2.3: so a new sample rate never
    // reallocates on the MPC, where the constructor already allocated for 48 kHz). Stale samples past the write
    // point read as silence (valid_ = 0), so no memset is needed.
    void fit(int frames)
    {
        frames = std::max(frames, 16);
        if ((size_t)frames * 2 > d_.size()) { allocate(frames); return; }
        len_ = frames; w_ = 0; valid_ = 0;
    }
    int len() const { return len_; }
    int valid() const { return valid_; }
    void clear() { valid_ = 0; }

    void write(float l, float r) { put(w_, l, r); advance(); }

    // COLLECT: add to what is there (only where the tape already holds audio from this take)
    void overdub(float l, float r)
    {
        if (valid_ < len_) { write(l, r); return; }
        const size_t i = (size_t)w_ * 2;
        put(w_, sat(l + (float)d_[i] * kInv), sat(r + (float)d_[i + 1] * kInv));
        advance();
    }

    // Move forward keeping the audio (COLLECT + TRAILS while bypassed); stale tape counts as silence.
    void skip()
    {
        if (valid_ < len_) write(0.0f, 0.0f);
        else advance();
    }

    // delay in frames back from the newest frame (0 = the frame just written), linear interpolation
    void read(double delay, float& l, float& r) const
    {
        if (delay < 0.0) delay = 0.0;
        if (delay > (double)(valid_ - 2)) { l = r = 0.0f; return; }
        const double pos = (double)w_ - 1.0 - delay;
        const double fl = std::floor(pos);
        const float f = (float)(pos - fl);
        int i0 = (int)fl;
        if (i0 < 0) i0 += len_;
        int i1 = i0 + 1;
        if (i1 >= len_) i1 -= len_;
        const int16_t* a = &d_[(size_t)i0 * 2];
        const int16_t* b = &d_[(size_t)i1 * 2];
        l = ((float)a[0] + ((float)b[0] - (float)a[0]) * f) * kInv;
        r = ((float)a[1] + ((float)b[1] - (float)a[1]) * f) * kInv;
    }

    // ---- BENT page (0.2.0): what a bender does to the RAM. None of these is called while BEND is down. ----
    // The frame just written, as the RAM chips hold it: the word cut to `bits` (16 / 12 / 8, rounded), then the
    // stuck data lines (orM forced high, andM forced low) and single flipped bits (xorL / xorR).
    void bendLast(int bits, uint16_t orM, uint16_t andM, uint16_t xorL, uint16_t xorR)
    {
        int i = w_ - 1;
        if (i < 0) i += len_;
        for (int c = 0; c < 2; ++c)
        {
            int v = d_[(size_t)i * 2 + c];
            if (bits < 16)
            {
                const int step = 1 << (16 - bits);
                v = std::min((v + step / 2) & ~(step - 1), 32767 & ~(step - 1));
            }
            uint16_t u = (uint16_t)(int16_t)v;
            u = (uint16_t)((u | orM) & andM);
            u ^= c == 0 ? xorL : xorR;
            d_[(size_t)i * 2 + c] = (int16_t)u;
        }
    }
    // One whole frame `back` frames before the newest (0 = the frame just written), no interpolation.
    void peekAt(int back, float& l, float& r) const
    {
        if (back < 0 || back > valid_ - 2) { l = r = 0.0f; return; }
        int i = w_ - 1 - back;
        if (i < 0) i += len_;
        l = (float)d_[(size_t)i * 2] * kInv;
        r = (float)d_[(size_t)i * 2 + 1] * kInv;
    }
    // A stray write: blend (l, r) into the frame `back` frames before the newest (g = 0 keeps it, 1 overwrites).
    void blendAt(int back, float l, float r, float g)
    {
        if (back < 0 || back > valid_ - 2) return;
        int i = w_ - 1 - back;
        if (i < 0) i += len_;
        const size_t k = (size_t)i * 2;
        put(i, (float)d_[k] * kInv * (1.0f - g) + l * g, (float)d_[k + 1] * kInv * (1.0f - g) + r * g);
    }

private:
    static constexpr float kInv = 1.0f / 32767.0f;
    static int16_t q(float x)
    {
        x = std::clamp(x, -1.0f, 1.0f) * 32767.0f;
        return (int16_t)(x >= 0.0f ? (int)(x + 0.5f) : (int)(x - 0.5f));
    }
    void put(int i, float l, float r) { d_[(size_t)i * 2] = q(l); d_[(size_t)i * 2 + 1] = q(r); }
    void advance()
    {
        if (++w_ >= len_) w_ = 0;
        if (valid_ < len_) ++valid_;
    }

    std::vector<int16_t> d_;
    int len_ = 16, w_ = 0, valid_ = 0;
};

// ------------------------------------------------------------------------------------------------------------------
// Two-voice read head: jump() moves the head and crossfades from where it was (equal power).
// rate = how much the delay grows per sample (0 = normal playback, 2 = reverse at 1x, -1 = double speed).
// ------------------------------------------------------------------------------------------------------------------
class Reader
{
public:
    double d = 0.0, rate = 0.0;
    void reset(double nd) { d = nd; rate = 0.0; xf_ = 0; }
    bool fading() const { return xf_ > 0; }
    void jump(double nd, double nrate, int len)
    {
        bd_ = d; brate_ = rate;
        d = nd; rate = nrate;
        xfLen_ = xf_ = std::max(1, len);
    }
    void read(const Ring& rb, double extra, float& l, float& r)
    {
        rb.read(d + extra, l, r);
        if (xf_ > 0)
        {
            float bl, br;
            rb.read(bd_ + extra, bl, br);
            const int idx = (int)((int64_t)xf_ * 256 / xfLen_);
            const float* t = fadeTab();
            const float gb = t[idx], ga = t[256 - idx];
            l = l * ga + bl * gb;
            r = r * ga + br * gb;
            bd_ += brate_;
            if (bd_ < 0.0) bd_ = 0.0;
            --xf_;
        }
        d += rate;
        if (d < 0.0) d = 0.0;
    }

private:
    double bd_ = 0.0, brate_ = 0.0;
    int xf_ = 0, xfLen_ = 1;
};

// ------------------------------------------------------------------------------------------------------------------
// Knob laws (shared with the plugin's value display)
// ------------------------------------------------------------------------------------------------------------------
inline double sizeSecFromKnob(float k)   // 50 ms .. 60 s, exponential, no pitch bending (clean adjustment)
{
    return kSizeMinSec * std::pow(kSizeMaxSec / kSizeMinSec, (double)std::clamp(k, 0.0f, 127.0f) / 127.0);
}
inline float repeatsGain(float k)       // number of echoes; max = stable infinite build-up
{
    if (k >= 126.5f) return 1.0f;
    return 0.97f * std::pow(std::clamp(k, 0.0f, 127.0f) / 127.0f, 0.8f);
}
inline float levelGain(float k) { return std::pow(std::clamp(k, 0.0f, 127.0f) / 100.0f, 1.6f); }   // 100 = unity
inline float bipolar(float k)           // MODIFY: -1 (full CCW) .. 0 (noon, neutral) .. 1 (full CW)
{
    return std::clamp((k - 63.5f) / 63.5f, -1.0f, 1.0f);
}
inline double manualScanSec(float k)    // MANUAL scan position: now .. 3 minutes ago
{
    return kMemSec * std::pow(std::clamp(k, 0.0f, 127.0f) / 127.0, 2.2);
}
inline double spreadSec(float k)        // 0 = off; then 30 ms .. 178 s behind the primary echo
{
    if (k < 3.0f) return 0.0;
    const double u = (std::clamp(k, 3.0f, 127.0f) - 3.0) / 124.0;
    return 0.03 * std::pow(178.0 / 0.03, u);
}
// SPREAD and SCAN are linked to SIZE: below one SIZE the spread snaps to musical fractions, above it to whole SIZEs.
inline double lockToSize(double sec, double size, bool fractions)
{
    if (sec <= 0.0) return 0.0;
    if (fractions && sec < size)
    {
        static const double fr[] = { 1.0 / 8, 1.0 / 6, 1.0 / 4, 1.0 / 3, 3.0 / 8, 1.0 / 2, 2.0 / 3, 3.0 / 4, 1.0 };
        double best = fr[0];
        for (double f : fr) if (std::fabs(f * size - sec) < std::fabs(best * size - sec)) best = f;
        return best * size;
    }
    return std::max(fractions ? 1.0 : 0.0, std::round(sec / size)) * size;
}

enum Mod { kModNone = 0, kStepSpeed, kStability, kTrimmer, kSmoothSpeed, kFilter, kDropper };
enum Mode { kIn = 0, kOut = 1, kFeed = 2 };

// A1 stepped speed: octaves and fifths, forward clockwise, reverse counter-clockwise (manual p.16)
constexpr float kStepFwd[4] = { 1.5f, 2.0f, 3.0f, 4.0f };
constexpr float kStepRev[7] = { 0.5f, -0.5f, -1.0f, -1.5f, -2.0f, -3.0f, -4.0f };
// A3 trimmer: the fraction of each slice that is kept and repeated
constexpr float kTrim[7] = { 1.0f, 0.75f, 0.5f, 0.375f, 0.25f, 0.125f, 0.0625f };

inline int stepIndex(float m, int n, float dead = 0.06f)   // 0 = neutral, 1..n away from noon
{
    const float a = std::fabs(m);
    if (a < dead) return 0;
    return std::clamp((int)std::ceil((a - dead) / (1.0f - dead) * (float)n), 1, n);
}
inline float stepSpeed(float m)
{
    const int i = stepIndex(m, m > 0 ? 4 : 7);
    if (i == 0) return 1.0f;
    return m > 0 ? kStepFwd[i - 1] : kStepRev[i - 1];
}
inline float smoothSpeed(float m)
{
    const float dead = 0.03f;
    const float a = std::fabs(m);
    if (a < dead) return 1.0f;
    const float u = (a - dead) / (1.0f - dead);
    return m > 0 ? std::pow(2.0f, u) : 1.0f - 3.0f * u;   // 1x .. 2x forward | 1x .. stopped .. 2x reverse
}
inline float trimFraction(float m) { return kTrim[stepIndex(m, 6)]; }

// ------------------------------------------------------------------------------------------------------------------
// Engine
// ------------------------------------------------------------------------------------------------------------------
struct Settings
{
    float level = 80.0f, repeats = 50.0f, modify = 63.5f, spread = 0.0f, scan = 0.0f, glide = 64.0f;
    double sizeSec = 0.6;
    int mod = kModNone;
    int mode = kIn;
    bool engaged = true, loop = false, scanHold = false;
    bool manual = false, collect = false, dryKill = false, always = false, wipe = false, trails = false;
    int dryKillType = 0;    // 0 True (always dry-less), 1 Series (dry only while bypassed)
    int memDry = 1;         // 0 Off, 1 Scanning, 2 On
    // BENT page (0.2.0): circuit bends. All of them do nothing while bend is false (the stock pedal).
    bool bend = false;
    float bRot = 0, bStick = 0, bXor = 0, bGhost = 0, bSplice = 0, bLeak = 0;   // 0..127
    int bRam = 0;           // memory word size: 0 = 16 bit, 1 = 12 bit, 2 = 8 bit
};

constexpr int kRamBits[3] = { 16, 12, 8 };

class Engine
{
public:
    static int memFramesAt(float fs) { return (int)std::ceil(fs * (kMemSec + 1.0)) + 16; }
    static int echoFramesAt(float fs) { return (int)std::ceil(fs * kEchoSec) + 16; }
    static int apFramesAt(float fs) { return (int)(fs * 0.012f) + 4; }

    // Allocate every buffer for rates up to maxFs (about 46 MB at 48 kHz). Call from the plugin's constructor, so
    // prepare() at that rate or below allocates nothing (0.2.3 crash fix, see the plugin's docs/KNOWN-ISSUES.md).
    void reserve(float maxFs)
    {
        mem_.allocate(memFramesAt(maxFs));
        echo_.allocate(echoFramesAt(maxFs));
        for (auto& ap : ap_) ap.reserve((size_t)apFramesAt(maxFs) * 2);
    }

    void prepare(float fs)
    {
        fs_ = fs;
        mem_.fit(memFramesAt(fs));
        echo_.fit(echoFramesAt(fs));
        for (auto& ap : ap_) ap.assign((size_t)apFramesAt(fs) * 2, 0.0f);   // within the reserved capacity: no alloc
        fadeTab();
        flCw_ = std::cos(2.0f * kPi * 6.5f / fs_);
        flSw_ = std::sin(2.0f * kPi * 6.5f / fs_);
        spSm_ = 1.0f - std::exp(-1.0f / (0.002f * fs_));
        xorFadeLen_ = std::max(1, (int)(0.005f * fs_));
        leakGlide_ = 1.0 / (0.4 * fs_);
        reset();
    }

    void reset()
    {
        mem_.clear(); echo_.clear();
        const double D = s_.sizeSec * fs_ - 1.0;
        modR_.reset(D); cleanR_.reset(D);
        off1_ = off2_ = tgt1_ = tgt2_ = 0.0;
        away_ = false; autoTimer_ = 0.0; spreadG_ = 0.0f; memGate_ = 0.0f;
        grainLeft_ = 0; trimPos_ = 0; dropPos_ = 0; windowCount_ = 0; phase_ = 0;
        gate_ = 1.0f; gateT_ = 1.0f; gateC_ = 0.01f;
        wowV_ = wowT_ = 0.0f; wowTimer_ = 0; flC_ = 1.0f; flS_ = 0.0f;
        for (float& z : lp_) z = 0.0f;
        for (float& z : z_) z = 0.0f;
        f1L_ = f1R_ = f2L_ = f2R_ = 0.0f;
        for (int k = 0; k < 2; ++k) { apPos_[k] = 0; std::fill(ap_[k].begin(), ap_[k].end(), 0.0f); }
        wetG_ = s_.engaged ? 1.0f : 0.0f;
        dryG_ = dryTarget();
        prevEngaged_ = s_.engaged;
        bendIdle();
        for (float& z : rotLp_) z = 0.0f;
        spLp_[0] = spLp_[1] = 0.0f;
    }

    void set(const Settings& s)
    {
        s_ = s;
        if (!s_.bend) bendIdle();
    }
    void clearMemory() { clearReq_ = true; }

    // LED / screen info
    float periodPhase() const { return (float)phase_ / (float)std::max<int64_t>(1, (int64_t)(s_.sizeSec * fs_)); }
    bool scanning() const { return s_.scanHold || away_; }
    bool memoryHasAudio() const { return mem_.valid() > 0; }
    double memorySeconds() const { return mem_.valid() / (double)fs_; }

    void process(const float* inL, const float* inR, float* outL, float* outR, int n)
    {
        const Settings& s = s_;
        // ---- engage / bypass transitions (manual p.21 and p.40-43) ----
        if (clearReq_) { mem_.clear(); clearReq_ = false; }
        if (s.engaged != prevEngaged_)
        {
            if (!s.engaged)
            {
                if (!s.collect && !s.always) mem_.clear();    // bypass dumps the memory and starts fresh
                if (!s.trails) echo_.clear();                 // no trails: the echoes stop
            }
            else if (!s.always && !s.collect)
                echo_.clear();                                // trails still fading are interrupted and cleared
            prevEngaged_ = s.engaged;
            away_ = false; autoTimer_ = 0.0;
        }

        // ---- per-block control values ----
        const double D = std::clamp(s.sizeSec, kSizeMinSec, kSizeMaxSec) * fs_ - 1.0;   // read before write: -1
        const bool loop = s.loop && s.engaged;
        const bool wipe = s.wipe;
        float fb = repeatsGain(s.repeats);
        if (!s.engaged && s.always) fb = std::min(fb, 0.85f);      // ALWAYS safety: no infinite stacking in bypass
        const float lvl = levelGain(s.level);
        const float m = bipolar(s.modify);
        const float am = std::fabs(m);
        const int mod = s.mod;
        const double memMax = (double)mem_.len() - fs_ * 0.5;

        // play head targets
        const double spread = lockToSize(spreadSec(s.spread), D / fs_, true) * fs_;
        const bool autoMode = !s.manual || s.scanHold;
        if (!autoMode)
        {
            tgt1_ = lockToSize(manualScanSec(s.scan), D / fs_, false) * fs_;
            away_ = false;
        }
        else
            autoScan(n, D);
        tgt1_ = std::clamp(tgt1_, 0.0, memMax);
        tgt2_ = std::clamp(tgt1_ + spread, 0.0, memMax);
        const float spreadOn = spread > 0.0 ? 1.0f : 0.0f;
        // glide: 30 ms .. 3 s time constant, rate-limited so long journeys scrub ("cloudy")
        const double tau = 0.03 * std::pow(100.0, std::clamp(s.glide, 0.0f, 127.0f) / 127.0);
        double gk = 1.0 / (tau * fs_);
        if (autoMode && !away_ && tgt1_ == 0.0) gk *= 4.0;           // snapping back to real time
        const double maxRate = 24.0;
        // scrub tone: the faster the head moves the darker it gets
        const double speedEst = std::min(maxRate, std::fabs(tgt1_ - off1_) * gk);
        const float scrubC = speedEst < 0.01 ? 1.0f
                           : 1.0f - std::exp(-2.0f * kPi * (float)(16000.0 / (1.0 + 2.0 * speedEst)) / fs_);
        const bool moving = std::fabs(tgt1_ - off1_) > fs_ * 0.01 || std::fabs(tgt2_ - off2_) > fs_ * 0.01 || away_;
        float memGateT = 0.0f;
        if (wipe || s.memDry == 2) memGateT = 1.0f;
        else if (s.memDry == 1 && moving) memGateT = 1.0f;
        if (!s.engaged) memGateT = 0.0f;
        const float gateC = 1.0f - std::exp(-1.0f / (0.05f * fs_));

        // modifier setup
        double W = D;   // speed grain
        while (W > kGrainMaxSec * fs_) W *= 0.5;
        double Wt = D;  // trimmer / dropper slice
        while (Wt > kSliceMaxSec * fs_) Wt *= 0.5;
        const int Wti = std::max(16, (int)Wt);
        float speed = 1.0f;
        if (mod == kStepSpeed) speed = stepSpeed(m);
        else if (mod == kSmoothSpeed) speed = smoothSpeed(m);
        const float trimF = mod == kTrimmer ? trimFraction(m) : 1.0f;
        const int trimL = std::max(8, (int)std::lround(trimF * (float)Wti));
        if (mod == kFilter)
        {
            const float fc = m < 0.0f ? 18000.0f * std::pow(2.0f, -6.3f * am) : 30.0f * std::pow(2.0f, 7.4f * am);
            setSvf(fc, 0.25f + 0.55f * am);
        }
        // stability tone: two one-poles
        const float stabC = 1.0f - std::exp(-2.0f * kPi * (14000.0f * (1.0f - 0.82f * am)) / fs_);
        const float noiseAmt = (mod == kStability && m > 0.0f) ? 0.012f * am : 0.0f;
        // dropper
        const int slots = 2 + (int)(am * am * am * 40.0f);
        const int slotLen = std::max((int)(0.006f * fs_), Wti / slots);
        // feed path tone: smudged and tinny
        const float hpC = 1.0f - std::exp(-2.0f * kPi * 150.0f / fs_);
        const float lpC = 1.0f - std::exp(-2.0f * kPi * 6500.0f / fs_);
        const float xfShort = (float)std::min(0.01 * fs_, W * 0.25);

        const float dryT = dryTarget();
        const float wetT = s.engaged ? 1.0f : 0.0f;
        const float smC = 1.0f - std::exp(-1.0f / (0.008f * fs_));
        const float echoMute = wipe ? 0.0f : 1.0f;
        const bool trailsRun = !s.engaged && s.trails;
        const bool bend = s.bend;                               // BENT page: everything below is skipped while down
        const int ramBits = kRamBits[std::clamp(s.bRam, 0, 2)];

        for (int i = 0; i < n; ++i)
        {
            const float xl = inL[i], xr = inR[i];
            if (bend && --bendCtl_ <= 0) bendControl(D, memMax, ramBits);

            // --- 1. echo read (modified) ---
            double extra = 0.0;
            if (mod == kStability) extra = stabilityOffset(am);
            planModReader(mod, D, W, speed, trimF, trimL, Wti, xfShort);
            float el, er;
            if (bend) bentEchoRead(extra, el, er);                   // LEAK drift, ADDR XOR scramble
            else modR_.read(echo_, extra, el, er);
            processTap(mod, m, am, el, er, stabC, noiseAmt, slotLen, Wti);

            // clean read (OUT mode and the loop): plain SIZE
            float cl = el, cr = er;
            const bool needClean = loop || s.mode == kOut;
            if (needClean)
            {
                keepAt(cleanR_, D, 0.03 * fs_);
                cleanR_.read(echo_, 0.0, cl, cr);
            }

            // --- 2. memory write (FEED adds the output) ---
            float ml = xl, mr = xr;
            if (s.mode == kFeed && s.engaged)
            {
                float fl = (wipe ? lastMemDryL_ : el), fr = (wipe ? lastMemDryR_ : er);
                feedTone(fl, fr, hpC, lpC);
                ml += fb * fl; mr += fb * fr;
            }
            if (s.engaged || s.always)
            {
                if (s.collect && s.engaged) mem_.overdub(ml, mr);
                else mem_.write(sat(ml), sat(mr));
                if (bend) bentMemWrite(ml, mr, ramBits);              // GHOST, RAM word size, BIT STICK
            }
            else if (s.collect && s.trails)
                mem_.skip();                                   // memory keeps moving forward, audio kept

            // --- 3. play heads ---
            stepGlide(off1_, tgt1_, gk, maxRate);
            stepGlide(off2_, tgt2_, gk, maxRate);
            float p1l, p1r, p2l = 0.0f, p2r = 0.0f;
            mem_.read(off1_, p1l, p1r);
            if (bend && rotOn_) rot(0, p1l, p1r);                    // ROT: old memory decays
            spreadG_ += (spreadOn - spreadG_) * gateC;
            if (spreadG_ > 1e-4f)
            {
                mem_.read(off2_, p2l, p2r);
                if (bend && rotOn_) rot(1, p2l, p2r);
                p2l *= spreadG_; p2r *= spreadG_;
            }
            float pl = p1l + p2l, pr = p1r + p2r;
            f1L_ += (pl - f1L_) * scrubC; f1R_ += (pr - f1R_) * scrubC;   // scrub tone
            pl = f1L_; pr = f1R_;

            // --- 4. echo write ---
            const float inGate = (s.engaged && !loop && !wipe) ? 1.0f : 0.0f;
            float wl, wr;
            if (loop) { wl = cl; wr = cr; }                                    // frozen loop: feedback exactly 1
            else if (s.mode == kIn) { wl = pl * inGate + fb * el; wr = pr * inGate + fb * er; }
            else if (s.mode == kOut) { wl = pl * inGate + fb * cl; wr = pr * inGate + fb * cr; }
            else { wl = pl * inGate; wr = pr * inGate; }                       // FEED: repeats live in the memory
            if (!s.engaged && !trailsRun) { wl = wr = 0.0f; }
            if (bend && spliceOn_ && !loop) splice(wl, wr);           // SPLICE: level / tone step per lap
            echo_.write(sat(wl), sat(wr));

            // --- 5. output ---
            memGate_ += (memGateT - memGate_) * gateC;
            const float mdl = pl * memGate_, mdr = pr * memGate_;
            lastMemDryL_ = mdl; lastMemDryR_ = mdr;
            wetG_ += (wetT - wetG_) * smC;
            dryG_ += (dryT - dryG_) * smC;
            const float echoG = (s.engaged ? wetG_ : (trailsRun ? 1.0f : wetG_)) * echoMute;
            outL[i] = xl * dryG_ + lvl * (el * echoG + mdl * wetG_);
            outR[i] = xr * dryG_ + lvl * (er * echoG + mdr * wetG_);
            if (bend && bumpLeft_ > 0)
            {   // SPLICE: the bump as the splice passes the head
                const float t = 1.0f - (float)bumpLeft_ / (float)bumpLen_;
                const float b = bumpAmp_ * (bumpLeft_ == bumpLen_ ? 1.5f : 4.0f * t * (1.0f - t));
                outL[i] += lvl * b * echoG; outR[i] += lvl * b * echoG;
                --bumpLeft_;
            }

            if (++phase_ >= (int64_t)D)
            {
                phase_ = 0;
                if (bend) spliceLap();
            }
        }
    }

private:
    float dryTarget() const
    {
        if (!s_.dryKill) return 1.0f;
        if (s_.dryKillType == 1) return s_.engaged ? 0.0f : 1.0f;   // SERIES
        return 0.0f;                                                 // TRUE
    }

    static void stepGlide(double& off, double tgt, double gk, double maxRate)
    {
        double step = (tgt - off) * gk;
        if (step > maxRate) step = maxRate;
        if (step < -maxRate) step = -maxRate;
        off += step;
        if (std::fabs(tgt - off) < 0.5) off = tgt;
    }

    // Holds a reader at delay D (+ its relative offset), re-jumping with a crossfade when SIZE moves.
    static void keepAt(Reader& r, double D, double xf)
    {
        if (r.fading()) return;
        if (r.rate != 0.0 || std::fabs(r.d - D) > std::max(1.0, D * 0.002)) r.jump(D, 0.0, (int)xf);
    }

    // ---- auto scan: wander into the memory, then snap back to real time (manual p.22) ----
    void autoScan(int n, double D)
    {
        const float a = s_.scanHold ? 1.0f : std::clamp(s_.scan / 127.0f, 0.0f, 1.0f);
        if (a < 0.02f) { away_ = false; tgt1_ = 0.0; autoTimer_ = 0.0; return; }
        autoTimer_ -= n;
        if (autoTimer_ > 0.0) return;
        const double interval = std::clamp(D, 0.5 * fs_, 4.0 * fs_);
        const bool always = a >= 0.97f;
        if (away_ && !always)
        {
            away_ = false; tgt1_ = 0.0; autoTimer_ = interval;
            return;
        }
        const float p = always ? 1.0f : 0.06f + 0.7f * a * a;
        if (rng_.uni() >= p) { autoTimer_ = interval; return; }
        const double filled = (double)mem_.valid() - fs_ * 0.5;
        const double depth = std::min(filled, kMemSec * fs_) * (0.04 + 0.96 * std::pow((double)a, 1.6));
        if (depth < D) { autoTimer_ = interval; return; }
        double t = std::max(1.0, std::round(rng_.uni() * depth / D)) * D;
        tgt1_ = std::min(t, filled);
        away_ = true;
        const double stay = (0.6 + 2.4 * rng_.uni()) * fs_;
        const double tau = 0.03 * std::pow(100.0, std::clamp(s_.glide, 0.0f, 127.0f) / 127.0) * fs_;
        autoTimer_ = std::ceil(stay / D) * D + 3.0 * tau;
    }

    // ---- where the modified echo is read from ----
    void planModReader(int mod, double D, double W, float speed, float trimF, int trimL, int Wt, float xfShort)
    {
        if ((mod == kStepSpeed || mod == kSmoothSpeed) && speed != 1.0f)
        {
            if (--grainLeft_ <= 0 && !modR_.fading())
            {
                const double s = speed;
                const double start = s < 1.0 ? D : D + (s - 1.0) * W;
                modR_.jump(start, 1.0 - s, (int)xfShort);
                grainLeft_ = (int)W;
            }
            return;
        }
        if (mod == kTrimmer && trimF < 1.0f)
        {
            if (trimPos_ >= Wt) trimPos_ = 0;
            if (trimPos_ % trimL == 0)
            {
                const bool cutEnd = bipolar(s_.modify) < 0.0f;
                const double d = cutEnd ? D + trimPos_ : D + trimPos_ - (Wt - trimL);
                modR_.jump(std::max(1.0, d), 0.0, std::min((int)(0.004 * fs_), trimL / 4));
            }
            ++trimPos_;
            return;
        }
        grainLeft_ = 0;
        keepAt(modR_, D, 0.03 * fs_);
    }

    // A2 stability: slow wow (random walk) + flutter, as extra delay (always >= 0)
    double stabilityOffset(float a)
    {
        if (--wowTimer_ <= 0) { wowT_ = rng_.uni(); wowTimer_ = (int)(0.045f * fs_); }
        wowV_ += (wowT_ - wowV_) * (1.0f / (0.4f * fs_));
        // flutter phasor at 6.5 Hz (rotation, no per-sample trig)
        const float c = flC_ * flCw_ - flS_ * flSw_;
        flS_ = flC_ * flSw_ + flS_ * flCw_;
        flC_ = c;
        const float norm = 1.5f - 0.5f * (flC_ * flC_ + flS_ * flS_);   // keep the phasor on the unit circle
        flC_ *= norm; flS_ *= norm;
        return (double)(a * a * 0.006f * fs_ * wowV_ + a * 0.0004f * fs_ * 0.5f * (1.0f + flS_));
    }

    void processTap(int mod, float m, float am, float& l, float& r, float stabC, float noiseAmt, int slotLen, int Wt)
    {
        switch (mod)
        {
            case kStability:
            {
                if (am < 0.01f) break;
                lp_[0] += (l - lp_[0]) * stabC; lp_[1] += (lp_[0] - lp_[1]) * stabC;
                lp_[2] += (r - lp_[2]) * stabC; lp_[3] += (lp_[2] - lp_[3]) * stabC;
                const float drive = 1.0f + 1.5f * am;
                l = sat(lp_[1] * drive) / (1.0f + 0.5f * am);
                r = sat(lp_[3] * drive) / (1.0f + 0.5f * am);
                if (noiseAmt > 0.0f)
                {
                    float nl = rng_.bi(), nr = rng_.bi();
                    if ((rng_.next() & 0x3FFF) == 0) { nl *= 30.0f; nr *= 30.0f; }   // the odd tape crackle
                    l += nl * noiseAmt; r += nr * noiseAmt;
                }
                break;
            }
            case kFilter:
            {
                if (am < 0.02f) break;
                l = svf(l, 0, m < 0.0f);
                r = svf(r, 1, m < 0.0f);
                break;
            }
            case kDropper:
            {
                if (am < 0.03f) break;
                if (dropPos_ >= Wt) { dropPos_ = 0; ++windowCount_; }
                if (dropPos_ % slotLen == 0)
                {
                    const uint32_t slot = (uint32_t)(dropPos_ / slotLen);
                    const uint32_t seed = m > 0.0f ? 0xC0FFEEu : hash32(windowCount_ * 2654435761u + 17u);  // pattern | random
                    const uint32_t h = hash32(seed ^ (slot * 0x9E3779B9u));
                    const float prob = 0.12f + 0.5f * am;
                    const bool drop = (float)(h & 0xFFFF) / 65536.0f < prob;
                    const float depth = 0.35f + 0.65f * (float)((h >> 16) & 0xFF) / 255.0f;
                    gateT_ = drop ? 1.0f - depth : 1.0f;
                    const float t = ((h >> 24) & 1) ? 0.0008f : std::min(0.025f, 0.4f * (float)slotLen / fs_);
                    gateC_ = 1.0f - std::exp(-1.0f / (t * fs_));
                }
                ++dropPos_;
                gate_ += (gateT_ - gate_) * gateC_;
                l *= gate_; r *= gate_;
                break;
            }
            default: break;
        }
    }

    // B2: 12 dB/oct TPT state variable filter, low-pass counter-clockwise / high-pass clockwise
    void setSvf(float fc, float res)
    {
        fc = std::clamp(fc, 10.0f, 0.45f * fs_);
        g_ = std::tan(kPi * fc / fs_);
        k_ = 2.0f - 1.9f * std::clamp(res, 0.0f, 1.0f);
        a1_ = 1.0f / (1.0f + g_ * (g_ + k_)); a2_ = g_ * a1_; a3_ = g_ * a2_;
    }
    float svf(float x, int ch, bool lowpass)
    {
        float& ic1 = z_[ch * 2];
        float& ic2 = z_[ch * 2 + 1];
        const float v3 = x - ic2;
        const float v1 = a1_ * ic1 + a2_ * v3;
        const float v2 = ic2 + a2_ * ic1 + a3_ * v3;
        ic1 = 2.0f * v1 - ic1; ic2 = 2.0f * v2 - ic2;
        return lowpass ? v2 : x - k_ * v1 - v2;
    }

    // FEED: each pass a little more smudged (allpass diffusion) and tinny (band-limited)
    void feedTone(float& l, float& r, float hpC, float lpC)
    {
        f2L_ += (l - f2L_) * hpC; f2R_ += (r - f2R_) * hpC;
        l -= f2L_; r -= f2R_;
        lp_[4] += (l - lp_[4]) * lpC; lp_[5] += (r - lp_[5]) * lpC;
        l = lp_[4]; r = lp_[5];
        const int lens[2] = { (int)(0.0047f * fs_), (int)(0.0113f * fs_) };
        for (int k = 0; k < 2; ++k)
        {
            std::vector<float>& b = ap_[k];
            const int len = std::max(1, std::min(lens[k], (int)b.size() / 2 - 1));
            int& p = apPos_[k];
            if (p >= len) p = 0;
            const float g = 0.5f;
            const float dl = b[(size_t)p * 2], dr = b[(size_t)p * 2 + 1];
            const float yl = -g * l + dl, yr = -g * r + dr;
            b[(size_t)p * 2] = l + g * yl; b[(size_t)p * 2 + 1] = r + g * yr;
            l = yl; r = yr;
            ++p;
        }
    }

    // ===== BENT page (0.2.0) ===================================================================================
    // Control rate (every 32 samples while BEND is up). Bend randomness comes from brng_ only, so the stock path's
    // random numbers (auto scan, dropper, stability) never change.
    //   ROT       old memory decays: each play head's read is low-passed and cut to fewer bits, the further back it
    //             reads the more (16 bits / 18 kHz at "now" .. 4 bits / 250 Hz three minutes back; a floor so even
    //             a head at "now" rots a little at full ROT).
    //   BIT STICK data lines on the memory RAM: single bits flip at random, and now and then a line sticks high,
    //             sticks low or inverts for 10-250 ms. It is written into the memory, so the damage comes back on
    //             every scan. RAM decides which bits are exposed (the word's upper bits, never the sign bit).
    //   ADDR XOR  shorted address lines on the echo RAM: while the contact is made (in 1-4 eighths of SIZE), the
    //             echo read index is XORed with 1-4 bits just below SIZE's top bit (Permut8-style chunk jumps),
    //             5 ms crossfade on every change.
    //   GHOST     bus collisions: a 20-200 ms burst of what is being recorded lands in a random old spot of the
    //             memory, and that spot's old audio comes back into "now" (who wrote that?).
    //   SPLICE    a tape-loop splice: each SIZE lap a bump passes the head and the echo takes a random level / tone
    //             step (tilt), which builds up in the repeats; bounded, never louder than 1.05x per lap.
    //   LEAK      a memory leak: the echo read point drifts (smooth random velocity, up to +-1.2 %, within 0.35 s),
    //             so the echo slowly wanders in pitch.
    //   RAM       memory word size 16 / 12 / 8 bits (12 = the EHX 16-Second Delay's grit).
    void bendIdle()
    {
        bendCtl_ = 0; rotOn_ = false; stickP_ = 0.0f;
        stuckOr_ = 0; stuckAnd_ = 0xFFFF; stuckXor_ = 0; stuckLeft_ = 0;
        xorMask_ = xorOld_ = 0; xorFade_ = 0; xorTimer_ = 0;
        ghostLeft_ = 0;
        leakOff_ = leakVel_ = leakVT_ = 0.0; leakTimer_ = 0; leakOn_ = false;
        spG_ = spGs_ = 1.0f; spT_ = spTs_ = 0.0f; spliceOn_ = false; bumpLeft_ = 0;
    }

    void bendControl(double D, double memMax, int ramBits)
    {
        bendCtl_ = 32;
        const float blk = 32.0f / fs_;
        const float rt = std::clamp(s_.bRot / 127.0f, 0.0f, 1.0f);
        const float st = std::clamp(s_.bStick / 127.0f, 0.0f, 1.0f);
        const float xo = std::clamp(s_.bXor / 127.0f, 0.0f, 1.0f);
        const float gh = std::clamp(s_.bGhost / 127.0f, 0.0f, 1.0f);
        const float sp = std::clamp(s_.bSplice / 127.0f, 0.0f, 1.0f);
        const float lk = std::clamp(s_.bLeak / 127.0f, 0.0f, 1.0f);

        // ROT
        rotOn_ = rt > 0.0f;
        if (rotOn_)
            for (int h = 0; h < 2; ++h)
            {
                const double off = h == 0 ? off1_ : off2_;
                const float age = (float)std::clamp(off / (kMemSec * fs_), 0.0, 1.0);
                const float depth = rt * (0.3f + 0.7f * std::sqrt(age));
                const float steps = std::exp2(15.0f - 12.0f * depth);               // 16 bits .. 4 bits
                rotSteps_[h] = steps; rotInv_[h] = 1.0f / steps;
                const float fc = 18000.0f * std::exp2(-6.2f * depth);               // 18 kHz .. 250 Hz
                rotC_[h] = 1.0f - std::exp(-2.0f * kPi * std::min(fc, 0.45f * fs_) / fs_);
            }

        // BIT STICK
        bitLo_ = 16 - ramBits + 2;
        stickP_ = st * st * 0.0015f;
        if (stuckLeft_ > 0)
        {
            stuckLeft_ -= 32;
            if (stuckLeft_ <= 0 || st <= 0.0f) { stuckOr_ = 0; stuckAnd_ = 0xFFFF; stuckXor_ = 0; stuckLeft_ = 0; }
        }
        else if (st > 0.0f && brng_.uni() < st * st * 0.006f)
        {
            const uint16_t bit = (uint16_t)(1u << stickBit());
            const uint32_t kind = brng_.next() % 3;
            if (kind == 0) stuckOr_ = bit;
            else if (kind == 1) stuckAnd_ = (uint16_t)~bit;
            else stuckXor_ = bit;
            stuckLeft_ = (int)((0.01f + 0.24f * brng_.uni()) * fs_);
        }

        // ADDR XOR
        if (xo > 0.0f)
        {
            xorTimer_ -= 32;
            if (xorTimer_ <= 0)
            {
                int mask = 0;
                if (brng_.uni() < 0.15f + 0.75f * xo)
                {
                    const int top = std::ilogb(std::max(D, 64.0));
                    const int lines = 1 + (int)(xo * 3.99f);
                    for (int k = 0; k < lines; ++k) mask |= 1 << (top - 1 - (int)(brng_.uni() * 4.99f));
                }
                const double unit = std::clamp(D / 8.0, 0.03 * fs_, 1.0 * fs_);
                xorTimer_ = (int)(unit * (1 + (int)(brng_.uni() * 3.99f)));
                setXorMask(mask);
            }
        }
        else setXorMask(0);

        // GHOST
        if (ghostLeft_ <= 0 && gh > 0.0f && mem_.valid() > (int)fs_ && brng_.uni() < (0.2f + 2.8f * gh * gh) * blk)
        {
            const int len = (int)((0.02f + 0.18f * brng_.uni()) * fs_);
            const double room = std::min((double)mem_.valid(), memMax) - 0.25 * fs_ - len;
            if (room > 0.25 * fs_)
            {
                ghostBack_ = (int)(0.25 * fs_ + brng_.uni() * (room - 0.25 * fs_));
                ghostLen_ = ghostLeft_ = len;
                ghostRamp_ = std::max(1.0f, 0.003f * fs_);
                ghostAmt_ = 0.55f + 0.45f * gh;
            }
        }

        // LEAK
        leakOn_ = lk > 0.0f || leakOff_ > 0.0;
        if (leakOn_)
        {
            if (--leakTimer_ <= 0)
            {
                leakVT_ = brng_.bi() * lk * 0.012;
                leakTimer_ = (int)((0.3f + 1.2f * brng_.uni()) / blk) + 1;
            }
            const double mx = lk * 0.35 * fs_;
            if (leakOff_ > 0.8 * mx) leakVT_ = -std::fabs(leakVT_) - (lk <= 0.0f ? 0.004 : 0.0);
            else if (leakOff_ < 0.2 * mx) leakVT_ = std::fabs(leakVT_);
        }

        // SPLICE
        if (sp <= 0.0f) { spG_ = 1.0f; spT_ = 0.0f; bumpLeft_ = 0; }
        spliceOn_ = sp > 0.0f || std::fabs(spGs_ - 1.0f) > 1e-4f || std::fabs(spTs_) > 1e-4f;
        spLpC_ = 1.0f - std::exp(-2.0f * kPi * 1200.0f / fs_);
    }

    int stickBit() { return std::min(14, bitLo_ + (int)(brng_.uni() * (float)(15 - bitLo_))); }

    void setXorMask(int m)
    {
        if (m == xorMask_) return;
        xorOld_ = xorMask_; xorMask_ = m; xorFade_ = xorFadeLen_;
    }

    void bentEchoRead(double extra, float& l, float& r)
    {
        if (leakOn_)
        {
            leakVel_ += (leakVT_ - leakVel_) * leakGlide_;
            leakOff_ += leakVel_;
            if (leakOff_ < 0.0) { leakOff_ = 0.0; leakVel_ = 0.0; }
            if (leakOff_ > 0.4 * fs_) { leakOff_ = 0.4 * fs_; leakVel_ = 0.0; }
            extra += leakOff_;
        }
        const double d0 = modR_.d + extra;
        const int64_t i0 = (int64_t)d0;
        float ol = 0.0f, orr = 0.0f;
        const bool fade = xorFade_ > 0;
        if (fade) echo_.read(d0 + (double)((i0 ^ xorOld_) - i0), ol, orr);
        modR_.read(echo_, extra + (double)((i0 ^ xorMask_) - i0), l, r);
        if (fade)
        {
            const float g = (float)xorFade_ / (float)xorFadeLen_;
            l += (ol - l) * g; r += (orr - r) * g;
            --xorFade_;
        }
    }

    void bentMemWrite(float ml, float mr, int ramBits)
    {
        if (ghostLeft_ > 0)
        {
            const int pos = ghostLen_ - ghostLeft_;
            const float e = std::min(1.0f, (float)std::min(pos, ghostLeft_) / ghostRamp_) * ghostAmt_;
            float ol, orr;
            mem_.peekAt(ghostBack_, ol, orr);
            mem_.blendAt(ghostBack_, sat(ml), sat(mr), e);   // the input lands in an old spot ..
            mem_.blendAt(0, ol, orr, e);                     // .. and the old spot's audio lands in "now"
            --ghostLeft_;
        }
        uint16_t xl = 0, xr = 0;
        if (stickP_ > 0.0f && brng_.uni() < stickP_)
        {
            const uint16_t bit = (uint16_t)(1u << stickBit());
            if (brng_.next() & 1) xl = bit; else xr = bit;
        }
        if (ramBits < 16 || stuckOr_ || stuckAnd_ != 0xFFFF || stuckXor_ || xl || xr)
            mem_.bendLast(ramBits, stuckOr_, stuckAnd_, (uint16_t)(xl ^ stuckXor_), (uint16_t)(xr ^ stuckXor_));
    }

    void rot(int h, float& l, float& r)
    {
        float& a = rotLp_[h * 2];
        float& b = rotLp_[h * 2 + 1];
        a += (l - a) * rotC_[h]; b += (r - b) * rotC_[h];
        l = std::floor(a * rotSteps_[h] + 0.5f) * rotInv_[h];
        r = std::floor(b * rotSteps_[h] + 0.5f) * rotInv_[h];
    }

    void spliceLap()
    {
        const float sp = std::clamp(s_.bSplice / 127.0f, 0.0f, 1.0f);
        if (sp <= 0.0f) return;
        spG_ = std::clamp(1.0f + (spG_ - 1.0f) * 0.5f + sp * 0.14f * brng_.bi(), 1.0f - 0.3f * sp, 1.0f + 0.05f * sp);
        spT_ = std::clamp(spT_ * 0.5f + sp * 0.35f * brng_.bi(), -0.6f * sp, 0.4f * sp);
        bumpLen_ = bumpLeft_ = std::max(8, (int)(0.004f * fs_));
        bumpAmp_ = sp * (0.04f + 0.06f * brng_.uni()) * ((brng_.next() & 1) ? 1.0f : -1.0f);
    }

    // SPLICE on what goes into the echo: never boosts (tilt cuts lows or highs), gain at most 1.05x
    void splice(float& l, float& r)
    {
        spGs_ += (spG_ - spGs_) * spSm_;
        spTs_ += (spT_ - spTs_) * spSm_;
        spLp_[0] += (l - spLp_[0]) * spLpC_; spLp_[1] += (r - spLp_[1]) * spLpC_;
        if (spTs_ < 0.0f) { l += spTs_ * (l - spLp_[0]); r += spTs_ * (r - spLp_[1]); }
        else { l -= spTs_ * spLp_[0]; r -= spTs_ * spLp_[1]; }
        l *= spGs_; r *= spGs_;
    }

    Rng brng_{ 0xB3E7D1A5u };
    int bendCtl_ = 0, bitLo_ = 2, stuckLeft_ = 0, xorMask_ = 0, xorOld_ = 0, xorFade_ = 0, xorFadeLen_ = 240, xorTimer_ = 0;
    int ghostBack_ = 0, ghostLen_ = 1, ghostLeft_ = 0, leakTimer_ = 0, bumpLen_ = 1, bumpLeft_ = 0;
    uint16_t stuckOr_ = 0, stuckAnd_ = 0xFFFF, stuckXor_ = 0;
    bool rotOn_ = false, leakOn_ = false, spliceOn_ = false;
    float rotSteps_[2] = { 32768.0f, 32768.0f }, rotInv_[2] = { 1.0f / 32768.0f, 1.0f / 32768.0f }, rotC_[2] = { 1.0f, 1.0f };
    float rotLp_[4] = {};
    float stickP_ = 0.0f, ghostRamp_ = 1.0f, ghostAmt_ = 0.0f;
    float spG_ = 1.0f, spGs_ = 1.0f, spT_ = 0.0f, spTs_ = 0.0f, spSm_ = 0.01f, spLpC_ = 0.1f, spLp_[2] = {}, bumpAmp_ = 0.0f;
    double leakOff_ = 0.0, leakVel_ = 0.0, leakVT_ = 0.0, leakGlide_ = 1e-4;

    Settings s_;
    float fs_ = 48000.0f;
    Ring mem_, echo_;
    Reader modR_, cleanR_;
    Rng rng_;
    double off1_ = 0.0, off2_ = 0.0, tgt1_ = 0.0, tgt2_ = 0.0, autoTimer_ = 0.0;
    bool away_ = false, clearReq_ = false, prevEngaged_ = true;
    float spreadG_ = 0.0f, memGate_ = 0.0f, wetG_ = 1.0f, dryG_ = 1.0f;
    float lastMemDryL_ = 0.0f, lastMemDryR_ = 0.0f;
    int grainLeft_ = 0, trimPos_ = 0, dropPos_ = 0, wowTimer_ = 0;
    uint32_t windowCount_ = 0;
    int64_t phase_ = 0;
    float gate_ = 1.0f, gateT_ = 1.0f, gateC_ = 0.01f;
    float wowV_ = 0.0f, wowT_ = 0.0f, flC_ = 1.0f, flS_ = 0.0f, flCw_ = 1.0f, flSw_ = 0.0f;
    float lp_[6] = {};
    float z_[4] = {};
    float g_ = 0.1f, k_ = 1.4f, a1_ = 0.0f, a2_ = 0.0f, a3_ = 0.0f;
    float f1L_ = 0.0f, f1R_ = 0.0f, f2L_ = 0.0f, f2R_ = 0.0f;
    std::vector<float> ap_[2];
    int apPos_[2] = { 0, 0 };
};

// ------------------------------------------------------------------------------------------------------------------
// Ramping (manual p.44): BOUNCE = continuous motion, off = one movement when the pedal turns on.
// Waves from the dip switches: triangle (default), RANDOM = smooth random, SHAPE = square, both = stepped random.
// ------------------------------------------------------------------------------------------------------------------
class Ramper
{
public:
    static double periodSec(float speed) { return 30.0 * std::pow(1.0 / 300.0, std::clamp(speed, 0.0f, 127.0f) / 127.0); }

    void trigger() { rampPos_ = 0.0; }
    void reset() { phase_ = 0.0; rampPos_ = 1.0; rndA_ = 0.5f; rndB_ = rng_.uni(); rndHeld_ = rng_.uni(); }

    // returns the modulation position 0..1
    float advance(double dt, float speed, bool bounce, bool random, bool shape, bool fall, bool running)
    {
        const double P = periodSec(speed);
        if (!bounce)
        {
            if (running && rampPos_ < 1.0) rampPos_ = std::min(1.0, rampPos_ + dt / (0.5 * P));
            return fall ? 1.0f - (float)rampPos_ : (float)rampPos_;
        }
        if (running)
        {
            phase_ += dt / P;
            while (phase_ >= 1.0) { phase_ -= 1.0; rndA_ = rndB_; rndB_ = rng_.uni(); rndHeld_ = rng_.uni(); }
        }
        const float ph = (float)phase_;
        float w;
        if (random && shape) w = rndHeld_;
        else if (random) w = rndA_ + (rndB_ - rndA_) * (0.5f - 0.5f * std::cos(kPi * ph));
        else if (shape) w = ph < 0.5f ? 1.0f : 0.0f;
        else w = ph < 0.5f ? 2.0f * ph : 2.0f - 2.0f * ph;
        return fall ? 1.0f - w : w;
    }

    // SWEEP bottom: the knob sets the top of the range (0..knob). SWEEP top: the knob sets the bottom (knob..127).
    static float apply(float knob, float w, bool sweepTop)
    {
        return sweepTop ? knob + (127.0f - knob) * (1.0f - w) : knob * w;
    }

private:
    double phase_ = 0.0, rampPos_ = 1.0;
    float rndA_ = 0.5f, rndB_ = 0.5f, rndHeld_ = 0.5f;
    Rng rng_;
};

}  // namespace habit
