// Force restore failures in a test-owned forwarding device, then read the real
// D3D8 back buffer. No desktop activation, game process or user input.
#include "../setup/localization/WindowInput.h"
#include <cstdio>
#include <tuple>
#include <cstring>

using namespace AradPixelPresentation;
namespace
{
void* slots[SetPixelShaderConstant + 1] = {};
struct Probe
{
    void** table = slots;
    IUnknown* real;
    IUnknown* mainTarget;
    size_t failSlot;
    HRESULT error;
    unsigned remaining;
    unsigned attempts = 0;
    bool restoring = false;
    bool lost = false;
    unsigned callsAfterLoss = 0;
    bool canResume = false;
    unsigned retired = 0;
};

template <size_t slot, typename... Args>
static HRESULT WINAPI Forward(Probe* p, Args... args)
{
    if constexpr (slot == SetRenderTarget)
        if (std::get<0>(std::tie(args...)) == p->mainTarget) p->restoring = true;
    if constexpr (slot == TestCooperativeLevel)
    {
        if (p->lost && !p->canResume) return p->error;
        p->lost = false;
    }
    if constexpr (slot == DeleteStateBlock) ++p->retired;
    else if (p->lost) ++p->callsAfterLoss;
    if ((p->restoring || slot == BeginScene) && p->failSlot == slot)
    {
        ++p->attempts;
        if (p->remaining)
        {
            --p->remaining;
            p->lost = DeviceUnavailable(p->error);
            return p->error;
        }
    }
    return Call<slot>(p->real, args...);
}

static void Configure()
{
    using U = IUnknown*;
    using D = DWORD;
#define ROUTE(slot, ...) slots[slot] = reinterpret_cast<void*>(&Forward<slot, __VA_ARGS__>)
    slots[TestCooperativeLevel] = reinterpret_cast<void*>(&Forward<TestCooperativeLevel>);
    slots[BeginScene] = reinterpret_cast<void*>(&Forward<BeginScene>);
    slots[EndScene] = reinterpret_cast<void*>(&Forward<EndScene>);
    ROUTE(CreateAdditionalSwapChain, SwapChainParameters*, U*);
    ROUTE(GetBackBuffer, UINT, D3DBACKBUFFER_TYPE, U*);
    ROUTE(CreateTexture, UINT, UINT, UINT, D, D3DFORMAT, D3DPOOL, U*);
    ROUTE(CopyRects, U, const RECT*, UINT, U, const POINT*);
    ROUTE(SetRenderTarget, U, U);
    ROUTE(GetRenderTarget, U*);
    ROUTE(GetDepthStencilSurface, U*);
    ROUTE(SetViewport, const D3DVIEWPORT9*);
    ROUTE(GetViewport, D3DVIEWPORT9*);
    ROUTE(SetRenderState, D3DRENDERSTATETYPE, D);
    ROUTE(ApplyStateBlock, D);
    ROUTE(DeleteStateBlock, D);
    ROUTE(CreateStateBlock, D3DSTATEBLOCKTYPE, D*);
    ROUTE(SetTexture, D, U);
    ROUTE(SetTextureStageState, D, D, D);
    ROUTE(DrawPrimitiveUP, D3DPRIMITIVETYPE, UINT, const void*, UINT);
    ROUTE(SetVertexShader, D);
    ROUTE(CreatePixelShader, const DWORD*, D*);
    ROUTE(SetPixelShader, D);
    ROUTE(GetPixelShader, D*);
    ROUTE(DeletePixelShader, D);
    ROUTE(SetPixelShaderConstant, D, const void*, D);
#undef ROUTE
}

static bool Marker(IUnknown* device, IUnknown* back)
{
    constexpr DWORD color = 0xff4c91ea;
    if (FAILED(Call<36>(device, 0u, static_cast<const RECT*>(nullptr), DWORD{D3DCLEAR_TARGET},
            color, 1.0f, DWORD{0}))) return false;
    D3DLOCKED_RECT lock = {};
    if (FAILED(Call<9>(back, &lock, static_cast<const RECT*>(nullptr), DWORD{D3DLOCK_READONLY}))) return false;
    bool correct = lock.pBits && lock.Pitch >= 640 * 4 &&
        ((*reinterpret_cast<DWORD*>(static_cast<BYTE*>(lock.pBits) + 120 * lock.Pitch + 125 * 4) ^ color) & 0xffffff) == 0;
    return SUCCEEDED(Call<10>(back)) && correct;
}

static bool Exercise(IUnknown* device, HWND window, size_t slot, HRESULT error, unsigned count, bool sidebar,
    bool immediate = false, Probe* continuous = nullptr)
{
    Surface original, previousDepth, texture0;
    float appConstants[20], after[20]{};
    for (int i = 0; i < 20; ++i) appConstants[i] = (i + 1) / 32.0f;
    if (!FixedFunction() && FAILED(Call<SetPixelShaderConstant>(device, DWORD{0},
            static_cast<const void*>(appConstants), DWORD{5}))) return false;
    D3DVIEWPORT9 vp{4, 6, 604, 456, 0.2f, 0.9f};
    if (FAILED(Call<GetRenderTarget>(device, &original.value)) || !original.value ||
        FAILED(Call<GetDepthStencilSurface>(device, &previousDepth.value)) || !previousDepth.value ||
        FAILED(Call<CreateTexture>(device, 16u, 16u, 1u, DWORD{0}, D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, &texture0.value)) ||
        FAILED(Call<SetTexture>(device, 0u, texture0.value)) ||
        FAILED(Call<SetViewport>(device, &vp))) return false;
    if (FAILED(Call<36>(device, 0u, static_cast<const RECT*>(nullptr), DWORD{D3DCLEAR_TARGET},
            DWORD{0xff100816}, 1.0f, DWORD{0}))) return false;
    Probe local{};
    auto& probe = continuous ? *continuous : local;
    probe = Probe{slots,device,original.value,slot,error,count};
    probe.canResume = immediate;
    HRESULT unavailable = S_OK;
    const RECT canvas{0,0,sidebar ? 332 : 640,480}, size{0,0,sidebar ? 415 : 800,600};
    const bool presented = PresentScaled(&probe, window, canvas, size, sidebar, &unavailable);
    bool sequenceOK = true;
    if (DeviceUnavailable(error))
    {
        sequenceOK = !presented && rendererLost && unavailable == error;
        const PresentationScope frame;
        if (!frame.entered) return false;
        if (immediate && count == 1 && probe.retired != 1) sequenceOK = false;
        if (!immediate)
        {
            for (unsigned i = 0; i < 3; ++i)
                if (!PresentationBlocked(&probe)) sequenceOK = false;
            probe.canResume = true;
        }
        // The device may disappear again on the first resume attempt.
        // A failed resume must keep the original snapshot intact.
        if (probe.remaining && (!PresentationBlocked(&probe) || !rendererLost || probe.retired))
            sequenceOK = false;
        if (PresentationBlocked(&probe) || rendererLost || probe.retired != 1 || probe.callsAfterLoss)
            sequenceOK = false;
    }
    // Query the original device, bypassing the test failure.
    Surface current, currentDepth, currentTexture;
    D3DVIEWPORT9 actual = {};
    const bool targetOK = SUCCEEDED(Call<GetRenderTarget>(device, &current.value)) && current.value == original.value;
    const bool depthOK = SUCCEEDED(Call<GetDepthStencilSurface>(device, &currentDepth.value)) &&
        currentDepth.value == previousDepth.value;
    const bool textureOK = SUCCEEDED(Call<60>(device, 0u, &currentTexture.value)) && currentTexture.value == texture0.value;
    const bool viewportOK = SUCCEEDED(Call<GetViewport>(device, &actual)) && !std::memcmp(&actual, &vp, sizeof(vp));
    const bool markerOK = targetOK && Marker(device, original.value);
    const bool constantsOK = FixedFunction() || (SUCCEEDED(Call<92>(device, DWORD{0},
        static_cast<void*>(after), DWORD{5})) && !std::memcmp(after, appConstants, sizeof(after)));
    bool ok = constantsOK && probe.attempts >= count + 1 && targetOK && depthOK && textureOK && viewportOK && markerOK;
    if (DeviceUnavailable(error))
        ok = sequenceOK && !probe.remaining && targetOK && depthOK && textureOK && viewportOK && markerOK && constantsOK;
    else if (count && LowMemory(error))
        ok = ok && !presented && nativeOnly && !restoreFailed && !game.chain && !chat.chain;
    else ok = ok && presented && !nativeOnly;
    if (!ok) std::printf("FAIL pane=%s slot=%u hr=%08lx count=%u attempts=%u target=%d depth=%d texture=%d viewport=%d nextPixel=%d constants=%d scaled=%d\n",
        sidebar ? "chat" : "game", unsigned(slot), error, count, probe.attempts, targetOK, depthOK, textureOK, viewportOK, markerOK, constantsOK, presented);
    if (continuous)
    {
        // Reuse both the actual device and the same forwarding object.
        // A successful reset between iterations could hide stale state.
        for (bool pane : {sidebar, !sidebar})
        {
            const RECT nextCanvas{0, 0, pane ? 332 : 640, 480};
            const RECT nextSize{0, 0, pane ? 415 : 800, 600};
            if (!ok || !PresentScaled(&probe, window, nextCanvas, nextSize, pane, &unavailable) ||
                unavailable != S_OK || interrupted.state || rendererLost || !Marker(device, original.value))
                return false;
        }
        return probe.retired == 3 && SUCCEEDED(Call<SetTexture>(device, 0u, static_cast<IUnknown*>(nullptr)));
    }
    // Keep the next control independent, including when run on an old build.
    Call<SetRenderTarget>(device, original.value, previousDepth.value);
    Call<SetTexture>(device, 0u, static_cast<IUnknown*>(nullptr));
    ClearDevice(&probe);
    return ok;
}

static bool RunInterruptions(IUnknown* device, HWND window, const SwapChainParameters& initial, bool continuous)
{
    Probe shared{};
    unsigned frames = 0;
    for (unsigned cycle = 0; cycle < (continuous ? 8u : 1u); ++cycle)
    for (bool sidebar : {false, true})
    for (bool immediate : {false, true})
    for (auto slot : {BeginScene, SetRenderTarget, ApplyStateBlock, SetViewport})
    for (auto loss : {lostDevice, needsReset})
    for (unsigned count = 1; count <= (slot == BeginScene ? 1u : 2u); ++count)
    {
        ++frames;
        if (!Exercise(device, window, slot, loss, count, sidebar, immediate, continuous ? &shared : nullptr))
        {
            std::puts("Aborted before resetting a device with an incomplete restore.");
            return false;
        }
        if (continuous) continue;
        auto reset = initial;
        if (FAILED(Call<Reset>(device, &reset))) return false;
        device->AddRef();
        const auto refs = device->Release();
        if (refs != 1 || IsWindowVisible(window))
        {
            std::printf("Interrupted frame %u still holds %lu device refs\n", frames, refs);
            return false;
        }
    }
    if (!continuous)
    {
        std::printf("%u interrupted frames, 0 incomplete recoveries\n", frames);
        return frames == 56;
    }
    ClearDevice(&shared);
    device->AddRef();
    const auto refs = device->Release();
    std::printf("Without reset: %u interrupted frames, %u follow-up presents, refs stable at %lu\n",
        frames, 2 * frames, refs);
    return refs == 1 && frames == 448 && !IsWindowVisible(window);
}

// Keep a real device healthy and simulate an unavailable device at a specific
// point during restore. No real calls past the synthetic loss are permitted.
static bool Interrupted(IUnknown* device, size_t slot, HRESULT error)
{
    Surface color, depth;
    D3DVIEWPORT9 vp = {};
    DWORD token = 0;
    if (FAILED(Call<GetRenderTarget>(device, &color.value)) || !color.value ||
        FAILED(Call<GetDepthStencilSurface>(device, &depth.value)) ||
        FAILED(Call<GetViewport>(device, &vp)) ||
        FAILED(Call<CreateStateBlock>(device, D3DSBT_ALL, &token)) || !token)
        return false;
    FrameCalls calls;
    Probe probe{slots,device,color.value,slot,error,100};
    const HRESULT result = RestoreClientFrame(calls, &probe, color.value, depth.value, token, vp);
    if (FAILED(Call<DeleteStateBlock>(device, token))) return false;
    if (DeviceUnavailable(error))
        return result == error && probe.attempts == 1 && !probe.callsAfterLoss && calls.error == error;
    return result == error && probe.attempts >= 1 && probe.attempts <= 4;
}
}

int main()
{
    Configure();
    HWND window = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, L"STATIC", L"Restore test", WS_POPUP,
        0, 0, 640, 480, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    HMODULE runtime = LoadLibraryW(L"d3d8.dll");
    using Factory = IUnknown* (WINAPI*)(UINT);
    auto create = runtime ? reinterpret_cast<Factory>(GetProcAddress(runtime, "Direct3DCreate8")) : nullptr;
    Surface api, device;
    api.value = create ? create(220) : nullptr;
    if (!window || IsWindowVisible(window) || !api.value) return 2;
    SwapChainParameters initial = {640,480,D3DFMT_X8R8G8B8,1,D3DMULTISAMPLE_NONE,D3DSWAPEFFECT_COPY,
        window,TRUE,TRUE,D3DFMT_D16,1,0,0};
    if (FAILED(Call<15>(api.value, 0u, D3DDEVTYPE_HAL, window, DWORD{0x20}, &initial, &device.value))) return 3;
    unsigned failures=0, cases=0;
    for (bool side : {false,true})
        for (auto slot : {SetRenderTarget,ApplyStateBlock,SetViewport})
            for (auto hr : {E_FAIL,E_OUTOFMEMORY,noVideoMemory})
                for (unsigned count : {0u,1u,2u})
                {
                    ++cases;
                    if (!Exercise(device.value,window,slot,hr,count,side)) ++failures;
                    auto reset = initial;
                    if (FAILED(Call<Reset>(device.value,&reset))) return 4;
                    device.value->AddRef();
                    if (device.value->Release()!=1 || IsWindowVisible(window)) return 5;
                }
    if (!RunInterruptions(device.value, window, initial, false) ||
        !RunInterruptions(device.value, window, initial, true)) return 7;
    for (auto slot : {SetRenderTarget,ApplyStateBlock,SetViewport})
        for (auto error : {lostDevice, needsReset, E_FAIL, E_OUTOFMEMORY, noVideoMemory})
            if (!Interrupted(device.value, slot, error)) return 6;
    std::puts("15 loss and persistent-error cases passed.");
    Release(device.value);
    Release(api.value);
    DestroyWindow(window);
    FreeLibrary(runtime);
    std::printf("%u restore cases, %u failures, refs stable at 1\n",cases,failures);
    return failures ? 1 : 0;
}
