// Reset/final Release can dispatch messages before returning to the caller.
#include "../setup/localization/WindowInput.h"
#include <cstdio>

static unsigned devicePresents;
static unsigned cooperativeChecks;
static bool nestedPresentReturned;
static unsigned renderStateCalls;
static unsigned restoreCalls;
static HRESULT restoreFailure = E_FAIL;
static constexpr auto deviceLost = static_cast<HRESULT>(0x88760868);
static HRESULT WINAPI NativePresent(void* device, const RECT*, const RECT*, HWND, const RGNDATA*)
{
    if (++devicePresents == 1)
        nestedPresentReturned = SUCCEEDED(AradWindowInput::PresentFullFrame(device, nullptr, nullptr, nullptr, nullptr));
    return deviceLost;
}
static HRESULT WINAPI NativeCooperativeLevel(void* device)
{
    if (++cooperativeChecks == 1)
        nestedPresentReturned = SUCCEEDED(AradWindowInput::PresentFullFrame(device, nullptr, nullptr, nullptr, nullptr));
    return deviceLost;
}
static HRESULT WINAPI NativeReset(void* device, AradPixelPresentation::SwapChainParameters*)
{
    AradWindowInput::PresentFullFrame(device, nullptr, nullptr, nullptr, nullptr);
    return deviceLost;
}
static ULONG WINAPI NativeRelease(void* device)
{
    AradWindowInput::PresentFullFrame(device, nullptr, nullptr, nullptr, nullptr);
    return 7;
}

static HRESULT WINAPI RasterViewport(void*, const D3DVIEWPORT9*) { return S_OK; }
static HRESULT WINAPI RasterShader(void*, DWORD) { return S_OK; }
static HRESULT WINAPI RasterState(void*, D3DRENDERSTATETYPE, DWORD)
{
    ++renderStateCalls;
    return E_FAIL;
}
static HRESULT WINAPI RasterStage(void*, DWORD, D3DTEXTURESTAGESTATETYPE, DWORD) { return S_OK; }
static HRESULT WINAPI ApplySavedState(void*, DWORD) { return ++restoreCalls == 1 ? restoreFailure : S_OK; }

static bool VerifyRasterFailure()
{
    using namespace AradPixelPresentation;
    void* methods[GetPixelShader + 1] = {};
    methods[SetViewport] = reinterpret_cast<void*>(&RasterViewport);
    methods[SetVertexShader] = methods[SetPixelShader] = reinterpret_cast<void*>(&RasterShader);
    methods[SetRenderState] = reinterpret_cast<void*>(&RasterState);
    methods[SetTextureStageState] = reinterpret_cast<void*>(&RasterStage);
    void** device = methods;
    FrameCalls calls;
    return !SetRasterState(calls, &device, 1280, 960, D3DFVF_XYZRHW | D3DFVF_TEX1, 0) && renderStateCalls == 1;
}

static bool VerifyRestoreRetry()
{
    using namespace AradPixelPresentation;
    void* methods[ApplyStateBlock + 1] = {};
    methods[ApplyStateBlock] = reinterpret_cast<void*>(&ApplySavedState);
    void** device = methods;
    FrameCalls restore;
    if (RestoreState<ApplyStateBlock>(restore, &device, DWORD{1}) != S_OK || restoreCalls != 2) return false;
    restoreCalls = 0;
    restoreFailure = deviceLost;
    return RestoreState<ApplyStateBlock>(restore, &device, DWORD{1}) == deviceLost && restoreCalls == 1;
}

int main()
{
    void* methods[16] = {};
    methods[2] = reinterpret_cast<void*>(&NativeRelease);
    methods[3] = reinterpret_cast<void*>(&NativeCooperativeLevel);
    methods[14] = reinterpret_cast<void*>(&NativeReset);
    methods[15] = reinterpret_cast<void*>(&NativePresent);
    void** device = methods;
    const auto reset = AradPixelPresentation::ResetDevice(&device, nullptr);
    const auto release = AradPixelPresentation::ReleaseDevice(reinterpret_cast<IUnknown*>(&device));
    const auto transitionPresents = devicePresents;
    const auto present = AradWindowInput::PresentFullFrame(&device, nullptr, nullptr, nullptr, nullptr);
    const bool nativeNestedSuppressed = devicePresents == 1 && nestedPresentReturned;
    if (AradWindowInput::PresentFullFrame(&device, nullptr, nullptr, nullptr, nullptr) != deviceLost ||
        devicePresents != 2) return 1;

    const auto window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"ACT12 presentation reentry test",
        WS_POPUP, 0, 0, 800, 600, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!window) return 2;
#ifndef ARAD_OFFSCREEN
    ShowWindow(window, SW_SHOWNOACTIVATE);
#else
    if (IsWindowVisible(window)) return 5;
#endif
    AradWindowInput::gameWindow = window;
    AradWindowInput::pixelPresentationAvailable = true;
    nestedPresentReturned = false;
#ifdef ARAD_OFFSCREEN
    HRESULT scaled = S_OK;
    {
        const AradPixelPresentation::PresentationScope frame;
        if (!frame.entered || AradPixelPresentation::PresentScaled(&device, window, {0,0,640,480}, {0,0,800,600}, false, &scaled))
            return 6;
    }
    AradPixelPresentation::ClearDevice(&device);
#else
    const auto scaled = AradWindowInput::PresentFullFrame(&device, nullptr, nullptr, nullptr, nullptr);
#endif
    DestroyWindow(window);
    if (!VerifyRasterFailure())
    {
        std::puts("A rejected raster state was treated as a completed frame.");
        return 3;
    }
    if (!VerifyRestoreRetry())
    {
        std::puts("Restoration must retry a transient failure without retrying a lost device.");
        return 4;
    }
    std::printf("presents during reset/release=%u, native reentry suppressed=%d, scaled D3D checks=%u\n",
        transitionPresents, nativeNestedSuppressed, cooperativeChecks);
    return transitionPresents || !nativeNestedSuppressed || cooperativeChecks != 1 || !nestedPresentReturned ||
        devicePresents != 2 || scaled != deviceLost || present != deviceLost || reset != deviceLost || release != 7 ? 1 : 0;
}
