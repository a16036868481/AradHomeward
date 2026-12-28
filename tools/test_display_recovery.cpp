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

// Simulate device loss between shader creation and the last texture unlock.
// A partially initialized directions map must never be reused as ready.
namespace EdgeSetup
{
    enum Step { Texture, SurfaceLevel, Lock, Unlock };
    static Step reject;
    static HRESULT failure;
    static unsigned compiled, deleted, acquired, released;
    static DWORD pixels[4];
    static void* table[DeletePixelShader + 1] = {};
    static void** object = table;
    static ULONG WINAPI Retire(void*) { ++released; return 1; }
    static HRESULT WINAPI Shader(void*, const DWORD*, DWORD* shader)
    {
        *shader = ++compiled;
        return S_OK;
    }
    static HRESULT WINAPI Current(void*, DWORD* active) { *active = 0; return S_OK; }
    static HRESULT WINAPI Delete(void*, DWORD) { ++deleted; return S_OK; }
    static HRESULT WINAPI Acquire(void*, IUnknown** out, Step step)
    {
        if (step == reject && FAILED(failure)) return failure;
        *out = reinterpret_cast<IUnknown*>(&object);
        ++acquired;
        return S_OK;
    }
    static HRESULT WINAPI Create(void* d, UINT, UINT, UINT, DWORD, D3DFORMAT, D3DPOOL, IUnknown** out)
    {
        return Acquire(d, out, Texture);
    }
    static HRESULT WINAPI Level(void* d, UINT, IUnknown** out) { return Acquire(d, out, SurfaceLevel); }
    static HRESULT WINAPI Map(void*, D3DLOCKED_RECT* lock, const RECT*, DWORD)
    {
        if (reject == Lock && FAILED(failure)) return failure;
        lock->pBits = pixels;
        lock->Pitch = 8;
        return S_OK;
    }
    static HRESULT WINAPI Unmap(void*) { return reject == Unlock ? failure : S_OK; }
    static bool Run()
    {
        table[2] = reinterpret_cast<void*>(&Retire);
        table[9] = reinterpret_cast<void*>(&Map);
        table[10] = reinterpret_cast<void*>(&Unmap);
        table[15] = reinterpret_cast<void*>(&Level);
        table[CreateTexture] = reinterpret_cast<void*>(&Create);
        table[CreatePixelShader] = reinterpret_cast<void*>(&Shader);
        table[GetPixelShader] = reinterpret_cast<void*>(&Current);
        table[DeletePixelShader] = reinterpret_cast<void*>(&Delete);
        unsigned partial = 0, stale = 0;
        for (auto error : {lostDevice, needsReset})
        for (auto step : {Texture, SurfaceLevel, Lock, Unlock})
        {
            reject = step;
            failure = error;
            FrameCalls first;
            if (PrepareEdges(first, &object) || first.error != error) return false;
            if (edges.directions) ++partial;
            for (auto& pixel : pixels) pixel = 0;
            failure = S_OK;
            FrameCalls again;
            if (!PrepareEdges(again, &object) || !edges.directions || !edges.shader) return false;
            if (pixels[0] != 0xff000000 || pixels[1] != 0xffff0000 ||
                pixels[2] != 0xff00ff00 || pixels[3] != 0xffffff00) ++stale;
            ClearEdges(&object);
        }
        std::printf("Edge setup: %u partial maps, %u stale maps, %u orphan shaders, %u leaked references\n",
            partial, stale, compiled - deleted, acquired - released);
        return !partial && !stale && compiled == deleted && acquired == released;
    }
}

int main()
{
    if (!EdgeSetup::Run()) return 11;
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
