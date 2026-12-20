// OldHabits.cpp - Old Habits: an echo with a 3 minute memory for standalone MPCs, in the style of the HABIT echo
// pedal (experimental delay + looper), with every control on the pedal's own MIDI CC values.
//
// SPDX-License-Identifier: MIT
//
// The DSP lives in habit_engine.h, the frozen parameter list and CC map in habit_params.h (both shared with the
// DSP tests). This file feeds the engine, runs ramping / expression / tap tempo / tempo sync, handles the preset
// toggle's two slots and maps parameters to and from the pedal's CCs.
//
// Threads: process() (audio) reads parameters, runs the engine and queues CC output. Everything that writes
// parameters back (preset recall, momentary buttons, LEDs) happens on a low-priority worker thread.
//
// 0.2.3 crash fix (docs/KNOWN-ISSUES.md): the plugin sometimes took the MPC down right after it was added to a track.
//   * prepare() and reset() can arrive on the MPC's UI thread while process() is already running (SDK host
//     contract), and the SDK's lazy prepare could then run on both threads at once: two threads reallocating the
//     same ~46 MB tape. The tape is now allocated once, in the constructor (for up to 48 kHz); prepare() and reset()
//     only leave a note that the audio thread acts on at the start of its next block (the Lost Habits pattern).
//   * the worker thread called the host (audioMasterAutomate) from its own thread, from the first second on. It now
//     only raises a flag; the audio thread tells the host, a few parameters a block, and not in the first 2 s after
//     the plugin opens or a project loads (the same rules as gc_preset_report.h).
//
// 0.2.4 (docs/KNOWN-ISSUES.md, issue #2: still crashing on the 64-bit MPCs, cause not confirmed):
//   * on MPC hardware the plugin no longer says it takes or sends MIDI, and no longer hands the MPC a MIDI message
//     on every knob move. It was the only GreasyCratez plugin doing either, and the MPC used none of it.
//   * the worker thread starts once the plugin object is completely built and is stopped before it starts to be
//     destroyed (see the entry at the end).
//
// MIDI: the MPC gives effects no MIDI and drops plugin MIDI output (SDK host contract), so on the MPC the CC map is
// for driving the real pedal from a MIDI track (docs/CC-MAP.md). Desktop hosts, which pass MIDI, get the same CCs
// both ways; MPC hardware builds leave the MIDI code out (kHostMidi below).

#include "mpc_plugin.h"
#include "gc_preset_report.h"   // the MPC's knobs follow a preset pick
#include "habit_engine.h"
#include "habit_params.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#if defined(__linux__)
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

using namespace habitp;

// MIDI in / out with the host: on for desktop hosts, the web page and the PC test builds, off on MPC hardware
// (32-bit and 64-bit ARM Linux). A test can set it either way with -DOLD_HABITS_HOST_MIDI=0 or =1.
#ifndef OLD_HABITS_HOST_MIDI
  #if defined(__linux__) && (defined(__arm__) || defined(__aarch64__))
    #define OLD_HABITS_HOST_MIDI 0
  #else
    #define OLD_HABITS_HOST_MIDI 1
  #endif
#endif

namespace {
constexpr bool kHostMidi = OLD_HABITS_HOST_MIDI != 0;

// SIZE with MIDI Clock = Listen: note values in beats, shortest to longest (the engine caps SIZE at 60 s)
constexpr int kNumSync = 16;
const char* const kSyncName[kNumSync] = { "1/16", "1/8T", "1/8", "1/4T", "1/8D", "1/4", "1/2T", "1/4D", "1/2", "1/2D",
                                          "1 Bar", "2 Bars", "4 Bars", "8 Bars", "16 Bars", "32 Bars" };
constexpr double kSyncBeats[kNumSync] = { 0.25, 1.0 / 3.0, 0.5, 2.0 / 3.0, 0.75, 1.0, 4.0 / 3.0, 1.5, 2.0, 3.0,
                                          4.0, 8.0, 16.0, 32.0, 64.0, 128.0 };
int syncIndex(float k) { return std::clamp((int)std::lround(k / 127.0f * (kNumSync - 1)), 0, kNumSync - 1); }

void fmtSec(char* buf, size_t n, double s)
{
    if (s < 1.0) std::snprintf(buf, n, "%.0f ms", s * 1000.0);
    else if (s < 10.0) std::snprintf(buf, n, "%.2f s", s);
    else std::snprintf(buf, n, "%.1f s", s);
}
}  // namespace

class OldHabits : public mpc::Plugin
{
public:
    OldHabits() : mpc::Plugin(makeInfo())
    {
        using namespace mpc;
        auto knob = [&](const char* id, const char* name, float def) { addParam(floatParam(id, name, 0.0f, 127.0f, def, "", 0)); };
        auto tri = [&](const char* id, const char* name, std::vector<std::string> c, int def) { addParam(choiceParam(id, name, std::move(c), def)); };
        auto momentary = [&](const char* id, const char* name) { Param p = boolParam(id, name, false); p.automatable = false; addParam(p); };
        // pedal face
        knob("level", "Level", 80);                                   // echo volume (wet)
        knob("modify", "Modify", 64);                                 // modifier amount; noon = neutral
        tri("modnum", "Mod Number", { "1", "2", "3" }, 0);            // which modifier of the bank
        momentary("tap", "Tap");                                      // two taps set SIZE
        knob("repeats", "Repeats", 50);                               // number of echoes; max = infinite
        knob("spread", "Spread", 0);                                  // second echo from further back in memory
        tri("modbank", "Mod Bank", { "A", "Off", "B" }, 1);           // modifier bank A / off / B
        tri("preset", "Preset", { "Left", "Live", "Right" }, 1);      // the preset toggle
        knob("size", "Size", 45);                                     // echo interval 50 ms .. 60 s
        knob("scan", "Scan", 0);                                      // auto-scan amount, or MANUAL position
        tri("mode", "Mode", { "In", "Out", "Feed" }, 0);              // modifier inside / after the echo, or feedback
        addParam(boolParam("engage", "Engage", true));                // the bypass footswitch
        // hidden options and holds
        knob("rampspeed", "Ramp Speed", 64);                          // = LEVEL knob while ramping on the pedal
        tri("drykilltype", "Dry Kill Type", { "True", "Series" }, 0);
        tri("midiclock", "MIDI Clock", { "Ignore", "Listen" }, 0);    // Listen: SIZE follows the MPC tempo
        addParam(boolParam("scanhold", "Scan Hold", false));          // TAP held: momentary scanning
        knob("glide", "Glide", 64);                                   // plugin only: how fast the play heads travel
        tri("memdry", "Memory Dry", { "Off", "Scanning", "On" }, 1);
        tri("ramping", "Ramping", { "Stop", "Run" }, 1);
        momentary("clear", "Clear");                                  // both footswitches: clear the memory
        knob("expr", "Expression", 0);
        tri("trails", "Trails", { "Off", "On" }, 0);
        tri("expactive", "Exp Active", { "Off", "On" }, 0);           // "an expression pedal is plugged in"
        addParam(boolParam("loop", "Loop", false));                   // BYPASS held: the echo loops
        // dip switches
        addParam(boolParam("dip_manual", "Manual", false));
        addParam(boolParam("dip_collect", "Collect", false));
        addParam(boolParam("dip_drykill", "Dry Kill", false));
        addParam(boolParam("dip_always", "Always", false));
        addParam(boolParam("dip_latch", "Latch", false));
        addParam(boolParam("dip_wipe", "Wipe", false));
        tri("dip_sweep", "Sweep", { "Bottom", "Top" }, 0);
        tri("dip_polarity", "Polarity", { "Rise", "Fall" }, 0);
        addParam(boolParam("dip_repeats", "Ramp Repeats", false));
        addParam(boolParam("dip_size", "Ramp Size", false));
        addParam(boolParam("dip_modify", "Ramp Modify", false));
        addParam(boolParam("dip_spread", "Ramp Spread", false));
        addParam(boolParam("dip_scan", "Ramp Scan", false));
        addParam(boolParam("dip_bounce", "Bounce", false));
        addParam(boolParam("dip_random", "Random", false));
        addParam(boolParam("dip_shape", "Shape", false));
        // MIDI / presets
        addParam(intParam("midich", "MIDI Ch", 1, 16, 2));
        momentary("savel", "Save Left");
        momentary("saver", "Save Right");
        // LEDs (read-only)
        { Param p = choiceParam("tapled", "Tap LED", { "Off", "On", "Scan" }, 0); p.automatable = false; addParam(p); }
        { Param p = choiceParam("presetled", "Preset LED", { "Off", "Left", "Right", "Flash" }, 0); p.automatable = false; addParam(p); }
        { Param p = choiceParam("bypassled", "Bypass LED", { "Off", "On", "Loop", "Always", "Collect" }, 0); p.automatable = false; addParam(p); }
        // BENT page (0.2.0): circuit bends. Plugin only (no pedal CC); every one is inert while Bend is down.
        knob("b_rot", "Rot", 0);                                      // old memory decays: fewer bits, less bandwidth
        knob("b_stick", "Bit Stick", 0);                              // stuck / flipped bits written into the memory
        knob("b_xor", "Addr XOR", 0);                                 // XOR on the echo read index: chunk scrambles
        knob("b_ghost", "Ghost", 0);                                  // stray writes into random old memory spots
        knob("b_splice", "Splice", 0);                                // a bump and a level / tone step each SIZE lap
        knob("b_leak", "Leak", 0);                                    // the echo slowly drifts in pitch
        tri("b_ram", "RAM", { "16", "12", "8" }, 0);                  // memory word size in bits
        addParam(boolParam("b_bend", "Bend", false));                 // master: down = the stock pedal
        if (numParams() != kNumParams) mpc::log("Old Habits: parameter count mismatch");

        for (int i = 0; i < kNumParams; ++i) { lastSent_[i] = -1; notify_[i].store(false); }
        addPrograms();
        engine_.reserve(48000.0f);   // the whole tape, here and only here (MPCs run at 44.1 / 48 kHz)
        engine_.prepare(48000.0f);
    }

    ~OldHabits() override { stopWorker(); }

    // The worker thread (LEDs, momentary buttons, the preset toggle). The entry at the end of the file starts it once
    // the object is completely built and stops it on effClose before the object is deleted, so the worker never runs
    // while the object is being put together or taken apart (0.2.4). Both are safe to call twice.
    void startWorker()
    {
        if (!worker_.joinable()) worker_ = std::thread([this] { workerLoop(); });
    }
    void stopWorker()
    {
        { std::lock_guard<std::mutex> lk(wakeMutex_); stop_.store(true); }
        wake_.notify_all();
        if (worker_.joinable()) worker_.join();
    }

    // UI thread, possibly while process() runs: only leave a note (see the top of the file).
    void prepare(double sampleRate, int /*maxBlockSize*/) override
    {
        pendingRate_.store(sampleRate > 1000.0 ? sampleRate : 48000.0, std::memory_order_relaxed);
        prepareRequest_.store(true, std::memory_order_release);
    }

    void reset() override { resetRequest_.store(true, std::memory_order_release); }

    void process(mpc::ProcessContext& ctx) override
    {
        if (prepareRequest_.exchange(false, std::memory_order_acq_rel))
        {
            fs_ = pendingRate_.load(std::memory_order_relaxed);
            engine_.prepare((float)fs_);   // allocates nothing up to 48 kHz (a desktop host at 96 kHz: once)
        }
        if (resetRequest_.exchange(false, std::memory_order_acq_rel)) resetNow();
        if (ctx.inputs == nullptr || ctx.outputs == nullptr || ctx.numInputs < 1 || ctx.numOutputs < 1 ||
            ctx.inputs[0] == nullptr || ctx.outputs[0] == nullptr || ctx.numFrames <= 0)
            return;

        if (kHostMidi) handleMidiIn(ctx);
        reportToHost();
        const int n = ctx.numFrames;
        const double dt = (double)n / fs_;
        habit::Settings s;
        const int bank = getInt(kModBank), num = std::clamp(getInt(kModNum), 0, 2);
        s.mod = bank == 1 ? habit::kModNone : (bank == 0 ? habit::kStepSpeed + num : habit::kSmoothSpeed + num);
        s.mode = std::clamp(getInt(kMode), 0, 2);
        s.engaged = getBool(kEngage);
        s.loop = getBool(kLoop);
        s.scanHold = getBool(kScanHold);
        s.manual = getBool(kDipManual); s.collect = getBool(kDipCollect); s.dryKill = getBool(kDipDryKill);
        s.always = getBool(kDipAlways); s.wipe = getBool(kDipWipe);
        s.dryKillType = getInt(kDryKillType); s.memDry = getInt(kMemDry); s.trails = getInt(kTrails) == 1;
        s.glide = get(kGlide);
        s.bend = getBool(kBend);
        s.bRot = get(kBRot); s.bStick = get(kBStick); s.bXor = get(kBXor); s.bGhost = get(kBGhost);
        s.bSplice = get(kBSplice); s.bLeak = get(kBLeak); s.bRam = std::clamp(getInt(kBRam), 0, 2);

        // --- ramping / expression on the knobs whose EXPRESSION / RAMP dips are on ---
        float level = get(kLevel), repeats = get(kRepeats), size = get(kSize), modify = get(kModify);
        float spread = get(kSpread), scan = get(kScan);
        const bool bounce = getBool(kDipBounce);
        if (s.engaged && !prevEngaged_ && !bounce) ramper_.trigger();   // RAMP: one movement when the pedal turns on
        prevEngaged_ = s.engaged;
        const bool dRep = getBool(kDipRepeats), dSize = getBool(kDipSize), dMod = getBool(kDipModify);
        const bool dSpr = getBool(kDipSpread), dScan = getBool(kDipScan);
        const bool targets = dRep || dSize || dMod || dSpr || dScan;
        const bool fall = getInt(kDipPolarity) == 1, top = getInt(kDipSweep) == 1;
        const bool expOn = getInt(kExpActive) == 1;
        if (targets || expOn)
        {
            float w;
            if (expOn) { w = get(kExpression) / 127.0f; if (fall) w = 1.0f - w; }
            else w = ramper_.advance(dt, get(kRampSpeed), bounce, getBool(kDipRandom), getBool(kDipShape), fall, getInt(kRamping) == 1);
            if (dRep) repeats = habit::Ramper::apply(repeats, w, top);
            if (dSize) size = habit::Ramper::apply(size, w, top);
            if (dMod) modify = habit::Ramper::apply(modify, w, top);
            if (dSpr) spread = habit::Ramper::apply(spread, w, top);
            if (dScan) scan = habit::Ramper::apply(scan, w, top);
            if (expOn && !targets) level = habit::Ramper::apply(level, w, top);   // nothing selected: LEVEL
        }
        s.level = level; s.repeats = repeats; s.modify = modify; s.spread = spread; s.scan = scan;

        // --- SIZE: tempo sync (MIDI Clock Listen = the MPC tempo), tap, or the knob ---
        const bool tap = getBool(kTap);
        if (tap && !tapArmed_)
        {
            if (lastTapSample_ >= 0)
            {
                const double sec = (double)(sampleCount_ - lastTapSample_) / fs_;
                if (sec >= habit::kSizeMinSec && sec <= habit::kSizeMaxSec) { tapSec_ = sec; tapKnob_ = get(kSize); }
            }
            lastTapSample_ = sampleCount_;
            sendCC(kTap, 127);
        }
        tapArmed_ = tap;
        if (tapSec_ > 0.0 && std::fabs(get(kSize) - tapKnob_) > 2.0f) tapSec_ = 0.0;   // moving SIZE leaves tap tempo
        const mpc::Transport& tr = ctx.transport;
        if (getInt(kMidiClock) == 1 && tr.valid && tr.tempoValid && tr.bpm > 20.0)
            s.sizeSec = kSyncBeats[syncIndex(size)] * 60.0 / tr.bpm;
        else if (tapSec_ > 0.0 && !dSize)
            s.sizeSec = tapSec_;
        else
            s.sizeSec = habit::sizeSecFromKnob(size);
        sizeSecShown_.store((float)s.sizeSec, std::memory_order_relaxed);

        // --- clear (both footswitches) ---
        const bool clr = getBool(kClear);
        if (clr && !clearArmed_) { engine_.clearMemory(); flash_.store(true); }
        clearArmed_ = clr;
        sampleCount_ += n;

        engine_.set(s);
        const float* inL = ctx.inputs[0];
        const float* inR = ctx.numInputs > 1 && ctx.inputs[1] != nullptr ? ctx.inputs[1] : ctx.inputs[0];
        float* outL = ctx.outputs[0];
        float* outR = ctx.numOutputs > 1 && ctx.outputs[1] != nullptr ? ctx.outputs[1] : ctx.outputs[0];
        engine_.process(inL, inR, outL, outR, n);

        // --- LEDs, for the worker (manual p.14) ---
        const bool blink = ((sampleCount_ * 4) / (int64_t)fs_) % 2 == 0;
        int tl = engine_.scanning() ? 2 : (engine_.periodPhase() < 0.15f ? 1 : 0);
        int bl = 0;
        if (s.engaged) bl = s.loop ? (blink ? 2 : 0) : 1;
        else if (s.always) bl = 3;
        else if (s.collect && engine_.memoryHasAudio()) bl = blink ? 4 : 0;
        tapLed_.store(tl, std::memory_order_relaxed);
        bypassLed_.store(bl, std::memory_order_relaxed);

        sendChangedCCs();
    }

    bool formatValue(int index, float v, std::string& out) override
    {
        char buf[40];
        const int iv = (int)std::lround(v);
        const double sz = sizeSecShown_.load(std::memory_order_relaxed);
        switch (index)
        {
            case kSize:
                if (getInt(kMidiClock) == 1) { out = kSyncName[syncIndex(v)]; return true; }
                fmtSec(buf, sizeof buf, habit::sizeSecFromKnob(v)); out = buf; return true;
            case kRepeats:
                if (v >= 126.5f) { out = "Infinite"; return true; }
                break;
            case kModify: out = modifyText(v); return true;
            case kSpread:
            {
                const double sec = habit::lockToSize(habit::spreadSec(v), sz, true);
                if (sec <= 0.0) { out = "Off"; return true; }
                fmtSec(buf, sizeof buf, sec); out = buf; return true;
            }
            case kScan:
                if (getBool(kDipManual))
                {
                    const double sec = habit::lockToSize(habit::manualScanSec(v), sz, false);
                    if (sec <= 0.0) { out = "Now"; return true; }
                    std::snprintf(buf, sizeof buf, sec < 10.0 ? "-%.2f s" : "-%.0f s", sec); out = buf; return true;
                }
                if (iv <= 2) { out = "Off"; return true; }
                std::snprintf(buf, sizeof buf, iv >= 124 ? "Always" : "%d%%", (int)std::lround(v / 1.27f)); out = buf; return true;
            case kRampSpeed: fmtSec(buf, sizeof buf, habit::Ramper::periodSec(v)); out = buf; return true;
            case kGlide: fmtSec(buf, sizeof buf, 0.03 * std::pow(100.0, std::clamp(v, 0.0f, 127.0f) / 127.0)); out = buf; return true;
            case kTap: case kClear: case kSaveL: case kSaveR: out = ""; return true;
            case kBRot: case kBStick: case kBXor: case kBGhost: case kBSplice: case kBLeak:
                if (iv <= 0) { out = "Off"; return true; }
                std::snprintf(buf, sizeof buf, "%d %%", (int)std::lround(v / 1.27f));
                out = buf; return true;
            default: break;
        }
        if (index < kNumParams && param(index).kind == mpc::Param::Kind::Float)
        {
            std::snprintf(buf, sizeof buf, "%d", iv);
            out = buf; return true;
        }
        return false;
    }

    // ----- preset slots (the pedal's preset toggle): saved with the project ------------------------------------
    void saveExtraState(std::vector<uint8_t>& out) override
    {
        std::lock_guard<std::mutex> lk(slotMutex_);
        out.clear();
        const uint32_t magic = 0x4F485331;   // "OHS1"
        auto put = [&](const void* p, size_t n) { const uint8_t* b = (const uint8_t*)p; out.insert(out.end(), b, b + n); };
        put(&magic, 4);
        const uint32_t np = kNumParams;
        put(&np, 4);
        for (const Slot* s : { &slots_[0], &slots_[1], &live_ })
        {
            const uint8_t valid = s->valid ? 1 : 0;
            put(&valid, 1);
            put(s->v, sizeof(float) * kNumParams);
        }
    }

    void loadExtraState(const uint8_t* data, size_t size) override
    {
        std::lock_guard<std::mutex> lk(slotMutex_);
        uint32_t magic = 0, np = 0;
        if (data == nullptr || size < 8) return;
        std::memcpy(&magic, data, 4); std::memcpy(&np, data + 4, 4);
        // 0.2.0 appended the BENT parameters: a state from 0.1.x holds fewer; the slots' missing values are the
        // parameters' defaults (Bend down, every bend at 0).
        if (magic != 0x4F485331 || np == 0 || np > (uint32_t)kNumParams) return;
        const size_t need = 8 + 3 * (1 + sizeof(float) * (size_t)np);
        if (size < need) return;
        size_t pos = 8;
        for (Slot* s : { &slots_[0], &slots_[1], &live_ })
        {
            s->valid = data[pos] != 0; pos += 1;
            for (int i = (int)np; i < kNumParams; ++i) s->v[i] = param(i).toNormalised(param(i).def);
            std::memcpy(s->v, data + pos, sizeof(float) * np); pos += sizeof(float) * np;
        }
        lastPreset_ = -1;   // the restored Preset parameter is taken as is, without recalling a slot
        quietUntilMs_.store(nowMs() + kQuietMs, std::memory_order_relaxed);   // a project is loading: no host calls
    }

private:
    static constexpr int kReportPerBlock = 8;    // host calls a block, at most
    static constexpr int64_t kQuietMs = 2000;    // no host calls this long after open / a state load

    static int64_t nowMs()
    {
        return std::chrono::duration_cast<std::chrono::milliseconds>(
                   std::chrono::steady_clock::now().time_since_epoch()).count();
    }

    // Audio thread: the reset the host asked for (resume, state load).
    void resetNow()
    {
        engine_.reset();
        ramper_.reset();
        prevEngaged_ = getBool(kEngage);
        tapSec_ = 0.0; tapArmed_ = false; lastTapSample_ = -1; clearArmed_ = false;
    }

    // Audio thread: tell the host about parameters the plugin moved itself (CCs, LEDs, buttons, preset toggle).
    void reportToHost()
    {
        if (nowMs() < quietUntilMs_.load(std::memory_order_relaxed)) return;
        for (int k = 0, sent = 0; k < kNumParams && sent < kReportPerBlock; ++k)
        {
            const int i = reportPos_;
            reportPos_ = (reportPos_ + 1) % kNumParams;
            if (notify_[i].exchange(false, std::memory_order_acq_rel)) { notifyHostParameterChanged(i); ++sent; }
        }
    }

    struct Slot { bool valid = false; float v[kNumParams] = {}; };

    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo i;
        i.name = "Old Habits";
        i.vendor = "GreasyCratez";
        i.uniqueId = MPC_FOURCC('O', 'H', 'b', 't');   // == "uid" in plugin.json
        i.version = 2040;
        i.isInstrument = false;
        i.numInputs = 2;
        i.numOutputs = 2;
        i.sendsMidi = kHostMidi;   // the pedal's CCs, for desktop hosts that pass plugin MIDI on (off on the MPC)
        i.wantsMidi = kHostMidi;   // and the same CCs in
        i.tailSamples = 0;     // trails and infinite repeats ring on
        return i;
    }

    std::string modifyText(float v) const
    {
        char buf[40];
        const float m = habit::bipolar(v);
        const int bank = getInt(kModBank), num = std::clamp(getInt(kModNum), 0, 2);
        const int pct = (int)std::lround(std::fabs(m) * 100.0f);
        if (bank == 1) { std::snprintf(buf, sizeof buf, "Off (%d)", (int)std::lround(v)); return buf; }
        const int mod = bank == 0 ? habit::kStepSpeed + num : habit::kSmoothSpeed + num;
        switch (mod)
        {
            case habit::kStepSpeed: case habit::kSmoothSpeed:
            {
                const float sp = mod == habit::kStepSpeed ? habit::stepSpeed(m) : habit::smoothSpeed(m);
                if (sp == 1.0f) return "Neutral";
                if (std::fabs(sp) < 0.02f) return "Stopped";
                std::snprintf(buf, sizeof buf, "%s %.2gx", sp < 0 ? "Rev" : "Fwd", (double)std::fabs(sp));
                return buf;
            }
            case habit::kStability:
                if (pct < 1) return "Neutral";
                std::snprintf(buf, sizeof buf, m < 0 ? "Clean %d%%" : "Noisy %d%%", pct); return buf;
            case habit::kTrimmer:
            {
                static const char* fr[7] = { "", "3/4", "1/2", "3/8", "1/4", "1/8", "1/16" };
                const int i = habit::stepIndex(m, 6);
                if (i == 0) return "Neutral";
                std::snprintf(buf, sizeof buf, m < 0 ? "Keep %s" : "Last %s", fr[i]); return buf;
            }
            case habit::kFilter:
            {
                if (pct < 2) return "Neutral";
                const float am = std::fabs(m);
                const float fc = m < 0 ? 18000.0f * std::pow(2.0f, -6.3f * am) : 30.0f * std::pow(2.0f, 7.4f * am);
                if (fc >= 1000.0f) std::snprintf(buf, sizeof buf, "%s %.1fk", m < 0 ? "LP" : "HP", (double)fc * 0.001);
                else std::snprintf(buf, sizeof buf, "%s %.0f", m < 0 ? "LP" : "HP", (double)fc);
                return buf;
            }
            case habit::kDropper:
                if (pct < 3) return "Neutral";
                std::snprintf(buf, sizeof buf, m < 0 ? "Random %d%%" : "Pattern %d%%", pct); return buf;
            default: break;
        }
        return "";
    }

    // Parameters a preset slot stores: everything that shapes the sound, the dips and the hidden options; not the
    // footswitch states, the toggle itself, momentary buttons, expression, the MIDI channel or the LEDs.
    static bool inPreset(int i)
    {
        return i != kEngage && i != kLoop && i != kScanHold && i != kTap && i != kClear && i != kPreset &&
               i != kExpression && i != kMidiCh && i != kSaveL && i != kSaveR && i != kTapLed && i != kPresetLed &&
               i != kBypassLed;
    }

    // ----- CCs ---------------------------------------------------------------------------------------------------
    int ccValue(int i) const
    {
        const float v = get(i);
        switch (i)
        {
            case kModNum: case kModBank: case kMode: return triToCC(std::clamp((int)v, 0, 2));
            default: break;
        }
        if (param(i).kind == mpc::Param::Kind::Float) return std::clamp((int)std::lround(v), 0, 127);
        return v >= 0.5f ? 127 : 0;   // switches: off = 0, on = "1 or >"
    }

    void sendCC(int i, int value)
    {
        if (!kHostMidi) return;
        const int ch = std::clamp(getInt(kMidiCh), 1, 16) - 1;
        sendMidi(mpc::MidiEvent::cc(ch, kCC[i], value, 0));
    }

    void sendChangedCCs()
    {
        if (!kHostMidi) return;
        for (int i = 0; i < kNumParams; ++i)
        {
            if (kCC[i] < 0 || i == kTap) continue;
            const int v = ccValue(i);
            if (v == lastSent_[i]) continue;
            const bool first = lastSent_[i] < 0;
            lastSent_[i] = v;
            if (i == kClear && v == 0) continue;   // clear: "send any value" on press only
            if (!first) sendCC(i, v);              // nothing on load; only real changes go to the pedal
        }
    }

    void handleMidiIn(const mpc::ProcessContext& ctx)
    {
        const int ch = std::clamp(getInt(kMidiCh), 1, 16) - 1;
        for (int e = 0; e < ctx.numMidiEvents; ++e)
        {
            const mpc::MidiEvent& m = ctx.midi[e];
            if ((m.data[0] & 0xF0) != 0xB0 || (m.data[0] & 0x0F) != ch) continue;
            const int cc = m.data[1], v = m.data[2];
            if (cc == 93) { setNormalised(kTap, 1.0f); notify_[kTap].store(true); continue; }
            if (cc == 26) { setNormalised(kClear, 1.0f); notify_[kClear].store(true); continue; }
            for (int i = 0; i < kNumParams; ++i)
            {
                if (kCC[i] != cc) continue;
                float plain;
                switch (i)
                {
                    case kModNum: case kModBank: case kMode: plain = (float)triFromCC(v); break;
                    default: plain = param(i).kind == mpc::Param::Kind::Float ? (float)v : (v >= 1 ? 1.0f : 0.0f); break;
                }
                set(i, plain);
                lastSent_[i] = ccValue(i);   // do not echo it back
                notify_[i].store(true);
            }
        }
    }

    // ----- worker thread ---------------------------------------------------------------------------------------
    void workerLoop()
    {
#if defined(__linux__)
        setpriority(PRIO_PROCESS, (id_t)syscall(SYS_gettid), 10);
#endif
        std::unique_lock<std::mutex> lk(wakeMutex_);
        while (!stop_.load())
        {
            wake_.wait_for(lk, std::chrono::milliseconds(33), [this] { return stop_.load(); });
            if (stop_.load()) break;
            workerTick();
        }
    }

    // Worker: set a parameter and have the audio thread tell the host (never call the host from this thread).
    void announce(int i, float plain)
    {
        set(i, plain);
        notify_[i].store(true, std::memory_order_release);
    }

    void workerTick()
    {
        // momentary buttons: let the audio thread see the press (a few blocks), then release
        if (getBool(kTap)) { if (++tapHold_ >= 2) { tapHold_ = 0; announce(kTap, 0.0f); } }
        else tapHold_ = 0;
        if (getBool(kClear)) { if (++clearHold_ >= 2) { clearHold_ = 0; announce(kClear, 0.0f); } }
        else clearHold_ = 0;

        {
            std::lock_guard<std::mutex> lk(slotMutex_);
            for (int k = 0; k < 2; ++k)
            {
                const int p = k == 0 ? kSaveL : kSaveR;
                if (!getBool(p)) continue;
                Slot& s = slots_[k];
                for (int i = 0; i < kNumParams; ++i) s.v[i] = getNormalised(i);
                s.valid = true;
                announce(p, 0.0f);
                flash_.store(true);
            }
            // the preset toggle: Left / Live / Right
            const int pr = getInt(kPreset);
            if (lastPreset_ < 0) lastPreset_ = pr;
            if (pr != lastPreset_)
            {
                if (lastPreset_ == 1)   // leaving Live: remember the live settings
                {
                    for (int i = 0; i < kNumParams; ++i) live_.v[i] = getNormalised(i);
                    live_.valid = true;
                }
                const Slot* src = pr == 1 ? &live_ : &slots_[pr == 0 ? 0 : 1];
                if (src->valid)
                    for (int i = 0; i < kNumParams; ++i)
                        if (inPreset(i) && getNormalised(i) != src->v[i]) { setNormalised(i, src->v[i]); notify_[i].store(true); }
                lastPreset_ = pr;
            }
        }

        // LEDs
        if (flash_.exchange(false)) flashTicks_ = 12;
        int pl = getInt(kPreset) == 0 ? 1 : (getInt(kPreset) == 2 ? 2 : 0);
        if (flashTicks_ > 0) { --flashTicks_; pl = (flashTicks_ / 3) % 2 ? 3 : 0; }
        const int tl = tapLed_.load(std::memory_order_relaxed), bl = bypassLed_.load(std::memory_order_relaxed);
        if (getInt(kTapLed) != tl) announce(kTapLed, (float)tl);
        if (getInt(kPresetLed) != pl) announce(kPresetLed, (float)pl);
        if (getInt(kBypassLed) != bl) announce(kBypassLed, (float)bl);
    }

    // ----- factory programs (most from the pedal manual's idea pages) ---------------------------------------------
    void addPrograms()
    {
        std::vector<float> def((size_t)numParams());
        for (int i = 0; i < numParams(); ++i) def[(size_t)i] = param(i).def;
        struct KV { int p; float v; };
        auto prog = [&](const char* name, std::initializer_list<KV> kv) {
            std::vector<float> v = def;
            for (const KV& x : kv) v[(size_t)x.p] = x.v;
            addProgram(name, v);
        };
        const float BankA = 0, BankB = 2, ModeIn = 0, ModeOut = 1, ModeFeed = 2;
        prog("Init", {});
        prog("Plain Echo", { { kSize, 45 }, { kRepeats, 55 } });
        prog("Long Memory", { { kSize, 100 }, { kRepeats, 70 }, { kLevel, 85 } });
        prog("Wandering", { { kScan, 60 }, { kRepeats, 45 } });
        prog("Pre-Delay", { { kDipManual, 1 }, { kScan, 30 }, { kSize, 40 }, { kRepeats, 50 } });
        prog("Twin Taps", { { kSpread, 28 }, { kSize, 42 }, { kRepeats, 60 } });
        prog("Two Places", { { kSpread, 112 }, { kSize, 50 }, { kRepeats, 45 } });
        prog("Tumbling Pitch", { { kModBank, BankB }, { kModNum, 0 }, { kModify, 92 }, { kMode, ModeIn }, { kRepeats, 72 } });
        prog("Thinning Out", { { kModBank, BankB }, { kModNum, 1 }, { kModify, 104 }, { kMode, ModeIn }, { kRepeats, 75 } });
        prog("Old Tape", { { kModBank, BankA }, { kModNum, 1 }, { kModify, 100 }, { kMode, ModeIn }, { kRepeats, 70 }, { kLevel, 65 } });
        prog("Sliced", { { kModBank, BankA }, { kModNum, 2 }, { kModify, 18 }, { kMode, ModeOut }, { kSize, 55 }, { kRepeats, 60 } });
        prog("Crumble", { { kModBank, BankB }, { kModNum, 2 }, { kModify, 28 }, { kMode, ModeIn }, { kRepeats, 75 } });
        prog("Backwards", { { kModBank, BankA }, { kModNum, 0 }, { kModify, 38 }, { kMode, ModeOut }, { kSize, 50 }, { kRepeats, 50 } });
        prog("Drone Wash", { { kMode, ModeFeed }, { kRepeats, 110 }, { kSize, 30 }, { kLevel, 70 } });
        prog("Multi-Tap Maker", { { kMode, ModeFeed }, { kSpread, 30 }, { kRepeats, 85 }, { kSize, 45 }, { kLevel, 44 } });
        prog("Song Collector", { { kDipCollect, 1 }, { kSize, 50 }, { kRepeats, 60 } });
        prog("Square Size", { { kDipSize, 1 }, { kDipBounce, 1 }, { kDipShape, 1 }, { kSize, 70 }, { kRampSpeed, 30 }, { kRepeats, 60 } });
        prog("Random Size", { { kDipSize, 1 }, { kDipBounce, 1 }, { kDipRandom, 1 }, { kSize, 60 }, { kRampSpeed, 40 } });
        prog("Aging Tape", { { kModBank, BankA }, { kModNum, 1 }, { kModify, 127 }, { kDipModify, 1 }, { kDipBounce, 1 },
                             { kDipRandom, 1 }, { kDipSweep, 1 }, { kRampSpeed, 30 }, { kRepeats, 65 }, { kLevel, 62 } });
        // BENT (0.2.0): appended after the stock programs so their numbers never move
        const float Ram12 = 1, Ram8 = 2;
        prog("Bent: 16-Second Grit", { { kBend, 1 }, { kBRam, Ram12 }, { kBRot, 50 }, { kBSplice, 40 }, { kSize, 70 }, { kRepeats, 80 }, { kScan, 45 } });
        prog("Bent: Stuck Bits", { { kBend, 1 }, { kBStick, 90 }, { kBRam, Ram8 }, { kSpread, 30 }, { kSize, 50 }, { kRepeats, 70 }, { kLevel, 62 } });
        prog("Bent: Address Shuffle", { { kBend, 1 }, { kBXor, 100 }, { kSize, 60 }, { kRepeats, 75 } });
        prog("Bent: Haunted Memory", { { kBend, 1 }, { kBGhost, 100 }, { kBRot, 70 }, { kScan, 70 }, { kSpread, 60 }, { kRepeats, 55 } });
        prog("Bent: Leaky Loop", { { kBend, 1 }, { kBLeak, 90 }, { kBSplice, 70 }, { kSize, 80 }, { kRepeats, 110 } });
    }

    habit::Engine engine_;
    habit::Ramper ramper_;
    double fs_ = 48000.0;
    bool prevEngaged_ = true;
    // tap tempo, clear (audio thread)
    int64_t sampleCount_ = 0, lastTapSample_ = -1;
    double tapSec_ = 0.0;
    float tapKnob_ = 0.0f;
    bool tapArmed_ = false, clearArmed_ = false;
    std::atomic<float> sizeSecShown_{ 0.6f };
    // CCs (audio thread)
    int lastSent_[kNumParams];
    // host reports: raised by the worker or the MIDI input, sent by the audio thread (reportToHost)
    std::atomic<bool> notify_[kNumParams];
    int reportPos_ = 0;
    std::atomic<int64_t> quietUntilMs_{ nowMs() + kQuietMs };
    // prepare() / reset() notes from the host's UI thread
    std::atomic<double> pendingRate_{ 48000.0 };
    std::atomic<bool> prepareRequest_{ false }, resetRequest_{ false };
    // worker
    std::thread worker_;
    std::mutex wakeMutex_, slotMutex_;
    std::condition_variable wake_;
    std::atomic<bool> stop_{ false }, flash_{ false };
    std::atomic<int> tapLed_{ 0 }, bypassLed_{ 0 };
    int tapHold_ = 0, clearHold_ = 0, flashTicks_ = 0;
    int lastPreset_ = -1;
    Slot slots_[2], live_;
};

// Entry: GC_PLUGIN_ENTRY's (gc_preset_report.h), plus the worker thread: started here, once the plugin object is
// completely built, and stopped on effClose before the object is deleted.
namespace {
VstIntPtr oldHabitsDispatcher(AEffect* e, VstInt32 opcode, VstInt32 index, VstIntPtr value, void* ptr, float opt)
{
    if (opcode == effClose && e != nullptr && e->object != nullptr)
        static_cast<OldHabits*>(static_cast<mpc::Plugin*>(e->object))->stopWorker();
    return gc::PresetReporting<OldHabits>::dispatcher(e, opcode, index, value, ptr, opt);
}
}  // namespace

extern "C" MPC_EXPORT AEffect* VSTPluginMain(audioMasterCallback host)
{
    AEffect* e = gc::PresetReporting<OldHabits>::create(host);
    if (e == nullptr) return nullptr;
    e->dispatcher = &oldHabitsDispatcher;
    if (e->object != nullptr) static_cast<OldHabits*>(static_cast<mpc::Plugin*>(e->object))->startWorker();
    return e;
}
#if defined(__APPLE__)
extern "C" MPC_EXPORT AEffect* main_macho(audioMasterCallback host) { return VSTPluginMain(host); }
#endif
