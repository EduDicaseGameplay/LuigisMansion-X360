// LM360 (0.3.15): languages. The language menu shown before the game starts, and the pack's main.dol texts.
// A pack is game:\lang\<code>\ (Tools/lm_language.py makes lang\pt from the user's own North American disc and the
// Brazilian Portuguese translation): files\ (European files rebuilt with the translated text, read in place of
// the disc's by hle_dvd.cpp), pack.txt (their list) and dol.txt (texts of main.dol, patched here after it loads).
// The pack takes the game's English slot: with it the game runs in English, which now reads in Portuguese.
//
// The menu is adapted from the Super Mario Sunshine 360 port's xenon/platform/xe_language.cpp (Eduardo's own code,
// MIT): the console's message box (XShowMessageBoxUI), on the boot thread before the game's renderer exists, with a
// Direct3D device of its own that keeps the screen black under it and is released before the GX core makes its own.
// game:\lm_env.txt LM_LANGUAGE=pt (or en) skips the menu; LM_LANGUAGE=ask (or none) shows it when a pack exists.
#include "../runtime/runtime.h"
#include "../runtime/log.h"
#include <stdio.h>
#include <string.h>

extern "C" char* getenv(const char* name);  // the KEY=VALUE lines of lm_env.txt (Source/gx/lm_gx_platform.cpp)

const char* g_lmLang = 0;  // the pack in use ("pt"), or 0: the disc's own text

namespace {

struct Choice {
    char code[16];
    WCHAR name[40];
};
struct Known {
    const char* code;
    const WCHAR* name;
};
const Known kKnown[] = {
    {"en", L"English"},
    {"pt", L"Portugues (Brasil)"},  // no accent: the XDK compiler reads the source as ANSI (the console showed garbage)
};
const int kMaxChoices = 8;

bool has_pack(const char* code) {
    char path[MAX_PATH];
    _snprintf(path, sizeof path, "game:\\lang\\%s\\pack.txt", code);
    path[sizeof path - 1] = 0;
    return GetFileAttributesA(path) != (DWORD)-1;
}

int installed(Choice* list) {
    int n = 0;
    for (int i = 0; i < (int)(sizeof kKnown / sizeof kKnown[0]) && n < kMaxChoices; i++) {
        if (i > 0 && !has_pack(kKnown[i].code)) continue;
        Choice& c = list[n++];
        _snprintf(c.code, sizeof c.code, "%s", kKnown[i].code);
        c.code[sizeof c.code - 1] = 0;
        wcsncpy(c.name, kKnown[i].name, 39);
        c.name[39] = 0;
    }
    return n;
}

void black(IDirect3DDevice9* dev) {
    dev->Clear(0, NULL, D3DCLEAR_TARGET, D3DCOLOR_XRGB(0, 0, 0), 1.0f, 0);
    dev->Present(NULL, NULL, NULL, NULL);
}

bool any_held() {
    for (DWORD i = 0; i < XUSER_MAX_COUNT; i++) {
        XINPUT_STATE st;
        if (XInputGetState(i, &st) != ERROR_SUCCESS) continue;
        const XINPUT_GAMEPAD& g = st.Gamepad;
        if (g.wButtons || g.bLeftTrigger > 30 || g.bRightTrigger > 30) return true;
    }
    return false;
}

// Until every controller's buttons have been up for a moment: the A that started the game from the dashboard would
// otherwise be taken by the box as soon as it opens.
void wait_released(IDirect3DDevice9* dev) {
    int up = 0;
    for (int frames = 0; frames < 300 && up < 15; frames++) {
        up = any_held() ? 0 : up + 1;
        black(dev);
    }
}

// One message box, the screen kept black under it; the button pressed, or -1 (B, or no box). Right after the
// dashboard starts the title the system may close a box at once, as cancelled: a cancel quicker than anyone presses
// B opens it again (Sunshine port, console).
int ask(IDirect3DDevice9* dev, const WCHAR* text, const WCHAR** buttons, int count) {
    for (int attempt = 1; attempt <= 5; attempt++) {
        wait_released(dev);
        MESSAGEBOX_RESULT result;
        XOVERLAPPED ov;
        DWORD r = ERROR_ACCESS_DENIED;
        for (int tries = 0; tries < 300; tries++) {  // the system's interface may not be ready at once
            memset(&ov, 0, sizeof ov);
            memset(&result, 0, sizeof result);
            r = XShowMessageBoxUI(XUSER_INDEX_ANY, L"Luigi's Mansion", text, count, buttons, 0, XMB_NOICON, &result, &ov);
            if (r == ERROR_IO_PENDING) break;
            black(dev);
        }
        if (r != ERROR_IO_PENDING) {
            lm_log("[lang] XShowMessageBoxUI failed (%lu)", r);
            return -1;
        }
        const DWORD opened = GetTickCount();
        while (!XHasOverlappedIoCompleted(&ov)) black(dev);
        const DWORD done = XGetOverlappedResult(&ov, NULL, TRUE), ms = GetTickCount() - opened;
        lm_log("[lang] attempt %d: box closed after %lu ms (%lu), button %lu", attempt, ms, done, result.dwButtonPressed);
        if (done == ERROR_SUCCESS) return (int)result.dwButtonPressed;
        if (done != ERROR_CANCELLED || ms >= 1500) return -1;  // B
        for (int frames = 0; frames < 60; frames++) black(dev);
    }
    return -1;
}

const char* pick_from_menu(Choice* list, int n) {
    IDirect3D9* d3d = Direct3DCreate9(D3D_SDK_VERSION);
    D3DPRESENT_PARAMETERS pp;
    memset(&pp, 0, sizeof pp);
    pp.BackBufferWidth = 1280;
    pp.BackBufferHeight = 720;
    pp.BackBufferFormat = D3DFMT_A8R8G8B8;
    pp.BackBufferCount = 1;
    pp.EnableAutoDepthStencil = FALSE;
    pp.SwapEffect = D3DSWAPEFFECT_DISCARD;
    pp.PresentationInterval = D3DPRESENT_INTERVAL_ONE;
    IDirect3DDevice9* dev = NULL;
    if (!d3d || FAILED(d3d->CreateDevice(0, D3DDEVTYPE_HAL, NULL, D3DCREATE_HARDWARE_VERTEXPROCESSING, &pp, &dev))) {
        lm_log("[lang] no Direct3D device for the menu");
        if (d3d) d3d->Release();
        return 0;
    }
    for (int frames = 0; frames < 120; frames++) black(dev);  // the dashboard hands the screen over first
    const WCHAR* buttons[XMB_MAXBUTTONS];
    const int count = n < XMB_MAXBUTTONS ? n : XMB_MAXBUTTONS;
    for (int i = 0; i < count; i++) buttons[i] = list[i].name;
    const int b = ask(dev, L"Escolha o idioma / Choose your language", buttons, count);
    dev->Release();
    d3d->Release();
    return b >= 0 ? list[b].code : 0;
}

}  // namespace

// The language for this run: a pack's code, or 0 for the disc's own text.
void lm_language_choose() {
    static Choice list[kMaxChoices];
    const int n = installed(list);
    const char* env = getenv("LM_LANGUAGE");
    const char* chosen = 0;
    if (env && env[0] && _stricmp(env, "ask") != 0) {
        chosen = env;
        lm_log("[lang] LM_LANGUAGE=%s (lm_env.txt)", env);
    } else if (n >= 2) {
        chosen = pick_from_menu(list, n);
    }
    if (chosen && _stricmp(chosen, "en") != 0 && has_pack(chosen)) {
        static char code[16];
        _snprintf(code, sizeof code, "%s", chosen);
        code[sizeof code - 1] = 0;
        g_lmLang = code;
    } else if (chosen && _stricmp(chosen, "en") != 0) {
        lm_log("[lang] no pack at game:\\lang\\%s (pack.txt): the disc's text", chosen);
    }
    lm_log("[lang] %s (%d installed)", g_lmLang ? g_lmLang : "disc text (en)", n);
}

// The pack's texts of main.dol (dol.txt: <address> <original hex> <new hex>), each only where the original is.
void lm_language_patch_dol() {
    if (!g_lmLang) return;
    char path[MAX_PATH];
    _snprintf(path, sizeof path, "game:\\lang\\%s\\dol.txt", g_lmLang);
    path[sizeof path - 1] = 0;
    FILE* f = fopen(path, "rb");
    if (!f) {
        lm_log("[lang] %s missing: main.dol texts unchanged", path);
        return;
    }
    static char line[2048];
    u8 oldb[512], newb[512];
    int done = 0, skipped = 0;
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#' || line[0] < ' ') continue;
        unsigned addr = 0;
        char oh[1100], nh[1100];
        if (sscanf(line, "%x %1099s %1099s", &addr, oh, nh) != 3) continue;
        const int n = (int)strlen(oh) / 2;
        if (n <= 0 || n > 512 || (int)strlen(nh) != n * 2) { skipped++; continue; }
        for (int i = 0; i < n; i++) {
            unsigned a, b;
            sscanf(oh + i * 2, "%2x", &a);
            sscanf(nh + i * 2, "%2x", &b);
            oldb[i] = (u8)a;
            newb[i] = (u8)b;
        }
        bool same = addr >= 0x80000000u && addr + n <= 0x81800000u;
        for (int i = 0; same && i < n; i++) same = rd8(addr + i) == oldb[i];
        if (!same) { skipped++; continue; }
        for (int i = 0; i < n; i++) wr8(addr + i, newb[i]);
        done++;
    }
    fclose(f);
    lm_log("[lang] main.dol: %d texts replaced, %d not found", done, skipped);
}
