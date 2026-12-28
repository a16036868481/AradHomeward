// Exercise shared D3D8 game/chat transitions with hidden, non-activating windows.
#include "../setup/localization/WindowInput.h"
#include <cstdio>
using namespace AradPixelPresentation;
namespace Input = AradWindowInput;

static unsigned calls, nativePresents, held;
static HRESULT error;
static HWND mainPane, sidebar;
static void* methods[DeletePixelShader+1] = {};
static void** device = methods;
static IUnknown* dummy() { return reinterpret_cast<IUnknown*>(&device); }
static ULONG WINAPI Drop(void*) { return --held; }
static HRESULT WINAPI Ready(void*) { return S_OK; }
static HRESULT WINAPI ResetDriver(void*, SwapChainParameters*) { return S_OK; }
static HRESULT WINAPI Buffer(void*, UINT, D3DBACKBUFFER_TYPE, IUnknown** out)
{
    ++calls;
    *out = nullptr;
    return error;
}
static HRESULT WINAPI PresentDriver(void*, const RECT*, const RECT*, HWND, const RGNDATA*)
{
    ++nativePresents;
    return S_OK;
}

static void Bind(Output& pane, HWND window)
{
    pane.window = window;
    pane.chain = dummy();
    ++held;
    SetMethod(pane, ScaleMethod::Point);
}
static int failures;
static void Check(bool ok, const char* name)
{
    std::printf("%s %s\n", ok ? "PASS" : "FAIL", name);
    if (!ok) ++failures;
}
static void Start()
{
    ClearDevice(&device);
    renderer = &device;
    calls = nativePresents = 0;
    error = E_FAIL;
}

int main()
{
    methods[2] = reinterpret_cast<void*>(&Drop);
    methods[GetBackBuffer] = reinterpret_cast<void*>(&Buffer);
    methods[Reset] = reinterpret_cast<void*>(&ResetDriver);
    methods[AradPixelPresentation::Present] = reinterpret_cast<void*>(&PresentDriver);
    methods[TestCooperativeLevel] = reinterpret_cast<void*>(&Ready);
    mainPane = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, L"STATIC", L"Game QA", WS_POPUP,
        0, 0, 1280, 960, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    sidebar = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, L"STATIC", L"Chat QA", WS_POPUP,
        0, 0, 664, 960, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!mainPane || !sidebar || IsWindowVisible(mainPane) || IsWindowVisible(sidebar)) return 2;
    Input::gameWindow = mainPane;
    Input::chatWindow = sidebar;
    Input::chatNativeWidth = 332;
    Input::pixelPresentationAvailable = true;
    const RECT canvas = {0,0,332,480}, size = {0,0,664,960}, resized = {0,0,830,1200};

    Start();
    Bind(game, mainPane);
    Bind(chat, sidebar);
    Input::PresentFullFrame(&device, nullptr, nullptr, nullptr, nullptr);
    Check(!held && !game.chain && !chat.chain && !Input::OwnsBackground(sidebar),
        "release idle chat without another chat present");
    Input::PresentFullFrame(&device, nullptr, nullptr, sidebar, nullptr);
    Check(nativePresents == 1, "no native present for an invisible chat");

    Start();
    Bind(game, mainPane);
    Bind(chat, sidebar);
    if (!SetPropW(mainPane, AradGameSettings::screenModeProperty,
            ULongToHandle(AradGameSettings::fullScreen + 1))) return 3;
    Input::PresentFullFrame(&device, nullptr, nullptr, nullptr, nullptr);
    Check(!held && !game.chain && !chat.chain && nativePresents == 1, "drop windowed resources in fullscreen");
    Input::PresentFullFrame(&device, nullptr, nullptr, sidebar, nullptr);
    Check(nativePresents == 1, "hidden chat cannot present in fullscreen");
    RemovePropW(mainPane, AradGameSettings::screenModeProperty);

    Start();
    Bind(game, mainPane);
    PresentScaled(&device, sidebar, canvas, size, true);
    for (int n = 0; n < 100; ++n)
        PresentScaled(&device, sidebar, canvas, n%2 ? size : resized, true);
    Check(calls == 1, "resize does not bypass a failed frame cooldown");
    chat.retryAt = 0;
    PresentScaled(&device, sidebar, canvas, size, true);
    for (int n = 0; n < 100; ++n)
        PresentScaled(&device, sidebar, canvas, n%2 ? size : resized, true);
    Check(calls == 2 && !nativeOnly && game.chain && held == 1 && Input::OwnsBackground(mainPane),
        "repeated sidebar failure cannot turn off game rendering");
    const unsigned beforeReset = calls;
    ResetDevice(&device, nullptr);
    PresentScaled(&device, sidebar, canvas, size, true);
    Check(calls == beforeReset + 1 && !held && !nativeOnly, "healthy reset re-enables sidebar");

    Start();
    Bind(game, mainPane);
    error = E_OUTOFMEMORY;
    PresentScaled(&device, sidebar, canvas, size, true);
    Check(nativeOnly && !held && !game.chain, "resource exhaustion is still device wide");
    Start();
    Bind(game, mainPane);
    error = lostDevice;
    HRESULT status = S_OK;
    PresentScaled(&device, sidebar, canvas, size, true, &status);
    Check(rendererLost && status == lostDevice && !held, "device loss still reaches both panes");
    Start();
    Bind(chat, sidebar);
    PresentScaled(&device, mainPane, canvas, size, false);
    game.retryAt = 0;
    PresentScaled(&device, mainPane, canvas, resized, false);
    PresentScaled(&device, mainPane, canvas, size, false);
    Check(calls == 2 && !nativeOnly && chat.chain && held == 1 && Input::OwnsBackground(sidebar),
        "game failure does not disable healthy chat");
    ClearDevice(&device);

    Start();
    constexpr ULONGLONG reserve = 128ull << 20;
    const RECT large = {0,0,8192,4320};
    const auto needed = PendingTargets(game, canvas, large, 0);
    Check(needed > reserve && !HasHeadroom(reserve + needed - 1, needed) &&
        HasHeadroom(reserve + needed, needed) && !HasHeadroom(reserve - 1, 0) &&
        HasHeadroom(reserve, 0) && !HasHeadroom(reserve, ~ULONGLONG{0}),
        "account for 8K targets before allocation without overflow");
    const auto first = PendingTargets(game, canvas, size, 0);
    Bind(game, mainPane);
    textureSurface = dummy();
    ++held;
    const auto second = PendingTargets(chat, canvas, size, 0);
    const auto scratch = 4ull * 1024 * textureHeight + 4ull * (830 + 1200 + 4) * sizeof(Vertex);
    Check(first == 4ull * (664 * 960 + textureWidth * textureHeight) + 256 &&
        second == 4ull * 664 * 960 + 256 && !PendingTargets(game, canvas, size, 0) &&
        PendingTargets(chat, canvas, resized, 0) == 4ull * 830 * 1200 + 256 + scratch,
        "count shared resources once and include fractional scratch targets");
    game.geometry[0] = dummy();
    game.geometry[1] = dummy();
    held += 2;
    ClearDevice(&device);
    Check(!held && !game.geometry[0] && !game.geometry[1], "no outstanding pane references");
    DestroyWindow(sidebar);
    DestroyWindow(mainPane);
    return failures ? 1 : 0;
}
