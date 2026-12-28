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

static void CheckOverlappingResets()
{
    Device devices[4];
    Device healthy;
    unsigned unsafe = 0;
    for (auto& d : devices)
    {
        d.reset = E_FAIL;
        Require(ResetDevice(&d, nullptr) == E_FAIL, "overlapping reset status");
    }
    for (int i = 0; i < 80; ++i)
    {
        Device& d = devices[i % 4];
        if (Input::PresentFullFrame(&d, nullptr, nullptr, nullptr, nullptr) != lostDevice) ++unsafe;
    }
    Require(Input::PresentFullFrame(&healthy, nullptr, nullptr, nullptr, nullptr) == S_OK &&
        healthy.presents == 1, "unrelated healthy device stalled");
    unsigned calls = 0;
    for (auto& d : devices) calls += d.presents + d.probes + d.buffers;
    std::printf("Overlapping resets: unexpected submissions=%u unsafe calls=%u\n", unsafe, calls);
    Require(!unsafe && !calls, "another failed reset displaced a pending device");
    for (unsigned i : {2u, 0u, 3u, 1u})
    {
        Device& d = devices[i];
        if (i % 2)
        {
            d.reset = S_OK;
            Require(ResetDevice(&d, nullptr) == S_OK, "independent recovery");
        }
        else
        {
            ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
            Require(d.releases == 1, "release failed device");
            d = Device{};
        }
        Require(Input::PresentFullFrame(&d, nullptr, nullptr, nullptr, nullptr) == S_OK,
            "reset or address reuse still blocked");
        for (auto& pending : devices)
            if (FAILED(pending.reset)) Require(ResetPending(&pending), "sibling failure lost");
    }
    for (auto& d : devices) ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
    ReleaseDevice(reinterpret_cast<IUnknown*>(&healthy));
}

static void CheckBatchedRelease()
{
    // Two clients of the same renderer can both be torn down from the
    // window messages drained inside one outer presentation call.
    Device failed[4];
    for (auto& d : failed)
    {
        d.reset = E_FAIL;
        Require(ResetDevice(&d, nullptr) == E_FAIL, "batch setup");
    }
    unsigned early = 0, stale = 0;
    {
        const PresentationScope frame;
        Require(frame.entered, "batch frame busy");
        for (auto& d : failed)
        {
            ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
            early += d.releases;
        }
    }
    for (auto& d : failed)
    {
        Require(d.releases == 1, "wrong release count");
        if (ResetPending(&d)) ++stale;
        d = Device{};
        Require(Input::PresentFullFrame(&d, nullptr, nullptr, nullptr, nullptr) == S_OK && d.presents == 1,
            "previous device blocked its replacement");
        ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
    }
    std::printf("Batched release: early=%u stale holds=%u\n", early, stale);
    Require(!early && !stale && !deferredRelease.load(), "nested releases were not all deferred");
}

static void CheckFullHoldRecovery()
{
    Device failed[32], extra;
    for (auto& d : failed)
    {
        d.reset = lostDevice;
        Require(ResetDevice(&d, nullptr) == lostDevice, "bulk reset status");
        Require(ResetDevice(&d, nullptr) == lostDevice, "duplicate failure consumed capacity");
    }
    // Exhaustion cannot evict an existing failure. A healthy device can
    // resume as soon as one slot retires.
    for (auto& d : failed)
        Require(ResetPending(&d) && Input::PresentFullFrame(&d, nullptr, nullptr, nullptr, nullptr) ==
            lostDevice && d.presents == 0 && d.probes == 0, "bulk failed device escaped");
    failed[3].reset = S_OK;
    Require(ResetDevice(&failed[3], nullptr) == S_OK, "bulk failed to recover");
    Require(Input::PresentFullFrame(&extra, nullptr, nullptr, nullptr, nullptr) == S_OK &&
            extra.presents == 1, "healthy replacement failed");
    {
        const PresentationScope frame;
        for (auto& d : failed) ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
        ReleaseDevice(reinterpret_cast<IUnknown*>(&extra));
        for (auto& d : failed) Require(!d.releases, "premature retirement during bulk release");
        Require(!extra.releases, "premature extra retirement");
    }
    for (auto& d : failed)
        Require(!ResetPending(&d) && d.releases == 1, "bulk release mismatch");
    Require(!deferredRelease.load() && extra.releases == 1, "bulk release incomplete");
    if (!failures) std::puts("PASS 32 failed devices, independent recovery and 33 deferred releases");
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
    CheckOverlappingResets();
    CheckBatchedRelease();
    CheckFullHoldRecovery();
    if (!failures) std::puts("PASS 1200 post-failure frames, 10 recoveries, nested final release and address reuse");
    return failures ? 1 : 0;
}
