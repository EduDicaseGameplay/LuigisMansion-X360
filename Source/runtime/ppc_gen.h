// LM360 (0.3.11): included by the generated lm_code_*.cpp only (Tools/recomp/ppc_recomp.py), after lm_funcs.h.
// Each generated function starts with LM_MEMBASE, which keeps the guest memory base in a local; the accesses below
// use it (ppc_ctx.h, rd32_m and the rest). The runtime and HLE keep the plain rd32/wr32 on g_mem.
// The _s forms (no hardware-register check) are written by the generator for r1/r13 + offset only.
#pragma once
#include "ppc_ctx.h"

#define LM_MEMBASE u8* const lm_m = g_mem; (void)lm_m

#define rd32(a) rd32_m(lm_m, (a))
#define rd16(a) rd16_m(lm_m, (a))
#define rd8(a) rd8_m(lm_m, (a))
#define wr32(a, v) wr32_m(lm_m, (a), (v))
#define wr16(a, v) wr16_m(lm_m, (a), (v))
#define wr8(a, v) wr8_m(lm_m, (a), (v))
#define rdf32(a) rdf32_m(lm_m, (a))
#define rdf64(a) rdf64_m(lm_m, (a))
#define wrf32(a, v) wrf32_m(lm_m, (a), (v))
#define wrf64(a, v) wrf64_m(lm_m, (a), (v))

#define rd32_s(a) rd32_sm(lm_m, (a))
#define rd16_s(a) rd16_sm(lm_m, (a))
#define rd8_s(a) rd8_sm(lm_m, (a))
#define wr32_s(a, v) wr32_sm(lm_m, (a), (v))
#define wr16_s(a, v) wr16_sm(lm_m, (a), (v))
#define wr8_s(a, v) wr8_sm(lm_m, (a), (v))
#define rdf32_s(a) rdf32_sm(lm_m, (a))
#define rdf64_s(a) rdf64_sm(lm_m, (a))
#define wrf32_s(a, v) wrf32_sm(lm_m, (a), (v))
#define wrf64_s(a, v) wrf64_sm(lm_m, (a), (v))
