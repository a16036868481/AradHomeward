// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <windows.h>
#include <unknwn.h>
#include <d3d9types.h>
#include <new>
#include <vector>
#include <atomic>
#include "ClientExitTrace.h"
#include "PixelShaders.h"

namespace AradPixelPresentation
{
    // Reset/final Release can synchronously dispatch window messages. A paint
    // callback must not enter D3D again until the outer transition finishes.
    static std::atomic<unsigned> deviceTransitions(0);
    struct DeviceTransition
    {
        DeviceTransition() { ++deviceTransitions; }
        ~DeviceTransition() { --deviceTransitions; }
        DeviceTransition(const DeviceTransition&) = delete;
        DeviceTransition& operator=(const DeviceTransition&) = delete;
    };
    static bool InDeviceTransition() { return deviceTransitions.load() != 0; }
    // D3D8's COM interface and presentation structures differ from D3D9.
    // Use the D3D8 slots here with the fixed-function constants shared by both.
    enum DeviceMethod : size_t
    {
        TestCooperativeLevel = 3, CreateAdditionalSwapChain = 13, Reset = 14, Present = 15, GetBackBuffer = 16,
        CreateTexture = 20, CopyRects = 28, SetRenderTarget = 31, GetRenderTarget = 32,
        GetDepthStencilSurface = 33, BeginScene = 34, EndScene = 35, SetViewport = 40, GetViewport = 41,
        SetRenderState = 50, ApplyStateBlock = 54, DeleteStateBlock = 56, CreateStateBlock = 57,
        SetTexture = 61, SetTextureStageState = 63, DrawPrimitiveUP = 72,
        SetVertexShader = 76, CreatePixelShader = 87, SetPixelShader = 88, DeletePixelShader = 90
    };

    struct SwapChainParameters
    {
        UINT width, height;
        D3DFORMAT format;
        UINT backBuffers;
        D3DMULTISAMPLE_TYPE multisampling;
        D3DSWAPEFFECT effect;
        HWND window;
        BOOL windowed, autoDepthStencil;
        D3DFORMAT depthStencilFormat;
        DWORD flags, refreshRate, presentationInterval;
    };

    struct SurfaceDescription
    {
        D3DFORMAT format;
        D3DRESOURCETYPE type;
        DWORD usage;
        D3DPOOL pool;
        UINT size;
        D3DMULTISAMPLE_TYPE multisampling;
        UINT width, height;
    };

    template <size_t slot, typename... Args>
    static HRESULT Call(void* object, Args... args)
    {
        using Method = HRESULT (WINAPI*)(void*, Args...);
        return reinterpret_cast<Method>((*static_cast<void***>(object))[slot])(object, args...);
    }

    static void Release(IUnknown*& object)
    {
        if (object) object->Release();
        object = nullptr;
    }

    struct Surface
    {
        IUnknown* value = nullptr;
        ~Surface() { Release(value); }
    };

    struct Vertex { float x, y, z, rhw, u, v; };

    enum class ScaleMethod : DWORD { None, Point, PixelCoverage, EdgeReconstruction };
    constexpr wchar_t scaleMethodProperty[] = L"AradHomeward.PixelScaleMethod";

    struct Output
    {
        HWND window;
        LONG width, height;
        IUnknown* chain;
        IUnknown* rowTexture;
        IUnknown* rowSurface;
        std::vector<Vertex> columns, rows;
        LONG sourceWidth, sourceHeight;
        ULONGLONG retryAt, coverageRetryAt;
        ScaleMethod method;
    };

    constexpr UINT textureWidth = 1024, textureHeight = 512;
    static_assert(textureWidth == 1024 && textureHeight == 512, "Update edge shader texel offsets with the source size");
    // Both panes can share the shader and the tiled subpixel directions.
    struct EdgeResources
    {
        IUnknown* directions;
        DWORD shader;
        ULONGLONG retryAt;
    };

    static void* renderer;
    static IUnknown* texture;
    static IUnknown* textureSurface;
    static Output game, chat;
    static EdgeResources edges;

    static void SetMethod(Output& output, ScaleMethod method)
    {
        if (!output.window || output.method == method) return;
        if (method == ScaleMethod::None)
            RemovePropW(output.window, scaleMethodProperty);
        else
            SetPropW(output.window, scaleMethodProperty, ULongToHandle(static_cast<DWORD>(method)));
        output.method = method;
    }

    static void Clear(Output& output)
    {
        SetMethod(output, ScaleMethod::None);
        Release(output.chain);
        Release(output.rowSurface);
        Release(output.rowTexture);
        output = {};
    }

    static void CloseWindow(bool isChat)
    {
        Clear(isChat ? chat : game);
    }

    static void ClearDetachedWindows(HWND gameWindow, HWND chatWindow)
    {
        if (game.window && game.window != gameWindow) Clear(game);
        if (chat.window && chat.window != chatWindow) Clear(chat);
    }

    static void ClearEdges(void* device)
    {
        Release(edges.directions);
        if (edges.shader)
        {
            Call<SetPixelShader>(device, DWORD{0});
            Call<DeletePixelShader>(device, edges.shader);
        }
        edges = {};
    }

    static void ClearDevice(void* device)
    {
        if (renderer != device) return;
        Clear(game);
        Clear(chat);
        ClearEdges(device);
        Release(textureSurface);
        Release(texture);
        renderer = nullptr;
    }

    static HRESULT WINAPI ResetDevice(void* device, SwapChainParameters* parameters)
    {
        const DeviceTransition transition;
        AradClientExitTrace::Record(AradClientExitTrace::ResetBegin);
        ClearDevice(device);
        const HRESULT result = Call<Reset>(device, parameters);
        AradClientExitTrace::Record(AradClientExitTrace::ResetEnd, static_cast<DWORD>(result));
        return result;
    }

    static ULONG WINAPI ReleaseDevice(IUnknown* device)
    {
        const DeviceTransition transition;
        AradClientExitTrace::Record(AradClientExitTrace::ReleaseBegin);
        ClearDevice(device);
        const ULONG result = device->Release();
        AradClientExitTrace::Record(AradClientExitTrace::ReleaseEnd, result);
        return result;
    }

    static bool CreateTargetTexture(void* device, UINT width, D3DFORMAT format,
        IUnknown*& target, IUnknown*& surface)
    {
        constexpr size_t textureGetSurfaceLevel = 15; // IDirect3DTexture8::GetSurfaceLevel
        if (SUCCEEDED(Call<CreateTexture>(device, width, textureHeight, 1u,
                DWORD{D3DUSAGE_RENDERTARGET}, format, D3DPOOL_DEFAULT, &target)) &&
            SUCCEEDED(Call<textureGetSurfaceLevel>(target, 0u, &surface)))
            return true;
        Release(surface);
        Release(target);
        return false;
    }

    static bool Prepare(void* device, HWND window, const RECT& client, Output& output,
        const SurfaceDescription& backBuffer)
    {
        if (!textureSurface && !CreateTargetTexture(device, textureWidth, backBuffer.format, texture, textureSurface))
            return false;
        if (output.chain) return true;
        SwapChainParameters parameters = {};
        parameters.width = client.right;
        parameters.height = client.bottom;
        parameters.format = backBuffer.format;
        parameters.backBuffers = 1;
        parameters.effect = D3DSWAPEFFECT_DISCARD;
        parameters.window = window;
        parameters.windowed = TRUE;
        return SUCCEEDED(Call<CreateAdditionalSwapChain>(device, &parameters, &output.chain));
    }

    static bool UsesCoverage(const RECT& canvas, const RECT& client)
    {
        return client.right >= canvas.right && client.bottom >= canvas.bottom &&
            (client.right % canvas.right != 0 || client.bottom % canvas.bottom != 0);
    }

    static float SampleCoordinate(LONG pixel, LONG source, LONG target)
    {
        const LONGLONG start = static_cast<LONGLONG>(pixel) * source;
        const LONGLONG overlap = start % target + source - target;
        return static_cast<float>(start / target) + 0.5f +
            (overlap > 0 ? static_cast<float>(overlap) / source : 0.0f);
    }

    static void PrepareStrip(std::vector<Vertex>& strip, bool horizontal, LONG source, LONG target,
        UINT textureAxis, LONG oppositeExtent, float oppositeUV)
    {
        strip.resize(2 * (static_cast<size_t>(target) + 2));
        for (LONG index = 0; index <= target + 1; ++index)
        {
            const LONG pixel = index == 0 ? 0 : index > target ? target - 1 : index - 1;
            const float position = index == 0 ? -0.5f : index > target ? target - 0.5f : static_cast<float>(pixel);
            const float sample = SampleCoordinate(pixel, source, target) / textureAxis;
            auto* vertices = &strip[2 * index];
            if (horizontal)
            {
                vertices[0] = {position, -0.5f, 0, 1, sample, 0};
                vertices[1] = {position, oppositeExtent - 0.5f, 0, 1, sample, oppositeUV};
            }
            else
            {
                vertices[0] = {-0.5f, position, 0, 1, 0, sample};
                vertices[1] = {oppositeExtent - 0.5f, position, 0, 1, oppositeUV, sample};
            }
        }
    }

    static bool PrepareCoverage(void* device, const RECT& canvas, const RECT& client,
        D3DFORMAT format, Output& output)
    {
        if (output.rowSurface && output.sourceWidth == canvas.right && output.sourceHeight == canvas.bottom)
            return true;
        Release(output.rowSurface);
        Release(output.rowTexture);

        UINT rowWidth = 1;
        while (rowWidth < static_cast<UINT>(client.right)) rowWidth *= 2;
        if (!CreateTargetTexture(device, rowWidth, format, output.rowTexture, output.rowSurface))
            return false;
        try
        {
            PrepareStrip(output.columns, true, canvas.right, client.right, textureWidth,
                canvas.bottom, static_cast<float>(canvas.bottom) / textureHeight);
            PrepareStrip(output.rows, false, canvas.bottom, client.bottom, textureHeight,
                client.right, static_cast<float>(client.right) / rowWidth);
        }
        catch (const std::bad_alloc&)
        {
            Release(output.rowSurface);
            Release(output.rowTexture);
            return false;
        }
        output.sourceWidth = canvas.right;
        output.sourceHeight = canvas.bottom;
        return true;
    }

    static bool SetRasterState(void* device, LONG width, LONG height, DWORD vertexFormat, DWORD shader)
    {
        const D3DVIEWPORT9 viewport = {0, 0, static_cast<DWORD>(width), static_cast<DWORD>(height), 0, 1};
        if (FAILED(Call<SetViewport>(device, &viewport)) ||
            FAILED(Call<SetVertexShader>(device, vertexFormat)) ||
            FAILED(Call<SetPixelShader>(device, shader)))
            return false;
        const D3DRENDERSTATETYPE disabled[] = {D3DRS_ZENABLE, D3DRS_STENCILENABLE, D3DRS_ALPHATESTENABLE,
            D3DRS_ALPHABLENDENABLE, D3DRS_FOGENABLE, D3DRS_CLIPPLANEENABLE};
        for (auto state : disabled) Call<SetRenderState>(device, state, DWORD{0});
        Call<SetRenderState>(device, D3DRS_FILLMODE, D3DFILL_SOLID);
        Call<SetRenderState>(device, D3DRS_CULLMODE, D3DCULL_NONE);
        Call<SetRenderState>(device, D3DRS_COLORWRITEENABLE, DWORD{0xf});
        Call<SetTextureStageState>(device, DWORD{0}, D3DTSS_COLOROP, D3DTOP_SELECTARG1);
        Call<SetTextureStageState>(device, DWORD{0}, D3DTSS_COLORARG1, DWORD{D3DTA_TEXTURE});
        Call<SetTextureStageState>(device, DWORD{1}, D3DTSS_COLOROP, D3DTOP_DISABLE);
        return true;
    }

    static bool BindTexture(void* device, DWORD slot, IUnknown* source,
        D3DTEXTUREFILTERTYPE filter, D3DTEXTUREADDRESS address = D3DTADDRESS_CLAMP)
    {
        // In D3D8 sampler states still belong to the texture stage.
        constexpr DWORD addressU = 13, addressV = 14, magFilter = 16, minFilter = 17, mipFilter = 18;
        Call<SetRenderState>(device, static_cast<D3DRENDERSTATETYPE>(D3DRS_WRAP0 + slot), DWORD{0});
        return SUCCEEDED(Call<SetTexture>(device, slot, source)) &&
            SUCCEEDED(Call<SetTextureStageState>(device, slot, D3DTSS_TEXCOORDINDEX, slot)) &&
            SUCCEEDED(Call<SetTextureStageState>(device, slot, D3DTSS_TEXTURETRANSFORMFLAGS, D3DTTFF_DISABLE)) &&
            SUCCEEDED(Call<SetTextureStageState>(device, slot, addressU, address)) &&
            SUCCEEDED(Call<SetTextureStageState>(device, slot, addressV, address)) &&
            SUCCEEDED(Call<SetTextureStageState>(device, slot, magFilter, filter)) &&
            SUCCEEDED(Call<SetTextureStageState>(device, slot, minFilter, filter)) &&
            SUCCEEDED(Call<SetTextureStageState>(device, slot, mipFilter, D3DTEXF_NONE));
    }

    static bool DrawPass(void* device, IUnknown* target, LONG width, LONG height, IUnknown* source,
        const Vertex* vertices, UINT count, D3DTEXTUREFILTERTYPE filter)
    {
        if (!BindTexture(device, 0, source, filter) ||
            FAILED(Call<SetRenderTarget>(device, target, static_cast<IUnknown*>(nullptr))) ||
            !SetRasterState(device, width, height, DWORD{D3DFVF_XYZRHW | D3DFVF_TEX1}, 0) ||
            FAILED(Call<BeginScene>(device)))
            return false;
        const HRESULT result = Call<DrawPrimitiveUP>(device, D3DPT_TRIANGLESTRIP, count - 2,
            static_cast<const void*>(vertices), UINT{sizeof(Vertex)});
        return SUCCEEDED(Call<EndScene>(device)) && SUCCEEDED(result);
    }

    static bool PrepareEdges(void* device)
    {
        if (edges.directions) return true;
        if (FAILED(Call<CreatePixelShader>(device, static_cast<const DWORD*>(edgePixelShader), &edges.shader)) ||
            FAILED(Call<CreateTexture>(device, 2u, 2u, 1u, DWORD{0}, D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, &edges.directions)))
            return false;
        Surface directions;
        D3DLOCKED_RECT lock = {};
        constexpr auto noRect = static_cast<const RECT*>(nullptr);
        if (FAILED(Call<15>(edges.directions, 0u, &directions.value)) ||
            FAILED(Call<9>(directions.value, &lock, noRect, DWORD{0})))
            return false;
        for (int row = 0; row < 2; ++row)
        {
            auto* pixels = reinterpret_cast<DWORD*>(static_cast<BYTE*>(lock.pBits) + row * lock.Pitch);
            pixels[0] = D3DCOLOR_XRGB(0, row * 255, 0);
            pixels[1] = D3DCOLOR_XRGB(255, row * 255, 0);
        }
        return SUCCEEDED(Call<10>(directions.value));
    }

    static bool CopyFrame(void* device, IUnknown* backBuffer, const RECT& canvas, bool pad)
    {
        // The padded source uses one replicated row and column to clamp all
        // neighbor reads to this pane, including at the lower-right corner.
        const LONG width = canvas.right, height = canvas.bottom;
        const RECT bounds[] = {canvas, {width - 1, 0, width, height}, {0, height - 1, width, height},
            {width - 1, height - 1, width, height}};
        const POINT destinations[] = {{0, 0}, {width, 0}, {0, height}, {width, height}};
        return SUCCEEDED(Call<CopyRects>(device, backBuffer, static_cast<const RECT*>(bounds),
            pad ? UINT{ARRAYSIZE(bounds)} : 1u, textureSurface, static_cast<const POINT*>(destinations)));
    }

    static bool DrawEdges(void* device, IUnknown* target, const RECT& canvas, const RECT& client)
    {
        struct EdgeVertex
        {
            float x, y, z, rhw;
            float u, v, cornerU, cornerV, leftU, leftV, topU, topV, bottomU, bottomV, rightU, rightV;
        };
        const float dx = 1.0f / textureWidth, dy = 1.0f / textureHeight;
        const auto vertex = [dx,dy](LONG x, LONG y, LONG outputX, LONG outputY) -> EdgeVertex
        {
            // Keep ties at a texel boundary on the same side for point
            // sampling and for the subpixel direction lookup.
            constexpr float boundaryBias = 0.00012f;
            const float sourceX = x + boundaryBias, sourceY = y + boundaryBias;
            const float u = sourceX * dx, v = sourceY * dy;
            return {outputX - 0.5f, outputY - 0.5f, 0, 1, u, v, sourceX, sourceY,
                u - dx, v, u, v - dy, u, v + dy, u + dx, v};
        };
        const EdgeVertex quad[] = {vertex(0, 0, 0, 0), vertex(canvas.right, 0, client.right, 0),
            vertex(0, canvas.bottom, 0, client.bottom), vertex(canvas.right, canvas.bottom, client.right, client.bottom)};
        for (DWORD slot = 0; slot < 5; ++slot)
            if (!BindTexture(device, slot, texture, D3DTEXF_POINT)) return false;
        if (!BindTexture(device, 5, edges.directions, D3DTEXF_POINT, D3DTADDRESS_WRAP) ||
            FAILED(Call<SetRenderTarget>(device, target, static_cast<IUnknown*>(nullptr))) ||
            !SetRasterState(device, client.right, client.bottom, DWORD{D3DFVF_XYZRHW | D3DFVF_TEX6}, edges.shader) ||
            FAILED(Call<BeginScene>(device)))
            return false;
        const HRESULT result = Call<DrawPrimitiveUP>(device, D3DPT_TRIANGLESTRIP, 2u,
            static_cast<const void*>(quad), UINT{sizeof(EdgeVertex)});
        return SUCCEEDED(Call<EndScene>(device)) && SUCCEEDED(result);
    }

    static ScaleMethod DrawFrame(void* device, IUnknown* backBuffer, IUnknown* target, const RECT& canvas, const RECT& client,
        D3DFORMAT format, Output& output, ULONGLONG now)
    {
        const LONG width = canvas.right, height = canvas.bottom;
        if (backBuffer && width < textureWidth && height < textureHeight && client.right >= width && client.bottom >= height &&
            (client.right > width || client.bottom > height) && now >= edges.retryAt)
        {
            if (PrepareEdges(device) && CopyFrame(device, backBuffer, canvas, true) && DrawEdges(device, target, canvas, client))
                return ScaleMethod::EdgeReconstruction;
            ClearEdges(device);
            edges.retryAt = now + 5000;
        }

        if (backBuffer && !CopyFrame(device, backBuffer, canvas, false)) return ScaleMethod::None;
        if (UsesCoverage(canvas, client) && now >= output.coverageRetryAt)
        {
            if (PrepareCoverage(device, canvas, client, format, output) &&
                DrawPass(device, output.rowSurface, client.right, height, texture,
                    output.columns.data(), static_cast<UINT>(output.columns.size()), D3DTEXF_LINEAR) &&
                DrawPass(device, target, client.right, client.bottom, output.rowTexture,
                    output.rows.data(), static_cast<UINT>(output.rows.size()), D3DTEXF_LINEAR))
                return ScaleMethod::PixelCoverage;
            output.coverageRetryAt = now + 1000;
        }
        const float x = client.right - 0.5f, y = client.bottom - 0.5f;
        const float u = static_cast<float>(width) / textureWidth, v = static_cast<float>(height) / textureHeight;
        const Vertex quad[] = {
            {-0.5f, -0.5f, 0, 1, 0, 0}, {x, -0.5f, 0, 1, u, 0},
            {-0.5f, y, 0, 1, 0, v}, {x, y, 0, 1, u, v}
        };
        return DrawPass(device, target, client.right, client.bottom, texture, quad, ARRAYSIZE(quad), D3DTEXF_POINT)
            ? ScaleMethod::Point : ScaleMethod::None;
    }

    static ScaleMethod PresentPixels(void* device, HWND window, const RECT& canvas, const RECT& client,
        Output& output, ULONGLONG now)
    {
        constexpr size_t swapChainPresent = 3, swapChainGetBackBuffer = 4, surfaceGetDesc = 8;
        constexpr auto noRect = static_cast<const RECT*>(nullptr);
        constexpr auto noDirty = static_cast<const RGNDATA*>(nullptr);
        Surface source, target, previous, depth;
        SurfaceDescription description = {};
        if (FAILED(Call<GetBackBuffer>(device, 0u, D3DBACKBUFFER_TYPE_MONO, &source.value)) ||
            FAILED(Call<surfaceGetDesc>(source.value, &description)) ||
            description.width < static_cast<UINT>(canvas.right) ||
            description.height < static_cast<UINT>(canvas.bottom) ||
            !Prepare(device, window, client, output, description) ||
            FAILED(Call<swapChainGetBackBuffer>(output.chain, 0u, D3DBACKBUFFER_TYPE_MONO, &target.value)) ||
            FAILED(Call<GetRenderTarget>(device, &previous.value)))
            return ScaleMethod::None;

        // Preserve the client's drawing state and both render surfaces.
        Call<GetDepthStencilSurface>(device, &depth.value);
        D3DVIEWPORT9 previousViewport = {};
        if (FAILED(Call<GetViewport>(device, &previousViewport))) return ScaleMethod::None;
        DWORD saved = 0;
        if (FAILED(Call<CreateStateBlock>(device, D3DSBT_ALL, &saved))) return ScaleMethod::None;
        auto method = DrawFrame(device, source.value, target.value, canvas, client, description.format, output, now);
        if (FAILED(Call<SetRenderTarget>(device, previous.value, depth.value))) method = ScaleMethod::None;
        if (FAILED(Call<ApplyStateBlock>(device, saved))) method = ScaleMethod::None;
        if (FAILED(Call<SetViewport>(device, &previousViewport))) method = ScaleMethod::None;
        Call<DeleteStateBlock>(device, saved);
        if (method == ScaleMethod::None ||
            FAILED(Call<swapChainPresent>(output.chain, noRect, noRect, HWND{}, noDirty)))
            return ScaleMethod::None;
        return method;
    }

    static bool PresentScaled(void* device, HWND window, const RECT& canvas, const RECT& client, bool isChat)
    {
        if (InDeviceTransition()) return false;
        // Leave device-loss handling to the game's ordinary Present/Reset path.
        if (FAILED(Call<TestCooperativeLevel>(device))) return false;
        if (renderer && renderer != device) ClearDevice(renderer);
        renderer = device;
        auto& output = isChat ? chat : game;
        if (output.window != window || output.width != client.right || output.height != client.bottom)
        {
            Clear(output);
            output.window = window;
            output.width = client.right;
            output.height = client.bottom;
        }
        const auto now = GetTickCount64();
        if (now < output.retryAt) return false;
        const auto method = PresentPixels(device, window, canvas, client, output, now);
        SetMethod(output, method);
        if (method != ScaleMethod::None) return true;
        Release(output.chain);
        output.retryAt = now + 500;
        return false;
    }
}
