// Exercise the installed renderer's reset / present paths without a window or input.
// Simulate failing D3D8 drivers. Never issue these invalid calls to a real driver.
#include "../setup/localization/WindowInput.h"
#include <cstdio>

using namespace AradPixelPresentation;
namespace Input = AradWindowInput;

static void* methods[DeletePixelShader+1] = {};
struct Device
{
    void** table = methods;
    HRESULT reset = S_OK;
    bool inReset = false, closeOnReset = false;
    unsigned presents = 0, probes = 0, buffers = 0, nestedCalls = 0, releases = 0;
};

static ULONG WINAPI Hold(Device* d)
{
    if (d->inReset) ++d->nestedCalls;
    return 2;
}
static ULONG WINAPI Drop(Device* d)
{
    if (d->inReset) ++d->nestedCalls;
    ++d->releases;
    return 0;
}
static HRESULT WINAPI DriverReset(Device* d, SwapChainParameters*)
{
    d->inReset = true;
    Input::PresentFullFrame(d, nullptr, nullptr, nullptr, nullptr);
    if (d->closeOnReset) ReleaseDevice(reinterpret_cast<IUnknown*>(d));
    d->inReset = false;
    return d->reset;
}
static HRESULT WINAPI DriverPresent(Device* d, const RECT*, const RECT*, HWND, const RGNDATA*)
{
    if (d->inReset) ++d->nestedCalls;
    ++d->presents;
    return S_OK;
}
static HRESULT WINAPI DriverCheck(Device* d) { ++d->probes; return S_OK; }
static HRESULT WINAPI DriverBuffer(Device* d, UINT, D3DBACKBUFFER_TYPE, IUnknown** value)
{
    ++d->buffers;
    *value = nullptr;
    return E_FAIL;
}

static int failures;
static void Require(bool pass, const char* description)
{
    if (!pass) { ++failures; std::printf("FAIL %s\n", description); }
}

static void CheckReset(bool scaled, HRESULT failure)
{
    Device d, other;
    if (scaled) renderer = &d;
    d.reset = failure;
    Require(ResetDevice(&d, nullptr) == failure, "reset result changed");
    const RECT canvas = {0,0,640,480}, size = {0,0,1280,960};
    HRESULT unavailable = S_OK;
    bool blocked = true;
    for (unsigned i = 0; i < 120; ++i)
    {
        const HWND target = (i % 2) ? reinterpret_cast<HWND>(1) : nullptr;
        const auto result = Input::PresentFullFrame(&d, &canvas, &size, target, nullptr);
        if (result != lostDevice) blocked = false;
    }
    Require(!PresentScaled(&d, nullptr, canvas, size, true, &unavailable) &&
        unavailable == lostDevice && !d.buffers, "scaled chat before reset recovery");
    if (d.presents || d.buffers)
        std::printf("tracked=%d reset=%08lx unsafe presents=%u buffers=%u\n", scaled, failure, d.presents, d.buffers);
    Require(blocked && !d.presents, "native fallback during failed reset");
    Require(Input::PresentFullFrame(&other, nullptr, nullptr, nullptr, nullptr) == S_OK && other.presents == 1,
        "unrelated device blocked");
    Require(ResetDevice(&other, nullptr) == S_OK &&
        Input::PresentFullFrame(&d, nullptr, nullptr, nullptr, nullptr) == lostDevice, "unrelated reset unblocked device");
    Require(ResetDevice(&d, nullptr) == failure && !d.nestedCalls && !d.presents, "repeated failure");
    d.reset = S_OK;
    Require(ResetDevice(&d, nullptr) == S_OK && !d.nestedCalls, "reset did not recover");
    const unsigned before = d.presents;
    Require(Input::PresentFullFrame(&d, nullptr, nullptr, nullptr, nullptr) == S_OK && d.presents == before + 1,
        "first frame after recovery");
    ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
    Require(d.releases == 1 && !renderer, "release count after recovery");
}

int main()
{
    methods[1] = reinterpret_cast<void*>(&Hold);
    methods[2] = reinterpret_cast<void*>(&Drop);
    methods[TestCooperativeLevel] = reinterpret_cast<void*>(&DriverCheck);
    methods[GetBackBuffer] = reinterpret_cast<void*>(&DriverBuffer);
    methods[Reset] = reinterpret_cast<void*>(&DriverReset);
    methods[AradPixelPresentation::Present] = reinterpret_cast<void*>(&DriverPresent);
    Input::pixelPresentationAvailable = true;
    for (HRESULT error : {lostDevice, needsReset, E_OUTOFMEMORY, noVideoMemory, E_FAIL})
        for (bool active : {false, true}) CheckReset(active, error);
    for (bool closeOnReset : {false, true})
    {
        Device d;
        d.closeOnReset = closeOnReset;
        d.reset = lostDevice;
        Require(ResetDevice(&d, nullptr) == lostDevice, "close-on-reset returned wrong status");
        if (!closeOnReset) ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
        Require(!d.nestedCalls && d.releases == 1 && !deferredRelease.load(), "release reentered driver");
        // A new device can occupy the same memory.
        Require(Input::PresentFullFrame(&d, nullptr, nullptr, nullptr, nullptr) == S_OK && d.presents == 1,
            "reused address stayed blocked");
    }
    if (!failures) std::puts("PASS 1200 post-failure frames, 10 recoveries, nested final release and address reuse");
    return failures ? 1 : 0;
}
