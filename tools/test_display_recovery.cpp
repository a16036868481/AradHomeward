// Deterministic fault tests for the ACT12 renderer. No game process or input.
#include "../setup/localization/WindowInput.h"
#include <cassert>
#include <cstdio>
using namespace AradPixelPresentation;
static HRESULT bufferResult, resetResult;
static unsigned attempts, resets, refs, presents;
static bool finalRelease;
static ULONG WINAPI Hold(void*) { return ++refs; }
static ULONG WINAPI Drop(void*) { assert(refs); return --refs; }
static HRESULT WINAPI Buffer(void*, UINT, D3DBACKBUFFER_TYPE, IUnknown** out)
{
    ++attempts;
    *out = nullptr; // S_OK with a null output must fail closed too.
    return bufferResult;
}
static HRESULT WINAPI Ready(void*) { return S_OK; }
static HRESULT WINAPI ResetDriver(void*, SwapChainParameters*) { ++resets; return resetResult; }
static HRESULT WINAPI PresentDriver(void* device, const RECT*, const RECT*, HWND, const RGNDATA*)
{
    ++presents;
    if (finalRelease)
    {
        assert(ReleaseDevice(static_cast<IUnknown*>(device)) == 0);
        assert(refs == 1 && renderer == device);
        return S_OK;
    }
    return ResetDevice(device, nullptr);
}

int main()
{
    for (DWORD build : {10240, 14393, 17763, 19041, 19045, 21999})
        assert(PreferFixedFunction(10, build));
    assert(!PreferFixedFunction(6, 7601) && !PreferFixedFunction(10, 0) &&
        !PreferFixedFunction(10, 22000) && !PreferFixedFunction(10, 26300));
    void* methods[DeletePixelShader + 1] = {};
    methods[1] = reinterpret_cast<void*>(&Hold);
    methods[2] = reinterpret_cast<void*>(&Drop);
    methods[GetBackBuffer] = reinterpret_cast<void*>(&Buffer);
    methods[Reset] = reinterpret_cast<void*>(&ResetDriver);
    methods[AradPixelPresentation::Present] = reinterpret_cast<void*>(&PresentDriver);
    methods[TestCooperativeLevel] = reinterpret_cast<void*>(&Ready);
    void** device = methods;
    const RECT a = {0,0,640,480}, b = {0,0,1280,960};
    const auto window = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, L"STATIC", L"Offscreen",
        WS_POPUP, 0, 0, 640, 480, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    assert(window && !IsWindowVisible(window));
    AradWindowInput::pixelPresentationAvailable = true;
    AradWindowInput::gameWindow = window;
    assert(!AradWindowInput::OwnsBackground(window));
    game.window = window;
    SetMethod(game, ScaleMethod::Point);
    assert(AradWindowInput::OwnsBackground(window));
    Clear(game);
    assert(!AradWindowInput::OwnsBackground(window));
    AradWindowInput::gameWindow = nullptr;
    assert(DestroyWindow(window));

    for (RECT bad : {RECT{},RECT{1,0,640,480},RECT{0,0,-2,480},RECT{0,0,8193,720},RECT{0,0,8192,8192}})
        assert(!PresentScaled(&device, nullptr, a, bad, false));
    assert(!renderer && !attempts);
    for (auto error : {lostDevice, needsReset})
    {
        bufferResult = error;
        HRESULT hr = S_OK;
        assert(!PresentScaled(&device, nullptr, a, b, false, &hr));
        assert(hr == error && rendererLost && !nativeOnly && !game.chain);
        const unsigned before = attempts;
        assert(!PresentScaled(&device, nullptr, a, b, true));
        resetResult = lostDevice;
        assert(ResetDevice(&device, nullptr) == lostDevice && rendererLost);
        assert(!PresentScaled(&device, nullptr, a, b, false) && attempts == before);
        resetResult = S_OK;
        assert(ResetDevice(&device, nullptr) == S_OK && !renderer && !rendererLost);
    }
    assert(deviceLosses == 2);
    for (auto error : {E_OUTOFMEMORY, noVideoMemory, E_FAIL, S_OK})
    {
        const unsigned before = attempts;
        bufferResult = error;
        assert(!PresentScaled(&device, nullptr, a, b, false));
        if (!LowMemory(error))
        {
            assert(!nativeOnly && game.retrying);
            game.retryAt = 0;
            assert(!PresentScaled(&device, nullptr, a, b, false));
        }
        assert(nativeOnly == LowMemory(error) && !rendererLost && !texture && !textureSurface);
        assert(game.useNativePane == !LowMemory(error) && !chat.useNativePane);
        for (unsigned i = 0; i < 120; ++i)
            assert(!PresentScaled(&device, nullptr, a, b, LowMemory(error) && i % 2 != 0));
        assert(attempts == before + (LowMemory(error) ? 1 : 2));
        assert(SUCCEEDED(ResetDevice(&device, nullptr)) && !nativeOnly && !game.useNativePane && !renderer);
    }
    assert(nativeFallbacks == 4);
    const unsigned before = resets;
    assert(AradWindowInput::PresentFullFrame(&device, nullptr, nullptr, nullptr, nullptr) == lostDevice);
    assert(resets == before && deferredResets == 1);
    finalRelease = true;
    refs = 1;
    renderer = &device;
    assert(AradWindowInput::PresentFullFrame(&device, nullptr, nullptr, nullptr, nullptr) == S_OK);
    assert(!refs && !renderer && presents == 2 && !deferredRelease.load());
    std::puts("Loss, reset failure, invalid frames, fallback, nested reset/release and background ownership passed.");
    return 0;
}
