// Exercise the production D3D8 scaler using offscreen GPU readback.
// Build with /DARAD_OFFSCREEN to skip visible window lifecycle tests.
// Add /DARAD_TEST_BUILD=19045 or =26300 to exercise either policy without
// pretending that this also tests the corresponding Windows GPU driver.
#include "../setup/localization/WindowInput.h"
#include <cmath>
#include <cstdio>

using namespace AradPixelPresentation;

struct TexelCoverage { int first, count; double weight[3]; };

static TexelCoverage ReferenceCoverage(int position, int nativeExtent, int extent)
{
    const double left = static_cast<double>(position) * nativeExtent / extent;
    const double right = static_cast<double>(position + 1) * nativeExtent / extent;
    const int first = position * nativeExtent / extent;
    TexelCoverage result = {first};
    for (int texel = first; texel < nativeExtent && texel < right; ++texel)
    {
        const double start = left > texel ? left : texel;
        const double end = right < texel + 1 ? right : texel + 1;
        result.weight[result.count++] = (end - start) / (right - left);
    }
    return result;
}

static TexelCoverage ExpectedSampling(int position, int nativeExtent, int extent, bool enhanced)
{
    if (!enhanced) return ReferenceCoverage(position, nativeExtent, extent);
    // Direct reconstruction selects the quadrant that contains the center of
    // the output pixel. Each source pixel contributes four corner samples.
    return {(2 * position + 1) * nativeExtent / (2 * extent), 1, {1}};
}

static bool SourceMagenta(int x, int y, bool diagonal)
{
    return diagonal ? (x + y >= 140 && x + y < 155) : (x + y) % 2 != 0;
}

static bool ExpandedMagenta(int x, int y, int width, int height, bool diagonal)
{
    const int sx = x / 2, sy = y / 2;
    const int dx = x % 2 ? 1 : -1, dy = y % 2 ? 1 : -1;
    const auto sample = [=](int x, int y)
    {
        x = x < 0 ? 0 : x >= width ? width - 1 : x;
        y = y < 0 ? 0 : y >= height ? height - 1 : y;
        return SourceMagenta(x, y, diagonal);
    };
    const bool horizontal = sample(sx + dx, sy);
    const bool vertical = sample(sx, sy + dy);
    if (horizontal == vertical && horizontal != sample(sx, sy - dy) && vertical != sample(sx - dx, sy))
        return horizontal;
    return sample(sx, sy);
}

static bool VerifyPixels(const D3DLOCKED_RECT& pixels, const RECT& canvas, const RECT& client,
    bool enhanced, bool diagonal)
{
    if (!pixels.pBits || pixels.Pitch < client.right * 4) return false;
    const int width = canvas.right * (enhanced ? 2 : 1), height = canvas.bottom * (enhanced ? 2 : 1);
    std::vector<BYTE> source(static_cast<size_t>(width) * height);
    for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x)
            source[static_cast<size_t>(y) * width + x] = enhanced
                ? ExpandedMagenta(x, y, canvas.right, canvas.bottom, diagonal) : SourceMagenta(x, y, diagonal);
    std::vector<TexelCoverage> columns;
    for (int x = 0; x < client.right; ++x)
        columns.push_back(ExpectedSampling(x, width, client.right, enhanced));
    for (int y = 0; y < client.bottom; ++y)
    {
        const auto vertical = ExpectedSampling(y, height, client.bottom, enhanced);
        const auto row = reinterpret_cast<const DWORD*>(static_cast<const BYTE*>(pixels.pBits) + y * pixels.Pitch);
        for (int x = 0; x < client.right; ++x)
        {
            const auto horizontal = columns[x];
            double magenta = 0;
            for (int j = 0; j < vertical.count; ++j)
                for (int i = 0; i < horizontal.count; ++i)
                    magenta += horizontal.weight[i] * vertical.weight[j] *
                        source[static_cast<size_t>(vertical.first + j) * width + horizontal.first + i];
            const int red = static_cast<int>(std::lround(255 * magenta));
            const DWORD pixel = row[x];
            const int tolerance = magenta > 0.00001 && magenta < 0.99999 ? 3 : 0;
            if (std::abs(static_cast<int>((pixel >> 16) & 255) - red) > tolerance ||
                std::abs(static_cast<int>((pixel >> 8) & 255) - (255 - red)) > tolerance ||
                std::abs(static_cast<int>(pixel & 255) - red) > tolerance)
            {
                std::printf("Unexpected pixel %d,%d in %ldx%ld. RGB=%06lx expected red=%d\n",
                    x, y, client.right, client.bottom, pixel & 0xffffff, red);
                return false;
            }
        }
    }
    return true;
}

static bool VerifySize(IUnknown* device, HWND hwnd, IUnknown* source, const SurfaceDescription& desc,
    const RECT& canvas, const RECT& client, bool diagonal = false, bool allowReconstruction = true)
{
    constexpr auto noRect = static_cast<const RECT*>(nullptr);
    constexpr auto noPoint = static_cast<const POINT*>(nullptr);
    const POINT origin = {};
    Output output = {};
    // Use the same binding lifetime as PresentScaled. Binding just the
    // backbuffer leaves shader and texture references live across Reset.
    Surface target, readback, previous, depth;
    D3DVIEWPORT9 viewport = {};
    DWORD saved = 0;
    const HRESULT depthResult = Call<GetDepthStencilSurface>(device, &depth.value);
    if ((FAILED(depthResult) && depthResult != noDepthSurface) ||
        FAILED(Call<GetRenderTarget>(device, &previous.value)) || !previous.value ||
        FAILED(Call<GetViewport>(device, &viewport)) ||
        FAILED(Call<CreateStateBlock>(device, D3DSBT_ALL, &saved)) || !saved)
        return false;
    const UINT width = client.right;
    const UINT height = client.bottom;
    D3DLOCKED_RECT pixels = {};
    const bool enlarged = client.right > canvas.right || client.bottom > canvas.bottom;
    const bool enhanced = enlarged && allowReconstruction && !FixedFunction();
    FrameCalls calls;
    const bool prepared = Prepare(calls, device, hwnd, client, output, desc) &&
        SUCCEEDED(Call<4>(output.chain, 0u, D3DBACKBUFFER_TYPE_MONO, &target.value)) &&
        SUCCEEDED(Call<CopyRects>(device, source, &canvas, 1u, textureSurface, &origin));
    const auto plan = prepared ? PrepareFrame(calls, device, allowReconstruction ? source : nullptr,
        canvas, client, desc.format, output, 1) : ScaleMethod::None;
    const auto method = DrawFrame(calls, device, plan, target.value, canvas, client, output);
    const HRESULT restore = RestoreClientFrame(calls, device, previous.value, depth.value, saved, viewport);
    const bool restored = SUCCEEDED(Call<DeleteStateBlock>(device, saved)) && SUCCEEDED(restore);
    const auto expected = enhanced ? ScaleMethod::EdgeReconstruction
        : UsesCoverage(canvas, client) ? ScaleMethod::PixelCoverage : ScaleMethod::Point;
    bool valid = method == expected && restored &&
        SUCCEEDED(Call<27>(device, width, height, desc.format, &readback.value)) &&
        SUCCEEDED(Call<CopyRects>(device, target.value, noRect, 0u, readback.value, noPoint)) &&
        SUCCEEDED(Call<9>(readback.value, &pixels, noRect, DWORD{D3DLOCK_READONLY}));
    if (valid)
    {
        valid = VerifyPixels(pixels, canvas, client, enhanced, diagonal);
        Call<10>(readback.value);
    }
    Release(target.value);
    Clear(output);
    std::printf("%s %ux%u %s (method %lu)\n", canvas.right == 640 ? "game" : "chat", width, height,
        valid ? "OK" : "FAILED", static_cast<unsigned long>(method));
    return valid;
}

static bool FillSource(IUnknown* source, bool diagonal)
{
    D3DLOCKED_RECT pixels = {};
    if (FAILED(Call<9>(source, &pixels, static_cast<const RECT*>(nullptr), DWORD{0}))) return false;
    if (!pixels.pBits || pixels.Pitch < 640 * 4)
    {
        Call<10>(source);
        return false;
    }
    for (int y = 0; y < 480; ++y)
    {
        auto* row = reinterpret_cast<DWORD*>(static_cast<BYTE*>(pixels.pBits) + y * pixels.Pitch);
        for (int x = 0; x < 640; ++x)
            row[x] = SourceMagenta(x, y, diagonal) ? 0x00ff00ff : 0x0000ff00;
    }
    return SUCCEEDED(Call<10>(source));
}

static bool VerifyInputCoordinates(const RECT& canvas, const RECT& client)
{
    for (LONG x = 0; x < canvas.right; ++x)
    {
        POINT point = {AradWindowInput::ScalePixel(x, canvas.right, client.right), 0};
        AradWindowInput::ToNativePoint(point, client, canvas.right);
        if (point.x != x) return false;
    }
    for (LONG y = 0; y < canvas.bottom; ++y)
    {
        POINT point = {0, AradWindowInput::ScalePixel(y, canvas.bottom, client.bottom)};
        AradWindowInput::ToNativePoint(point, client, canvas.right);
        if (point.y != y) return false;
    }
    return true;
}

static bool VerifyNativeViewport(void* device, HWND window)
{
    D3DVIEWPORT9 before = {8, 10, 520, 390, 0.2f, 0.9f}, after = {};
    Output output = {};
    if (FAILED(Call<SetViewport>(device, &before))) return false;
    const auto method = PresentPixels(device, window, {0,0,640,480}, {0,0,800,600}, output, GetTickCount64());
    const bool restored = SUCCEEDED(Call<GetViewport>(device, &after)) && !memcmp(&before, &after, sizeof(before));
    Clear(output);
    return restored && method.method == (FixedFunction() ? ScaleMethod::PixelCoverage : ScaleMethod::EdgeReconstruction);
}

static bool VerifyScalerCleanupPreservesGameShader(void* device)
{
    FrameCalls calls;
    DWORD gameShader = 0, activeShader = 0;
    if (!PrepareEdges(calls, device) ||
        FAILED(Call<CreatePixelShader>(device, static_cast<const DWORD*>(edgePixelShader), &gameShader)))
        return false;
    const bool gameShaderBound = SUCCEEDED(Call<SetPixelShader>(device, gameShader));
    ClearEdges(device);
    const bool keptShader = SUCCEEDED(Call<GetPixelShader>(device, &activeShader)) && activeShader == gameShader;
    Call<SetPixelShader>(device, DWORD{0});
    Call<DeletePixelShader>(device, gameShader);
    if (!gameShaderBound || !keptShader || !PrepareEdges(calls, device) ||
        FAILED(Call<SetPixelShader>(device, edges.shader))) return false;
    ClearEdges(device);
    return SUCCEEDED(Call<GetPixelShader>(device, &activeShader)) && activeShader == 0;
}

static bool VerifyPaneLifecycle(void* device, HWND window)
{
    using namespace AradWindowInput;
    const auto sidebar = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, L"STATIC", L"ACT12 chat test",
        WS_POPUP, 0, 0, 664, 960, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!sidebar || !SubclassViewport(sidebar, chatProcedure)) return false;
    gameWindow = window;
    chatWindow = sidebar;
    chatNativeWidth = 332;
    pixelPresentationAvailable = true;
    ShowWindow(window, SW_SHOWNOACTIVATE);
    ShowWindow(sidebar, SW_SHOWNOACTIVATE);

    const auto present = [device](HWND target)
    {
        return PresentFullFrame(device, nullptr, nullptr, target, nullptr);
    };
    const auto scaled = [](HWND target)
    {
        const auto method = HandleToULong(GetPropW(target, scaleMethodProperty));
        return FixedFunction() ? (method == 1 || method == 2) : method == 3;
    };
    constexpr SIZE sizes[] = {{1280, 960}, {800, 600}, {1280, 960}};
    for (const auto size : sizes)
    {
        const int chatWidth = (332 * size.cy + 240) / 480;
        if (!SetWindowPos(window, nullptr, 0, 0, size.cx, size.cy, SWP_NOACTIVATE | SWP_NOZORDER) ||
            !SetWindowPos(sidebar, nullptr, size.cx, 0, chatWidth, size.cy, SWP_NOACTIVATE | SWP_NOZORDER))
        {
            std::printf("Could not resize test panes to %ldx%ld.\n", size.cx, size.cy);
            return false;
        }
        const auto gameResult = present(nullptr), chatResult = present(sidebar);
        if (FAILED(gameResult) || FAILED(chatResult) || !scaled(window) || !scaled(sidebar))
        {
            std::printf("Scaled presentation %ldx%ld. Game HRESULT 0x%08lx, chat HRESULT 0x%08lx.\n",
                size.cx, size.cy, gameResult, chatResult);
            return false;
        }
    }

    ShowWindow(sidebar, SW_HIDE);
    present(sidebar);
    if (chat.chain || scaled(sidebar))
    {
        std::puts("Hidden chat kept its scaler swap chain.");
        return false;
    }
    ShowWindow(sidebar, SW_SHOWNOACTIVATE);
    if (FAILED(present(sidebar)) || !scaled(sidebar)) return false;

    ShowWindow(window, SW_SHOWMINNOACTIVE);
    present(nullptr);
    present(sidebar);
    if (!IsIconic(window) || game.chain || chat.chain)
    {
        std::puts("Minimized panes kept their scaler swap chains.");
        return false;
    }
    ShowWindow(window, SW_SHOWNOACTIVATE);
    if (IsIconic(window)) ShowWindow(window, SW_RESTORE);
    if (FAILED(present(nullptr)) || FAILED(present(sidebar)) || !scaled(window) || !scaled(sidebar))
        return false;

    // WM_NCDESTROY invalidates the pane. Its graphics resources are released
    // on the rendering path because destruction can occur inside Present.
    if (!DestroyWindow(sidebar) || chatWindow || !chat.chain)
    {
        std::puts("Chat destruction did not defer swap-chain cleanup.");
        return false;
    }
    return SUCCEEDED(present(nullptr)) && !chat.chain && scaled(window);
}

static bool VerifyDeviceLossRecovery(void* device, HWND window, SwapChainParameters& parameters)
{
    const RECT canvas = {0, 0, 640, 480}, client = {0, 0, 1280, 960};
    if (!PresentScaled(device, window, canvas, client, false) || !game.chain || !textureSurface ||
        (!FixedFunction() && (!edges.directions || !edges.shader))) return false;
    const DWORD shader = edges.shader;
    ObserveDeviceLoss(device, lostDevice);
    if (game.chain || chat.chain || texture || textureSurface || GetPropW(window, scaleMethodProperty) ||
        edges.shader != shader || PresentScaled(device, window, canvas, client, false))
        return false;
#ifdef ARAD_OFFSCREEN
    // Inject only the initial loss. Let the real D3D8 device answer the
    // cooperative-level probe and rebuild the pane without a Reset.
    {
        const PresentationScope frame;
        if (!frame.entered || !rendererLost || PresentationBlocked(device) || rendererLost ||
            !PresentScaled(device, window, canvas, client, false) || !game.chain || !textureSurface)
            return false;
    }
    std::puts("Transient loss recovered on a real cooperative-level probe before Reset.");
    ObserveDeviceLoss(device, lostDevice);
    if (!rendererLost || game.chain || textureSurface) return false;
#endif
    if (FAILED(ResetDevice(device, &parameters)) || renderer || rendererLost || edges.directions || edges.shader)
        return false;
    return PresentScaled(device, window, canvas, client, false) &&
        game.method == (FixedFunction() ? ScaleMethod::Point : ScaleMethod::EdgeReconstruction);
}

#ifdef ARAD_OFFSCREEN
// No input or window activation. Alternate both pane sizes and repeatedly
// release default-pool resources. Check for leaked device references after
// every reset as well as the first game/chat frames following recovery.
static bool VerifyGameBindings(IUnknown* device, HWND window)
{
    // Lost texture bindings or a stale vertex stream can black out the
    // game's background even if the scaled frame itself looked correct.
    constexpr size_t createVertexBuffer = 23, getTexture = 60, setStream = 83, getStream = 84;
    Surface appTexture, appBuffer;
    if (FAILED(Call<CreateTexture>(device, 64u, 64u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
            D3DPOOL_MANAGED, &appTexture.value)) ||
        FAILED(Call<createVertexBuffer>(device, 512u, DWORD{0}, DWORD{0}, D3DPOOL_MANAGED, &appBuffer.value)) ||
        FAILED(Call<setStream>(device, 0u, appBuffer.value, 32u)) ||
        FAILED(Call<SetTexture>(device, 0u, appTexture.value))) return false;

    for (const LONG width : {800, 1280, 960})
    {
        const RECT viewport = {0, 0, width, width * 3 / 4};
        if (!PresentScaled(device, window, {0,0,640,480}, viewport, false)) return false;
        for (DWORD slot = 0; slot < 6; ++slot)
        {
            Surface textureSlot;
            if (FAILED(Call<getTexture>(device, slot, &textureSlot.value)) ||
                textureSlot.value != (slot ? nullptr : appTexture.value)) return false;
        }
        Surface stream;
        UINT stride = 0;
        if (FAILED(Call<getStream>(device, 0u, &stream.value, &stride)) ||
            stream.value != appBuffer.value || stride != 32) return false;
    }
    std::puts("Client texture slots, vertex buffer and stream stride restored after each frame.");
    return true;
}

static bool VerifySession(IUnknown* device, HWND window, SwapChainParameters& parameters)
{
    const HWND sidebar = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, L"STATIC", L"ACT12 offscreen chat",
        WS_POPUP, 0, 0, 332, 480, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    if (!sidebar || IsWindowVisible(sidebar) || IsWindowVisible(window)) return false;
    const RECT mainPane = {0,0,640,480}, side = {0,0,332,480};
    constexpr LONG heights[] = {600,720,960};
    device->AddRef();
    const auto baseline = device->Release();
    AradWindowInput::gameWindow = window;
    AradWindowInput::chatWindow = sidebar;
    constexpr LONG recoveryHeights[] = {480, 600, 720, 840, 945, 960, 1008, 1080, 1200, 1440, 1536, 2160};
    for (unsigned cycle = 0; cycle < sizeof(recoveryHeights) / sizeof(recoveryHeights[0]); ++cycle)
    {
        for (unsigned frame = 0; frame < 100; ++frame)
        {
            const LONG height = heights[(cycle + frame / 25) % 3];
            const RECT viewport = {0,0,640 * height / 480,height};
            const RECT sidebarSize = {0,0,332 * height / 480,height};
            if (!PresentScaled(device, window, mainPane, viewport, false) ||
                !PresentScaled(device, sidebar, side, sidebarSize, true) ||
                !game.chain || !chat.chain || !GetPropW(window, scaleMethodProperty) ||
                !GetPropW(sidebar, scaleMethodProperty) || (FixedFunction() && (edges.directions || edges.shader)))
                return false;
            Sleep(3);
        }
        // Both HWNDs are hidden. The active main pane keeps drawing,
        // while a sidebar that stops presenting is retired on its behalf.
        AradWindowInput::RetireInactivePanes(window, false);
        if (!game.chain || !textureSurface || !GetPropW(window, scaleMethodProperty) ||
            chat.chain || chat.rowSurface || chat.rowTexture || GetPropW(sidebar, scaleMethodProperty)) return false;
        if (cycle % 2) ObserveDeviceLoss(device, lostDevice);
        else
        {
            AradWindowInput::RetireInactivePanes(window, true);
            if (game.chain || game.rowSurface || game.rowTexture || texture || textureSurface ||
                GetPropW(window, scaleMethodProperty)) return false;
        }
        if (FAILED(ResetDevice(device, &parameters)) || renderer || game.chain || chat.chain ||
            texture || textureSurface || edges.shader || edges.directions ||
            GetPropW(window, scaleMethodProperty) || GetPropW(sidebar, scaleMethodProperty)) return false;
        device->AddRef();
        const auto refs = device->Release();
        if (refs != baseline)
        {
            std::printf("Device references after cycle %u changed: %lu -> %lu\n", cycle + 1, baseline, refs);
            return false;
        }
        // A successful reset is not enough. Recreate the scaled surfaces
        // with known pixels and check both outputs before any warm-up frames.
        if (IsWindowVisible(window) || IsWindowVisible(sidebar)) return false;
        const LONG height = recoveryHeights[cycle];
        const bool diagonal = cycle % 2 != 0;
        const RECT primary = {0, 0, 640 * height / 480, height};
        const RECT secondary = {0, 0, (332 * height + 240) / 480, height};
        renderer = device;
        Surface source;
        SurfaceDescription desc = {};
        if (FAILED(Call<GetBackBuffer>(device, 0u, D3DBACKBUFFER_TYPE_MONO, &source.value)) ||
            FAILED(Call<8>(source.value, &desc)) || !FillSource(source.value, diagonal) ||
            !VerifySize(device, window, source.value, desc, mainPane, primary, diagonal) ||
            !VerifySize(device, sidebar, source.value, desc, side, secondary, diagonal)) return false;
        ClearDevice(device);
    }
    std::puts("24 post-reset pixel checks passed.");
    std::printf("2400 offscreen presents, 12 real resets, 6 simulated losses, refs stable at %lu\n", baseline);
    AradWindowInput::chatWindow = AradWindowInput::gameWindow = nullptr;
    return DestroyWindow(sidebar) != FALSE;
}
#endif

int main()
{
#ifdef ARAD_OFFSCREEN
    std::setvbuf(stdout, nullptr, _IONBF, 0);
#endif
    const auto window = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, L"STATIC", L"ACT12 presentation test", WS_POPUP,
        0, 0, 640, 480, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    const auto runtime = LoadLibraryW(L"d3d8.dll");
    using CreateD3D = IUnknown* (WINAPI*)(UINT);
    const auto create = runtime ? reinterpret_cast<CreateD3D>(GetProcAddress(runtime, "Direct3DCreate8")) : nullptr;
    Surface api, device, source;
    api.value = create ? create(220) : nullptr;
    if (!window || IsWindowVisible(window) || !api.value) return 1;
    SwapChainParameters parameters = {};
    parameters.width = 640;
    parameters.height = 480;
    parameters.format = D3DFMT_X8R8G8B8;
    parameters.backBuffers = 1;
    parameters.effect = D3DSWAPEFFECT_COPY;
    parameters.window = window;
    parameters.windowed = TRUE;
    parameters.flags = 1;
    if (FAILED(Call<15>(api.value, 0u, D3DDEVTYPE_HAL, window, DWORD{0x20}, &parameters, &device.value))) return 2;
    renderer = device.value;
    SurfaceDescription description = {};
    if (FAILED(Call<GetBackBuffer>(device.value, 0u, D3DBACKBUFFER_TYPE_MONO, &source.value)) ||
        FAILED(Call<8>(source.value, &description)) ||
        !FillSource(source.value, false)) return 3;
#ifdef ARAD_OFFSCREEN
    // PresentPixels owns the source until the frame ends. A reset invoked
    // by a nested message must not touch the driver with that surface held.
    {
        const PresentationScope frame;
        auto nested = parameters;
        if (!frame.entered || ResetDevice(device.value, &nested) != lostDevice ||
            ResetPending(device.value) || IsWindowVisible(window)) return 14;
    }
    Release(source.value);
    device.value->AddRef();
    const auto initial = device.value->Release();
    unsigned rejected = 0;
    for (unsigned cycle = 0; cycle < 8; ++cycle)
    {
        // Start with both real output chains active. A driver must never
        // receive a Reset while a separate owner holds a default-pool
        // resource. Simulate only the failed HRESULT at the driver boundary.
        if (!PresentScaled(device.value, window, {0,0,640,480}, {0,0,800,600}, false) ||
            !PresentScaled(device.value, window, {0,0,332,480}, {0,0,415,600}, true) ||
            !game.chain || !chat.chain || !texture || !textureSurface) return 23;
        Surface busy;
        auto extra = parameters;
        const auto createResult = cycle % 2
            ? Call<CreateAdditionalSwapChain>(device.value, &extra, &busy.value)
            : Call<CreateTexture>(device.value, 32u, 32u, 1u, DWORD{D3DUSAGE_RENDERTARGET},
                D3DFMT_X8R8G8B8, D3DPOOL_DEFAULT, &busy.value);
        if (FAILED(createResult) || !busy.value) return 15;
        auto attempt = parameters;
        bool clean = false;
        const HRESULT refused = ResetWith(device.value, &attempt, [&](void* object, SwapChainParameters*) {
            clean = object == device.value && busy.value && !game.chain && !chat.chain &&
                !texture && !textureSurface && !game.rowTexture && !chat.rowTexture &&
                !game.rowSurface && !chat.rowSurface;
            return lostDevice;
        });
        if (!clean || refused != lostDevice) return 24;
        if (FAILED(refused))
        {
            ++rejected;
            if (!ResetPending(device.value) ||
                AradWindowInput::PresentFullFrame(device.value, nullptr, nullptr, nullptr, nullptr) != lostDevice)
                return 16;
            HRESULT status = S_OK;
            if (PresentScaled(device.value, window, {0,0,332,480}, {0,0,664,960}, true, &status) ||
                status != lostDevice || game.chain || chat.chain) return 17;
        }
        Release(busy.value);
        attempt = parameters;
        if (FAILED(ResetDevice(device.value, &attempt)) || ResetPending(device.value)) return 18;
        device.value->AddRef();
        if (device.value->Release() != initial) return 19;
        if (FAILED(Call<GetBackBuffer>(device.value, 0u, D3DBACKBUFFER_TYPE_MONO, &source.value)) ||
            !source.value || FAILED(Call<8>(source.value, &description)) || !FillSource(source.value, true)) return 20;
        renderer = device.value;
        if (!VerifySize(device.value, window, source.value, description, {0,0,640,480}, {0,0,1280,960}, true) ||
            !VerifySize(device.value, window, source.value, description, {0,0,332,480}, {0,0,664,960}, true))
            return 21;
        Release(source.value);
    }
    std::printf("Simulated reset refusals %u of 8, real D3D8 resets, game and chat pixels recovered, refs stable at %lu\n", rejected, initial);
    if (FAILED(Call<GetBackBuffer>(device.value, 0u, D3DBACKBUFFER_TYPE_MONO, &source.value)) ||
        !source.value || !FillSource(source.value, false)) return 22;
#endif
    constexpr SIZE sizes[] = {
        {640,480},{800,600},{960,720},{1120,840},{1280,960},{1344,1008},{1440,1080},
        {1600,1200},{1760,1320},{1920,1440},{2048,1536},{2560,1920},{2880,2160},
        {1260,945},{1684,1263},{1685,1440},
        // Odd monitor work areas and non-integer fit modes. Pixel centers
        // hit exact texture boundaries on these sizes.
        {1135,851},{1180,885},{1304,978},{2120,1590},{3457,1729},{3717,1859},
#ifdef ARAD_WIDE_TEST
        // Requires an adapter with 8192-wide render target support.
        {4317,2159},{5561,2781},
#endif
    };
    for (const auto size : sizes)
    {
        const LONG chatWidth = size.cx == 1685 ? 875 : (332 * size.cy + 240) / 480;
        const RECT gameClient = {0,0,size.cx,size.cy}, chatClient = {0,0,chatWidth,size.cy};
        const RECT gameCanvas = {0,0,640,480}, chatCanvas = {0,0,332,480};
        if (!VerifySize(device.value, window, source.value, description, gameCanvas, gameClient) ||
            !VerifySize(device.value, window, source.value, description, chatCanvas, chatClient) ||
            !VerifyInputCoordinates(gameCanvas, gameClient) || !VerifyInputCoordinates(chatCanvas, chatClient))
            return 5;
    }
    const RECT canvas = {0,0,640,480};
    if (!FillSource(source.value, true) ||
        !VerifySize(device.value, window, source.value, description, canvas, {0,0,800,600}, true) ||
        !VerifySize(device.value, window, source.value, description, canvas, {0,0,1280,960}, true) ||
        !VerifySize(device.value, window, source.value, description, canvas, {0,0,1685,1440}, true) ||
        !VerifySize(device.value, window, source.value, description, canvas, {0,0,800,600}, true, false))
        return 6;
    if (!VerifyNativeViewport(device.value, window)) return 7;
    if (!VerifyScalerCleanupPreservesGameShader(device.value))
    {
        std::puts("Scaler cleanup changed the game's active pixel shader.");
        return 10;
    }
    // A hidden D3D8 device still exercises the real GPU readback and Reset.
#ifndef ARAD_OFFSCREEN
    if (!VerifyPaneLifecycle(device.value, window))
    {
        std::puts("Live game/chat presentation lifecycle failed.");
        return 9;
    }
    std::puts("Window visibility lifecycle verified.");
#endif
    Release(source.value);
    if (!VerifyDeviceLossRecovery(device.value, window, parameters))
    {
        std::puts("Lost-device cleanup or first scaled frame after reset failed.");
        return 11;
    }
    if (FAILED(ResetDevice(device.value, &parameters)) || texture || textureSurface || renderer ||
        edges.directions || edges.shader || game.chain || chat.chain)
        return 8;
    std::puts("Input coordinates, viewport restoration, loss recovery and device reset verified.");
#ifdef ARAD_OFFSCREEN
    if (!VerifyGameBindings(device.value, window) || FAILED(ResetDevice(device.value, &parameters))) return 13;
    if (!VerifySession(device.value, window, parameters)) return 12;
#endif
    Release(device.value);
    Release(api.value);
    DestroyWindow(window);
    FreeLibrary(runtime);
    return 0;
}
