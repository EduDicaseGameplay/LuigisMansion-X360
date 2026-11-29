// Frame presentation. Until the GX renderer (sms_gx FIFO core + Xenos back end, see
// Documentation/ARCHITECTURE.md) is integrated, only frames are counted and logged.
#include "../runtime/runtime.h"
#include "../runtime/log.h"

static u32 s_frames = 0;
u64 wgpipe_bytes();
u32 lm_gx_frame_count();
u32 lm_copydisp_count();  // lm_gx_glue.cpp: display copies seen by the GX core
void vi_frame_stats(u32* ends, u32* kept);  // hle_vi.cpp (LM360 0.3.14): European frame ends, frames kept

void present_frame(u32 xfb) {
    s_frames++;
    if ((s_frames % 250) == 0) {
        u32 ends = 0, kept = 0;
        vi_frame_stats(&ends, &kept);
        lm_log("[vi] %u retraces, xfb %08X, %u KiB through the write-gather pipe, %u display copies (core), %u GXCopyDisp calls; %u frame ends, %u with no retrace since the last (kept)", s_frames, xfb,
               (u32)(wgpipe_bytes() >> 10), lm_gx_frame_count(), lm_copydisp_count(), ends, kept);
    }
}
