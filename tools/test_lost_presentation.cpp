// A faulting game pane must not fall through to an apparently healthy
// native or chat Present until the shared device becomes available again.
// No visible windows, global input, or calls into a failing graphics driver.
#include "../setup/localization/WindowInput.h"
#include <cstdio>

using namespace AradPixelPresentation;
namespace Input = AradWindowInput;

namespace
{
void* methods[DeletePixelShader + 1] = {};
struct Device
{
    void** table = methods;
    HRESULT cooperative = S_OK, native = S_OK, buffer = S_OK, reset = S_OK;
    unsigned probes = 0, presents = 0, reads = 0, releases = 0;
    bool nested = false;
};
HRESULT WINAPI Probe(Device* d)
{
    ++d->probes;
    if (d->nested)
    {
        d->nested = false;
        Input::PresentFullFrame(d, nullptr, nullptr, nullptr, nullptr);
    }
    return d->cooperative;
}
HRESULT WINAPI Swap(Device* d, const RECT*, const RECT*, HWND, const RGNDATA*)
{
    ++d->presents;
    return d->native;
}
HRESULT WINAPI Buffer(Device* d, UINT, D3DBACKBUFFER_TYPE, IUnknown** result)
{
    ++d->reads;
    *result = nullptr;
    return d->buffer;
}
HRESULT WINAPI DoReset(Device* d, SwapChainParameters*) { return d->reset; }
ULONG WINAPI Drop(Device* d) { ++d->releases; return 0; }
unsigned errors, submitted, missed, rawStatus, silent, resumed;
constexpr RECT canvas{0,0,640,480}, size{0,0,800,600};

void Check(bool ok) { if (!ok) ++errors; }
HRESULT Native(Device& d, HWND target = nullptr, const RGNDATA* dirty = nullptr)
{
    return Input::PresentFullFrame(&d, nullptr, nullptr, target, dirty);
}
void Close(Device& d)
{
    ReleaseDevice(reinterpret_cast<IUnknown*>(&d));
    Check(d.releases == 1 && !renderer && !rendererLost && !ResetPending(&d));
}
void CheckLoss(unsigned source, HRESULT loss, bool reset)
{
    Device d, other;
    if (!source)
    {
        // Native dimensions before either pane needs a scaler.
        d.native = loss;
        if (Native(d) != lostDevice) ++rawStatus;
        d.native = S_OK;
    }
    else
    {
        // Loss from the cooperative check or a later driver operation.
        HRESULT status = S_OK;
        if (source == 1) d.cooperative = loss;
        else d.buffer = loss;
        Check(!PresentScaled(&d, nullptr, canvas, size, false, &status) && status == loss);
        d.buffer = S_OK;
    }
    const unsigned before = d.presents;
    const unsigned reads = d.reads;
    const RGNDATA region = {};
    for (unsigned i = 0; i < 40; ++i)
    {
        d.cooperative = i < 20 ? lostDevice : needsReset;
        d.nested = i == 1;
        if (Native(d, i % 2 ? Input::chatWindow : nullptr, i % 3 ? nullptr : &region) != lostDevice)
            ++missed;
        HRESULT sidebar = S_OK;
        if (PresentScaled(&d, Input::chatWindow, canvas, size, true, &sidebar) || sidebar != lostDevice)
            ++silent;
    }
    submitted += d.presents - before;
    Check(d.reads == reads);
    Check(Native(other) == S_OK && other.presents == 1);
    d.nested = false;
    d.cooperative = S_OK;
    if (reset)
    {
        d.reset = E_FAIL;
        Check(ResetDevice(&d, nullptr) == E_FAIL);
        const auto probes = d.probes;
        Check(Native(d) == lostDevice && probes == d.probes);
        d.reset = S_OK;
        Check(ResetDevice(&d, nullptr) == S_OK);
    }
    const unsigned recovered = d.presents;
    if (Native(d) == S_OK && d.presents == recovered + 1 && !rendererLost) ++resumed;
    Close(d);
}
}

int main()
{
    methods[2] = reinterpret_cast<void*>(&Drop);
    methods[TestCooperativeLevel] = reinterpret_cast<void*>(&Probe);
    methods[AradPixelPresentation::Present] = reinterpret_cast<void*>(&Swap);
    methods[GetBackBuffer] = reinterpret_cast<void*>(&Buffer);
    methods[Reset] = reinterpret_cast<void*>(&DoReset);
    Input::pixelPresentationAvailable = true;
    const HWND gamePane = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, L"STATIC", L"Offscreen game",
        WS_POPUP, 0, 0, 800, 600, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    const HWND side = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, L"STATIC", L"Offscreen chat",
        WS_POPUP, 0, 0, 415, 600, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!gamePane || !side || IsWindowVisible(gamePane) || IsWindowVisible(side)) return 2;
    Input::gameWindow = gamePane;
    Input::chatWindow = side;
    Input::chatNativeWidth = 332;
    for (bool fullscreen : {false, true})
    {
        if (fullscreen && !SetPropW(gamePane, AradGameSettings::screenModeProperty,
            ULongToHandle(AradGameSettings::fullScreen + 1))) return 3;
        for (unsigned source = 0; source < 3; ++source)
            for (auto loss : {lostDevice, needsReset})
                for (bool reset : {false, true}) CheckLoss(source, loss, reset);
        RemovePropW(gamePane, AradGameSettings::screenModeProperty);
    }
    Device reused;
    reused.native = lostDevice;
    Check(Native(reused) == lostDevice);
    Close(reused);
    reused = Device{};
    Check(Native(reused) == S_OK && reused.probes == 0);
    reused.native = E_OUTOFMEMORY;
    Check(Native(reused) == E_OUTOFMEMORY);
    Close(reused);
    Input::gameWindow = Input::chatWindow = nullptr;
    DestroyWindow(gamePane);
    DestroyWindow(side);
    std::printf("960 callbacks: native during loss=%u, missed=%u, leaked status=%u, silent fallbacks=%u, resumed=%u/24, errors=%u\n",
        submitted, missed, rawStatus, silent, resumed, errors);
    return errors || submitted || missed || rawStatus || silent || resumed != 24 ? 1 : 0;
}
