// HLE of the video interface: the retrace interrupt (50 Hz PAL, 60 Hz for EURGB60/NTSC render modes),
// the pre/post retrace callbacks, VIWaitForRetrace and the frame-buffer handoff to the presenter.
#include "hle_thread.h"
#include "../runtime/log.h"

void guest_call_args(Ctx& c, u32 fn, u32 a0, u32 a1);
void present_frame(u32 xfb);  // Source/gx (stub until the renderer lands)

static u32 s_retrace = 0;
static u32 s_preCb = 0, s_postCb = 0;
static u32 s_nextFb = 0, s_curFb = 0;
static u32 s_tvFormat = 1;  // VI_PAL
static u64 s_period = kTimerClock / 50;
static u64 s_next = 0;
static bool s_black = true;
static const u32 kViQueue = 0xF0000010;  // host-only wait queue id (never a guest address)

// LM360 (0.3.14, KNOWN_ISSUES LM-45): PAL60. The European game paces its frames with an OSAlarm (N/60 s), not by
// counting retraces (LM PC port docs/SETUP.md "50 / 60 Hz", measured there: 29.7 / 29.9 game frames a second at 50 /
// 59.94 Hz), so the retrace rate only changes how its 30 fps frames meet the retraces: at 50 Hz they alternate between
// one and two retraces (uneven pacing on screen), at 59.94 Hz each is two, as the Xbox 360's 60 Hz output. The game
// still sees a PAL console (VIGetTvFormat). lm_env.txt LM_PAL50=1 keeps the 50 Hz retrace.
extern "C" char* getenv(const char* name);  // the KEY=VALUE lines of lm_env.txt (Source/gx/lm_gx_platform.cpp)
static bool pal60() {
    static int s_on = -1;
    if (s_on < 0) {
        const char* e = getenv("LM_PAL50");
        s_on = (e && e[0] == '1') ? 0 : 1;
    }
    return s_on != 0;
}
static u64 period_for(u32 fmt) {
    if (fmt == 1 && !pal60()) return kTimerClock / 50;  // VI_PAL
    return (u64)kTimerClock * 1001 / 60000;              // 59.94 Hz: NTSC, MPAL, EURGB60, and PAL60
}

static void retrace(Ctx& c, u32, u32) {
    s_retrace++;
    if (s_preCb) guest_call_args(c, s_preCb, s_retrace, 0);
    if (s_nextFb != s_curFb) { s_curFb = s_nextFb; }
    present_frame(s_black ? 0 : s_curFb);
    if (s_postCb) guest_call_args(c, s_postCb, s_retrace, 0);
    sched_wakeup(c, kViQueue);
    s_next += s_period;
    const u64 now = time_base();
    if (s_next + s_period < now) s_next = now;  // fell behind (slow frame): do not burst
    irq_post(retrace, 0, 0, s_next);
}

HLE_FUNC(VIInit) {
    (void)c;
    if (s_next) return;
    s_period = period_for(s_tvFormat);
    s_next = time_base() + s_period;
    irq_post(retrace, 0, 0, s_next);
    lm_log("[vi] init, %.2f Hz%s", (double)kTimerClock / (double)s_period, pal60() ? " (PAL60)" : "");
}

// GXRenderModeObj: viTVmode @0 (format << 2 | mode)
HLE_FUNC(VIConfigure) {
    const u32 tv = rd32(c.r[3]);
    lm_log("[vi] VIConfigure(%08X) tv mode %u, lr %08X (%s)", c.r[3], tv, c.lr, sym_name(c.lr));
    const u32 fmt = tv >> 2;
    s_tvFormat = fmt;
    const u64 p = period_for(fmt);
    if (p != s_period) { s_period = p; lm_log("[vi] configure: tv mode %u, %.2f Hz", tv, (double)kTimerClock / (double)p); }
}
HLE_FUNC(VIGetTvFormat) { c.r[3] = s_tvFormat == 5 ? 1 : s_tvFormat; }
HLE_FUNC(VIGetDTVStatus) { c.r[3] = 0; }
HLE_FUNC(VIGetRetraceCount) { c.r[3] = s_retrace; }
HLE_FUNC(VIWaitForRetrace) {
    const u32 start = s_retrace;
    while (s_retrace == start) sched_sleep_on(c, kViQueue);
}
HLE_FUNC(VISetPreRetraceCallback) { const u32 old = s_preCb; s_preCb = c.r[3]; c.r[3] = old; }
HLE_FUNC(VISetPostRetraceCallback) { const u32 old = s_postCb; s_postCb = c.r[3]; c.r[3] = old; }
HLE_FUNC(VISetNextFrameBuffer) { s_nextFb = c.r[3]; }
HLE_FUNC(VIGetNextFrameBuffer) { c.r[3] = s_nextFb; }
HLE_FUNC(VIGetCurrentFrameBuffer) { c.r[3] = s_curFb; }
HLE_FUNC(VISetBlack) { s_black = c.r[3] != 0; }
HLE_FUNC(VIFlush) { (void)c; }
HLE_FUNC(VIGetNextField) { c.r[3] = s_retrace & 1; }
HLE_FUNC(VIGetCurrentLine) { c.r[3] = 0; }
HLE_FUNC(VISetVSyncTimingTest) { (void)c; }

u32 vi_retrace_count() { return s_retrace; }

// LM360 (0.3.14, KNOWN_ISSUES LM-45): the European double-buffered frame end (PAL 80007844, called by
// LMChangeFrameBuffer) copies the frame only when the VI has taken the previous one: r13+224 (804C5700, set by the
// post-retrace callback from r13+220, 804C56FC, the last copied buffer) must equal r13+220; otherwise the frame is
// dropped and the EFB cleared. On the console a retrace always falls between two 30 fps frames. Here the game thread
// waits for the host inside GXCopyDisp (the render thread) and the pacing alarm counts from its own expiry, so two
// frames can end with no retrace callback between them and one is thrown away (the LM PC port measured about one in
// six, docs/PAL_PARITY.md "Frame presentation"). The port shows every display copy itself (the XFB in guest memory
// is never scanned out), so the previous buffer is reported as taken. The [vi] line counts the frame ends that came
// with no retrace since the one before (the case the PC port found dropped).
static u32 s_frameEnds = 0, s_keptFrames = 0, s_lastEndRetrace = 0xFFFFFFFFu;
HLE_FUNC(palfn_80007844) {
    s_frameEnds++;
    if (s_retrace == s_lastEndRetrace) s_keptFrames++;
    s_lastEndRetrace = s_retrace;
    wr32(0x804C5700u, rd32(0x804C56FCu));
    hook_call_original(c, "palfn_80007844");
}
void vi_frame_stats(u32* ends, u32* kept) { *ends = s_frameEnds; *kept = s_keptFrames; }
