// Exercise the production D3D8 scaler using offscreen GPU readback.
#include "../setup/localization/PixelPresentation.h"
#include <cmath>
#include <cstdio>

using namespace AradPixelPresentation;

struct TexelCoverage { int pixel; double next; };

static TexelCoverage ReferenceCoverage(int position, int nativeExtent, int extent)
{
    const double left = static_cast<double>(position) * nativeExtent / extent;
    const double right = static_cast<double>(position + 1) * nativeExtent / extent;
    const int source = position * nativeExtent / extent;
    const double overlap = right > source + 1 ? right - (source + 1) : 0.0;
    return {source, overlap / (right - left)};
}

static bool VerifyPixels(const D3DLOCKED_RECT& pixels, const RECT& canvas, const RECT& client, bool fractional)
{
    std::vector<TexelCoverage> columns;
    for (int x = 0; x < client.right; ++x)
        columns.push_back(ReferenceCoverage(x, canvas.right, client.right));
    for (int y = 0; y < client.bottom; ++y)
    {
        const auto vertical = ReferenceCoverage(y, canvas.bottom, client.bottom);
        const auto row = reinterpret_cast<const DWORD*>(static_cast<const BYTE*>(pixels.pBits) + y * pixels.Pitch);
        for (int x = 0; x < client.right; ++x)
        {
            const auto horizontal = columns[x];
            const double opposite = horizontal.next * (1 - vertical.next) + (1 - horizontal.next) * vertical.next;
            const bool magenta = (horizontal.pixel + vertical.pixel) % 2 != 0;
            const int red = static_cast<int>(std::lround(255 * (magenta ? (1 - opposite) : opposite)));
            const DWORD pixel = row[x];
            const int tolerance = fractional && opposite > 0.00001 && opposite < 0.99999 ? 2 : 0;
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
    const RECT& canvas, const RECT& client)
{
    constexpr auto noRect = static_cast<const RECT*>(nullptr);
    constexpr auto noPoint = static_cast<const POINT*>(nullptr);
    const POINT origin = {};
    Output output = {};
    Surface target, readback;
    const UINT width = client.right;
    const UINT height = client.bottom;
    D3DLOCKED_RECT pixels = {};
    const bool fractional = UsesCoverage(canvas, client);
    const bool prepared = Prepare(device, hwnd, client, output, desc) &&
        SUCCEEDED(Call<4>(output.chain, 0u, D3DBACKBUFFER_TYPE_MONO, &target.value)) &&
        SUCCEEDED(Call<CopyRects>(device, source, &canvas, 1u, textureSurface, &origin));
    const auto method = prepared ? DrawFrame(device, target.value, canvas, client, desc.format, output, 1)
        : ScaleMethod::None;
    const bool restored = SUCCEEDED(Call<SetRenderTarget>(device, source, static_cast<IUnknown*>(nullptr)));
    bool valid = method == (fractional ? ScaleMethod::PixelCoverage : ScaleMethod::Point) && restored &&
        SUCCEEDED(Call<27>(device, width, height, desc.format, &readback.value)) &&
        SUCCEEDED(Call<CopyRects>(device, target.value, noRect, 0u, readback.value, noPoint)) &&
        SUCCEEDED(Call<9>(readback.value, &pixels, noRect, DWORD{D3DLOCK_READONLY}));
    if (valid)
    {
        valid = VerifyPixels(pixels, canvas, client, fractional);
        Call<10>(readback.value);
    }
    Release(target.value);
    Clear(output);
    std::printf("%s %ux%u %s\n", canvas.right == 640 ? "game" : "chat", width, height, valid ? "OK" : "FAILED");
    return valid;
}

int main()
{
    const auto window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"ACT12 presentation test", WS_POPUP,
        0, 0, 640, 480, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    const auto runtime = LoadLibraryW(L"d3d8.dll");
    using CreateD3D = IUnknown* (WINAPI*)(UINT);
    const auto create = runtime ? reinterpret_cast<CreateD3D>(GetProcAddress(runtime, "Direct3DCreate8")) : nullptr;
    Surface api, device, source;
    api.value = create ? create(220) : nullptr;
    if (!window || !api.value) return 1;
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
    D3DLOCKED_RECT pixels = {};
    if (FAILED(Call<GetBackBuffer>(device.value, 0u, D3DBACKBUFFER_TYPE_MONO, &source.value)) ||
        FAILED(Call<8>(source.value, &description)) ||
        FAILED(Call<9>(source.value, &pixels, static_cast<const RECT*>(nullptr), DWORD{0}))) return 3;
    for (int y = 0; y < 480; ++y)
    {
        auto* row = reinterpret_cast<DWORD*>(static_cast<BYTE*>(pixels.pBits) + y * pixels.Pitch);
        for (int x = 0; x < 640; ++x)
            row[x] = (x + y) % 2 ? 0x00ff00ff : 0x0000ff00;
    }
    if (FAILED(Call<10>(source.value))) return 4;
    constexpr SIZE sizes[] = {
        {640,480},{800,600},{960,720},{1120,840},{1280,960},{1344,1008},{1440,1080},
        {1600,1200},{1760,1320},{1920,1440},{2048,1536},{2560,1920},{2880,2160},
        {1684,1263},{1685,1440}
    };
    for (const auto size : sizes)
    {
        const LONG chatWidth = size.cx == 1685 ? 875 : (332 * size.cy + 240) / 480;
        if (!VerifySize(device.value, window, source.value, description, {0,0,640,480}, {0,0,size.cx,size.cy}) ||
            !VerifySize(device.value, window, source.value, description, {0,0,332,480}, {0,0,chatWidth,size.cy}))
            return 5;
    }
    Release(source.value);
    if (FAILED(ResetDevice(device.value, &parameters)) || texture || textureSurface || renderer) return 6;
    Release(device.value);
    Release(api.value);
    DestroyWindow(window);
    FreeLibrary(runtime);
    return 0;
}
