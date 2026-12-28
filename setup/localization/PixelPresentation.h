// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <windows.h>
#include <unknwn.h>
#include <d3d9types.h>
#include <new>
#include <cstring>
#include <vector>
#include <atomic>
#include "ClientExitTrace.h"
#include "PixelShaders.h"

namespace AradPixelPresentation
{
    // Reset/final Release can synchronously dispatch window messages. A paint
    // callback must not enter D3D again until the outer transition finishes.
    // D3D8 can dispatch the window procedure in either direction. A nested
    // Reset must not free a chain still in use by the presenting frame.
    static std::atomic_flag presenting = ATOMIC_FLAG_INIT;
    struct PresentationScope
    {
        const bool entered = !presenting.test_and_set();
        ~PresentationScope();
        PresentationScope() = default;
        PresentationScope(const PresentationScope&) = delete;
        PresentationScope& operator=(const PresentationScope&) = delete;
    };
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
        CreateTexture = 20, CreateVertexBuffer = 23, CopyRects = 28, SetRenderTarget = 31, GetRenderTarget = 32,
        GetDepthStencilSurface = 33, BeginScene = 34, EndScene = 35, SetViewport = 40, GetViewport = 41,
        SetRenderState = 50, GetRenderState = 51, BeginStateBlock = 52, EndStateBlock = 53, ApplyStateBlock = 54,
        CaptureStateBlock = 55, DeleteStateBlock = 56, CreateStateBlock = 57,
        GetTexture = 60, SetTexture = 61, GetTextureStageState = 62, SetTextureStageState = 63, DrawPrimitive = 70, DrawPrimitiveUP = 72,
        SetVertexShader = 76, GetVertexShader = 77, SetStreamSource = 83, GetStreamSource = 84, CreatePixelShader = 87, SetPixelShader = 88, GetPixelShader = 89, DeletePixelShader = 90,
        SetPixelShaderConstant = 91, GetPixelShaderConstant = 92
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
    constexpr auto lostDevice = static_cast<HRESULT>(0x88760868);
    constexpr auto needsReset = static_cast<HRESULT>(0x88760869);
    constexpr auto noDepthSurface = static_cast<HRESULT>(0x88760866);

    constexpr auto noVideoMemory = static_cast<HRESULT>(0x8876017c);
    static bool DeviceUnavailable(HRESULT hr) { return hr == lostDevice || hr == needsReset; }
    static bool LowMemory(HRESULT hr) { return hr == E_OUTOFMEMORY || hr == noVideoMemory; }

    // A partial recovery must not undo bindings the client has since
    // established for its next frame. The viewport is always restored last.
    struct RestoreProgress
    {
        bool targets, bindings, partialDepth, viewport;
    };

    // A cooperative retry may find that the next room has already changed
    // some of the raster or sampler settings captured by the old state block.
    // Save the baseline before drawing. Even the first read after applying
    // a state block can lose the device again and miss a newer game edit.
    struct DrawSettings
    {
        struct Setting
        {
            DWORD stage, key, scaled, original;
            static constexpr DWORD render = ~DWORD{0};

            HRESULT Read(void* device, DWORD& result) const
            {
                return stage == render
                    ? Call<GetRenderState>(device, static_cast<D3DRENDERSTATETYPE>(key), &result)
                    : Call<GetTextureStageState>(device, stage, key, &result);
            }
            HRESULT Write(void* device, DWORD value) const
            {
                return stage == render
                    ? Call<SetRenderState>(device, static_cast<D3DRENDERSTATETYPE>(key), value)
                    : Call<SetTextureStageState>(device, stage, key, value);
            }
        };
        // 10 raster states, 6 combiner states and 8 settings per sampler.
        static constexpr UINT capacity = 16 + 8 * 6;
        Setting entries[capacity];
        UINT count = 0;
        HRESULT SaveOriginals(void* device)
        {
            for (UINT i = 0; i < count; ++i)
            {
                auto& entry = entries[i];
                const auto hr = entry.Read(device, entry.original);
                if (FAILED(hr)) return hr;
            }
            return S_OK;
        }

        bool Add(DWORD stage, DWORD key, DWORD value)
        {
            if (count == ARRAYSIZE(entries)) return false;
            entries[count++] = {stage, key, value, 0};
            return true;
        }
        bool Add(DWORD key, DWORD value) { return Add(Setting::render, key, value); }
    };

    struct ChangedSettings
    {
        struct Change { DrawSettings::Setting setting; DWORD value; };
        Change changes[DrawSettings::capacity];
        UINT count = 0, applied = 0;

        HRESULT Capture(void* device, const DrawSettings& draw)
        {
            count = applied = 0;
            for (UINT i = 0; i < draw.count; ++i)
            {
                const auto& entry = draw.entries[i];
                DWORD value;
                const auto hr = entry.Read(device, value);
                if (FAILED(hr)) return hr;
                if (value != entry.scaled && value != entry.original) changes[count++] = {entry, value};
            }
            return S_OK;
        }

        HRESULT Restore(void* device)
        {
            for (; applied < count; ++applied)
            {
                const auto& change = changes[applied];
                DWORD current;
                auto hr = change.setting.Read(device, current);
                if (FAILED(hr)) return hr;
                if (current == change.setting.original)
                {
                    hr = change.setting.Write(device, change.value);
                    if (FAILED(hr)) return hr;
                }
            }
            return S_OK;
        }
    };

    // Preserve the driver's original status through the boolean helper
    // functions. In particular a lost device must not start another pass.
    struct FrameCalls
    {
        HRESULT error = S_OK;
        bool pendingEnd = false;
        RestoreProgress restored = {};
        unsigned textureSlots = 0;
        bool dropEdges = false;
        DrawSettings* recording = nullptr;
        bool vertexSet = false, pixelSet = false, constantsSet = false;
        IUnknown** boundStream = nullptr;
        bool Fatal() const { return DeviceUnavailable(error) || LowMemory(error); }
        template <size_t slot, typename... Args>
        HRESULT Run(void* object, Args... args)
        {
            if (recording)
            {
                if constexpr (slot == SetTexture || slot == SetViewport ||
                    slot == SetVertexShader || slot == SetPixelShader)
                    return S_OK;
                if constexpr (slot == SetRenderState || slot == SetTextureStageState)
                    if (!recording->Add(args...)) return error = E_UNEXPECTED;
            }
            const auto hr = object ? Call<slot>(object, args...) : E_POINTER;
            if constexpr (slot == SetVertexShader) vertexSet |= SUCCEEDED(hr);
            if constexpr (slot == SetPixelShader) pixelSet |= SUCCEEDED(hr);
            if constexpr (slot == SetPixelShaderConstant) constantsSet |= SUCCEEDED(hr);
            if (FAILED(hr) && (SUCCEEDED(error) || DeviceUnavailable(hr) ||
                (LowMemory(hr) && !DeviceUnavailable(error)))) error = hr;
            return hr;
        }
        HRESULT Failure() const { return FAILED(error) ? error : E_FAIL; }
    };

    static bool PreferFixedFunction(DWORD major, DWORD build)
    {
        return major == 10 && build >= 10240 && build < 22000;
    }

    static bool Windows10()
    {
        // Read the kernel version without relying on the legacy EXE manifest.
        using Version = LONG (WINAPI*)(OSVERSIONINFOW*);
        const auto version = reinterpret_cast<Version>(GetProcAddress(GetModuleHandleW(L"ntdll.dll"), "RtlGetVersion"));
        OSVERSIONINFOW os = {};
        os.dwOSVersionInfoSize = sizeof(os);
        return version && version(&os) == 0 && PreferFixedFunction(os.dwMajorVersion, os.dwBuildNumber);
    }

    static bool FixedFunction()
    {
#if defined(ARAD_OFFSCREEN) && defined(ARAD_TEST_BUILD)
        return PreferFixedFunction(10, ARAD_TEST_BUILD);
#else
        static const bool useFixed = Windows10();
        return useFixed;
#endif
    }

    static bool WithinBudget(const RECT& canvas, const RECT& client)
    {
        return !canvas.left && !canvas.top && !client.left && !client.top &&
            canvas.right > 0 && canvas.right <= 1024 && canvas.bottom > 0 && canvas.bottom <= 512 &&
            client.right > 0 && client.bottom > 0 && client.right <= 8192 && client.bottom <= 8192 &&
            static_cast<ULONGLONG>(client.right) * client.bottom <= 8192ull * 4320;
    }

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
        bool retrying, useNativePane;
        IUnknown* geometry[2];
        ScaleMethod geometryPlan;
        LONG canvasWidth, canvasHeight;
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
    static bool rendererLost, restoreFailed, nativeOnly;
    // A replacement device can report loss or fail Reset before the old
    // one is released. A failure belongs to that device, not to a pane or
    // the most recent Reset. Never call TestCooperativeLevel after a failed
    // Reset. Transient loss on a second device can be probed independently.
    // Serialized by PresentationScope. Keep the error path allocation-free,
    // even when Reset itself reports OUTOFMEMORY. Do not evict a live entry.
    struct DeviceHold { void* device; bool needsSuccessfulReset; };
    static DeviceHold holds[32];
    static unsigned holdCount;

    static DeviceHold* FindHold(void* device)
    {
        for (unsigned i = 0; i < holdCount; ++i)
            if (holds[i].device == device) return &holds[i];
        return nullptr;
    }

    static bool ResetPending(void* device)
    {
        const auto hold = FindHold(device);
        return hold && hold->needsSuccessfulReset;
    }

    static bool NoFreeHold() { return holdCount == ARRAYSIZE(holds); }

    static void HoldDevice(void* device, bool reset)
    {
        if (auto hold = FindHold(device)) hold->needsSuccessfulReset |= reset;
        else if (device && !NoFreeHold()) holds[holdCount++] = {device, reset};
    }

    static void ForgetHold(void* device)
    {
        if (auto hold = FindHold(device))
        {
            *hold = holds[--holdCount];
            holds[holdCount] = {};
        }
    }
    static ULONGLONG checkMemoryAt;
    static std::atomic<DWORD> nativeFallbacks{0}, deviceLosses{0}, deferredResets{0};

    static bool HasHeadroom(ULONGLONG available, ULONGLONG pending)
    {
        constexpr ULONGLONG reserve = 128ull * 1024 * 1024;
        return available >= reserve && pending <= available - reserve;
    }

    static bool AddressSpaceTight(ULONGLONG now, ULONGLONG pending)
    {
        // ACT12 is 32 bit even on x64. Reserve address space for a room
        // change rather than competing with background and monster textures.
        // A second pane or resize can allocate in the same frame. Only
        // throttle the periodic check for windows that reuse their targets.
        if (!pending && now < checkMemoryAt) return false;
        checkMemoryAt = now + 2000;
        MEMORYSTATUSEX memory = {};
        memory.dwLength = sizeof(memory);
        return GlobalMemoryStatusEx(&memory) && !HasHeadroom(memory.ullAvailVirtual, pending);
    }

    static void SetMethod(Output& output, ScaleMethod method)
    {
        if (!output.window || output.method == method) return;
        if (method == ScaleMethod::None)
            RemovePropW(output.window, scaleMethodProperty);
        else
            SetPropW(output.window, scaleMethodProperty, ULongToHandle(static_cast<DWORD>(method)));
        output.method = method;
    }

    static void ReleaseTargets(Output& output)
    {
        SetMethod(output, ScaleMethod::None);
        for (auto& buffer : output.geometry) Release(buffer);
        Release(output.chain);
        Release(output.rowSurface);
        Release(output.rowTexture);
    }

    static void Clear(Output& output)
    {
        ReleaseTargets(output);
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
            DWORD activeShader = 0;
            if (SUCCEEDED(Call<GetPixelShader>(device, &activeShader)) && activeShader == edges.shader)
                Call<SetPixelShader>(device, DWORD{0});
            Call<DeletePixelShader>(device, edges.shader);
        }
        edges = {};
    }

    static void RetireEdges(void* device)
    {
        // Keep directions identifiable while RestoreInputs can still see it.
        ClearEdges(device);
        edges.retryAt = ~ULONGLONG{0};
    }

    // A lost device or repeated binding failure can leave the scaler's
    // target active. Keep the client's original state until we can rebind it,
    // or retire it before the client resets or releases its device.
    // Owned by renderer, serialized by PresentationScope, at most one.
    struct Destination
    {
        IUnknown* color;
        IUnknown* depth;
        D3DVIEWPORT9 viewport;
    };

    struct GameInputs
    {
        IUnknown* textures[6];
        IUnknown* stream;
        UINT stride;
        unsigned pending;
        IUnknown* scaled;
        DWORD vertex, pixel, constants[5][4];
        bool edge, restoreVertex, restorePixel, restoreConstants;
        void Clear()
        {
            for (auto& input : textures) Release(input);
            Release(stream);
            Release(scaled);
            pending = 0;
        }
    };

    struct InterruptedFrame
    {
        IUnknown* color;
        IUnknown* depth;
        DWORD state;
        D3DVIEWPORT9 viewport;
        bool pendingEnd;
        RestoreProgress restored;
        Destination next;
        // Retained only on interruption. Closing a pane can release its
        // chain and scratch surfaces before the next cooperative Present.
        IUnknown *chain, *output, *row, *rowInput;
        GameInputs inputs;
        bool recovered, handedOff, dropEdges;
        DrawSettings settings;
        ChangedSettings changes;
    };
    static InterruptedFrame interrupted = {};

    // The client bindings can be completely restored even when the driver
    // refuses to delete their snapshot. Keep just the handle in that case.
    // Reapplying the block later would overwrite the next frame's bindings.
    static DWORD pendingRetirement;
    // A loss between BeginStateBlock and EndStateBlock can leave the
    // driver recording instead of applying subsequent state changes.
    static bool recordingPending;

    static HRESULT EndRecording(void* device, DWORD& token)
    {
        const auto hr = Call<EndStateBlock>(device, &token);
        if (SUCCEEDED(hr) || hr == static_cast<HRESULT>(0x8876086c)) recordingPending = false;
        return hr;
    }

    static HRESULT RetireBlock(void* device, DWORD token)
    {
        const auto result = Call<DeleteStateBlock>(device, token);
        // Never replay an invalid/unknown handle. A rejected release during
        // device loss can resume after a cooperative probe. A resource error
        // uses native presentation until teardown, with at most one block.
        pendingRetirement = (DeviceUnavailable(result) || LowMemory(result) || result == E_FAIL) ? token : 0;
        return result;
    }

    static void ReleaseSnapshot()
    {
        Release(interrupted.depth);
        Release(interrupted.color);
        Release(interrupted.next.depth);
        Release(interrupted.next.color);
        Release(interrupted.output);
        Release(interrupted.chain);
        Release(interrupted.row);
        Release(interrupted.rowInput);
        interrupted.inputs.Clear();
        interrupted = {};
    }

    static void DiscardInterruptedFrame(void* device)
    {
        // A reset or final release ends this handle's lifetime, regardless
        // of the driver's response. Never retry it on a replacement device.
        const auto token = interrupted.state ? interrupted.state : pendingRetirement;
        if (token) Call<DeleteStateBlock>(device, token);
        pendingRetirement = 0;
        recordingPending = false;
        ReleaseSnapshot();
    }

    static bool OtherDeviceDuringRecovery(void* device)
    {
        return (interrupted.state || recordingPending || rendererLost) && renderer != device;
    }

    static HRESULT ResumeInterruptedFrame(void* device);

    static void ClearSurfaces()
    {
        Clear(game);
        Clear(chat);
        Release(textureSurface);
        Release(texture);
    }

    static void ClearDevice(void* device)
    {
        if (renderer != device) return;
        DiscardInterruptedFrame(device);
        ClearSurfaces();
        if (rendererLost)
        {
            // A lost device's shader is reclaimed when the game releases it.
            Release(edges.directions);
            edges = {};
        }
        else ClearEdges(device);
        renderer = nullptr;
        rendererLost = restoreFailed = nativeOnly = false;
        checkMemoryAt = 0;
    }

    static void ObserveDeviceLoss(void* device, HRESULT result)
    {
        if (!device || !DeviceUnavailable(result)) return;
        // Fullscreen and native-size frames can lose the device before the
        // first scaled frame creates a pane. Track that device as well.
        if (!renderer) renderer = device;
        if (renderer != device)
        {
            if (!FindHold(device))
            {
                HoldDevice(device, false);
                ++deviceLosses;
                AradClientExitTrace::Record(AradClientExitTrace::ScaleFallback, static_cast<DWORD>(result));
            }
            return;
        }
        if (rendererLost) return;
        rendererLost = true;
        ++deviceLosses;
        // Preserve an in-flight target until we switch back to the
        // client's target. A Reset always discards both before the call.
        if (!interrupted.state) ClearSurfaces();
        AradClientExitTrace::Record(AradClientExitTrace::ScaleFallback, static_cast<DWORD>(result));
    }

    // Called inside PresentationScope before choosing a native or scaled
    // path. Never probe a failed Reset or let a sibling pane submit on loss.
    static bool PresentationBlocked(void* device)
    {
        if (const auto hold = FindHold(device))
        {
            if (hold->needsSuccessfulReset || Call<TestCooperativeLevel>(device) != S_OK) return true;
            ForgetHold(device);
            AradClientExitTrace::Record(AradClientExitTrace::ScaleResumed);
        }
        else if (NoFreeHold()) return true; // reserve capacity before calling an unknown device
        if (!device || renderer != device || (!rendererLost && !interrupted.state && !recordingPending)) return false;
        // A transient loss report can clear before the next frame. Resume
        // only on D3D_OK. DEVICELOST and DEVICENOTRESET both require the
        // client's usual recovery path, even when the sidebar is hidden.
        if (Call<TestCooperativeLevel>(device) != S_OK) return true;
        if (interrupted.state || pendingRetirement || recordingPending)
        {
            const auto result = ResumeInterruptedFrame(device);
            if (DeviceUnavailable(result))
            {
                ObserveDeviceLoss(device, result);
                return true;
            }
            if (interrupted.state || recordingPending) return true;
            if (FAILED(result)) nativeOnly = true;
            ClearSurfaces();
            if (nativeOnly) ClearEdges(device);
            restoreFailed = false;
        }
        rendererLost = false;
        AradClientExitTrace::Record(AradClientExitTrace::ScaleResumed);
        return false;
    }

    template <typename ResetCall>
    static HRESULT ResetWith(void* device, SwapChainParameters* parameters, ResetCall reset)
    {
        const DeviceTransition transition;
        const PresentationScope exclusive;
        if (!exclusive.entered || (NoFreeHold() && !FindHold(device)))
        {
            ++deferredResets;
            AradClientExitTrace::Record(AradClientExitTrace::ResetDeferred);
            return lostDevice;
        }
        AradClientExitTrace::Record(AradClientExitTrace::ResetBegin);
        const bool tracked = renderer == device;
        if (tracked)
        {
            DiscardInterruptedFrame(device);
            ClearSurfaces();
        }
        const HRESULT result = reset(device, parameters);
        if (FAILED(result)) HoldDevice(device, true);
        else ForgetHold(device);
        if (tracked)
        {
            rendererLost = FAILED(result);
            if (!rendererLost) ClearDevice(device);
        }
        AradClientExitTrace::Record(AradClientExitTrace::ResetEnd, static_cast<DWORD>(result));
        return result;
    }

    static HRESULT WINAPI ResetDevice(void* device, SwapChainParameters* parameters)
    {
        return ResetWith(device, parameters, Call<Reset, SwapChainParameters*>);
    }

    // The client's final release can itself be reached inside Present or
    // Reset. Transfer that last reference to the frame instead of deleting
    // the swap chain out from under it. Never wait inside a window callback.
    // Several windows can close in one callback. One slot left the second
    // device inside the driver and its failed-reset address in the hold list.
    // Reserve room for every tracked device and the active renderer. The
    // flag keeps the usual no-release Present path to one atomic load.
    static std::atomic<IUnknown*> retiring[ARRAYSIZE(holds) + 1]{};
    static std::atomic<bool> deferredRelease{false};

    static ULONG FinishRelease(IUnknown* device)
    {
        const DeviceTransition transition;
        ClearDevice(device);
        ForgetHold(device);
        const ULONG result = device->Release();
        AradClientExitTrace::Record(AradClientExitTrace::ReleaseEnd, result);
        return result;
    }

    static void DrainDeferredRelease()
    {
        while (deferredRelease.load() && !presenting.test_and_set())
        {
            // Clear the signal first. A producer racing this scan will set
            // it again and either this loop or the producer will drain it.
            deferredRelease.store(false);
            for (auto& slot : retiring)
                if (auto* device = slot.exchange(nullptr)) FinishRelease(device);
            presenting.clear();
        }
    }

    inline PresentationScope::~PresentationScope()
    {
        if (!entered) return;
        presenting.clear();
        DrainDeferredRelease();
    }

    static ULONG WINAPI ReleaseDevice(IUnknown* device)
    {
        const DeviceTransition transition;
        AradClientExitTrace::Record(AradClientExitTrace::ReleaseBegin);
        const PresentationScope exclusive;
        if (exclusive.entered) return FinishRelease(device);

        // Transfer the client's final reference as-is. Calling AddRef or
        // Release here would reenter the driver from a Reset callback.
        for (auto& slot : retiring)
        {
            IUnknown* empty = nullptr;
            if (!slot.compare_exchange_strong(empty, device)) continue;
            deferredRelease.store(true);
            DrainDeferredRelease(); // The outer frame may have already ended.
            return 0;
        }
        // All slots occupied. Preserve the caller's reference count contract.
        return device->Release();
    }

    static bool CreateTargetTexture(FrameCalls& calls, void* device, UINT width, D3DFORMAT format,
        IUnknown*& target, IUnknown*& surface)
    {
        constexpr size_t textureGetSurfaceLevel = 15; // IDirect3DTexture8::GetSurfaceLevel
        if (SUCCEEDED(calls.Run<CreateTexture>(device, width, textureHeight, 1u,
                DWORD{D3DUSAGE_RENDERTARGET}, format, D3DPOOL_DEFAULT, &target)) &&
            target && SUCCEEDED(calls.Run<textureGetSurfaceLevel>(target, 0u, &surface)) && surface)
            return true;
        Release(surface);
        Release(target);
        return false;
    }

    static bool Prepare(FrameCalls& calls, void* device, HWND window, const RECT& client, Output& output,
        const SurfaceDescription& backBuffer)
    {
        if (!textureSurface && !CreateTargetTexture(calls, device, textureWidth, backBuffer.format, texture, textureSurface))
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
        return SUCCEEDED(calls.Run<CreateAdditionalSwapChain>(device, &parameters, &output.chain)) && output.chain;
    }

    static bool UsesCoverage(const RECT& canvas, const RECT& client)
    {
        return client.right >= canvas.right && client.bottom >= canvas.bottom &&
            (client.right % canvas.right != 0 || client.bottom % canvas.bottom != 0);
    }

    static UINT RowWidth(LONG width)
    {
        UINT rowWidth = 1;
        while (rowWidth < static_cast<UINT>(width)) rowWidth *= 2;
        return rowWidth;
    }

    // Sizes have already passed WithinBudget. Budget the next swap chain,
    // shared canvas and possible coverage scratch buffer at four bytes/pixel.
    static ULONGLONG PendingTargets(const Output& output, const RECT& canvas, const RECT& client, ULONGLONG now)
    {
        ULONGLONG bytes = textureSurface ? 0 : 4ull * textureWidth * textureHeight;
        if (!output.chain) bytes += 4ull * client.right * client.bottom + 256; // includes the largest quad
        if ((!output.rowSurface || output.sourceWidth != canvas.right || output.sourceHeight != canvas.bottom) &&
            now >= output.coverageRetryAt && UsesCoverage(canvas, client) &&
            (FixedFunction() || now < edges.retryAt || !output.chain))
        {
            bytes += 4ull * RowWidth(client.right) * textureHeight;
            // CPU strips plus their cached, managed vertex buffers.
            bytes += 4ull * (client.right + client.bottom + 4) * sizeof(Vertex);
        }
        return bytes;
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

    static bool PrepareCoverage(FrameCalls& calls, void* device, const RECT& canvas, const RECT& client,
        D3DFORMAT format, Output& output)
    {
        if (output.rowSurface && output.sourceWidth == canvas.right && output.sourceHeight == canvas.bottom)
            return true;
        Release(output.rowSurface);
        Release(output.rowTexture);

        const UINT rowWidth = RowWidth(client.right);
        if (!CreateTargetTexture(calls, device, rowWidth, format, output.rowTexture, output.rowSurface))
            return false;
        try
        {
            PrepareStrip(output.columns, true, canvas.right, client.right, textureWidth,
                canvas.bottom, static_cast<float>(canvas.bottom) / textureHeight);
            // Align the vertical pass with the whole power-of-two row.
            // The viewport clips the unused tail. Interpolating only part
            // of a wide row can sample a fraction of the adjacent column.
            PrepareStrip(output.rows, false, canvas.bottom, client.bottom, textureHeight, rowWidth, 1.0f);
        }
        catch (const std::bad_alloc&)
        {
            calls.error = E_OUTOFMEMORY;
            Release(output.rowSurface);
            Release(output.rowTexture);
            return false;
        }
        output.sourceWidth = canvas.right;
        output.sourceHeight = canvas.bottom;
        return true;
    }

    static bool SetRasterState(FrameCalls& calls, void* device, LONG width, LONG height, DWORD vertexFormat, DWORD shader)
    {
        const D3DVIEWPORT9 viewport = {0, 0, static_cast<DWORD>(width), static_cast<DWORD>(height), 0, 1};
        if (FAILED(calls.Run<SetViewport>(device, &viewport)) ||
            FAILED(calls.Run<SetVertexShader>(device, vertexFormat)) ||
            FAILED(calls.Run<SetPixelShader>(device, shader)))
            return false;
        const D3DRENDERSTATETYPE disabled[] = {D3DRS_ZENABLE, D3DRS_STENCILENABLE, D3DRS_ALPHATESTENABLE,
            D3DRS_ALPHABLENDENABLE, D3DRS_FOGENABLE, D3DRS_CLIPPLANEENABLE};
        for (auto state : disabled)
            if (FAILED(calls.Run<SetRenderState>(device, state, DWORD{0}))) return false;
        return SUCCEEDED(calls.Run<SetRenderState>(device, D3DRS_MULTISAMPLEMASK, DWORD{0xffffffff})) &&
            SUCCEEDED(calls.Run<SetRenderState>(device, D3DRS_FILLMODE, D3DFILL_SOLID)) &&
            SUCCEEDED(calls.Run<SetRenderState>(device, D3DRS_CULLMODE, D3DCULL_NONE)) &&
            SUCCEEDED(calls.Run<SetRenderState>(device, D3DRS_COLORWRITEENABLE, DWORD{0xf})) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, DWORD{0}, D3DTSS_COLOROP, D3DTOP_SELECTARG1)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, DWORD{0}, D3DTSS_COLORARG1, DWORD{D3DTA_TEXTURE})) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, DWORD{0}, D3DTSS_ALPHAOP, D3DTOP_SELECTARG1)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, DWORD{0}, D3DTSS_ALPHAARG1, DWORD{D3DTA_TEXTURE})) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, DWORD{0}, D3DTSS_RESULTARG, DWORD{D3DTA_CURRENT})) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, DWORD{1}, D3DTSS_COLOROP, D3DTOP_DISABLE));
    }

    static bool BindTexture(FrameCalls& calls, void* device, DWORD slot, IUnknown* source,
        D3DTEXTUREFILTERTYPE filter, D3DTEXTUREADDRESS address = D3DTADDRESS_CLAMP)
    {
        // In D3D8 sampler states still belong to the texture stage.
        constexpr DWORD addressU = 13, addressV = 14, magFilter = 16, minFilter = 17, mipFilter = 18;
        if (FAILED(calls.Run<SetRenderState>(device, static_cast<D3DRENDERSTATETYPE>(D3DRS_WRAP0 + slot), DWORD{0})) ||
            FAILED(calls.Run<SetTexture>(device, slot, source))) return false;
        calls.textureSlots |= 1u << slot;
        return SUCCEEDED(calls.Run<SetTextureStageState>(device, slot, D3DTSS_TEXCOORDINDEX, slot)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, slot, D3DTSS_TEXTURETRANSFORMFLAGS, D3DTTFF_DISABLE)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, slot, addressU, address)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, slot, addressV, address)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, slot, magFilter, filter)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, slot, minFilter, filter)) &&
            SUCCEEDED(calls.Run<SetTextureStageState>(device, slot, mipFilter, D3DTEXF_NONE));
    }

    // DrawPrimitiveUP clears stream zero. After an interruption its null
    // binding is indistinguishable from a client unbind. A pane-owned strip
    // leaves an identifiable buffer and only needs uploading once per size.
    static bool DrawStrip(FrameCalls& calls, void* device, IUnknown*& buffer, const void* vertices, UINT count, UINT stride)
    {
        if (!buffer)
        {
            Surface pending;
            BYTE* data = nullptr;
            const UINT bytes = count * stride;
            if (FAILED(calls.Run<CreateVertexBuffer>(device, bytes, DWORD{D3DUSAGE_WRITEONLY}, DWORD{0},
                    D3DPOOL_MANAGED, &pending.value)) || !pending.value ||
                FAILED(calls.Run<11>(pending.value, 0u, bytes, &data, DWORD{0}))) return false;
            if (data) memcpy(data, vertices, bytes);
            if (FAILED(calls.Run<12>(pending.value)) || !data) return false;
            buffer = pending.value;
            pending.value = nullptr;
        }
        if (FAILED(calls.Run<SetStreamSource>(device, 0u, buffer, stride))) return false;
        calls.boundStream = &buffer;
        if (FAILED(calls.Run<BeginScene>(device))) return false;
        calls.pendingEnd = true;
        const auto draw = calls.Run<DrawPrimitive>(device, D3DPT_TRIANGLESTRIP, 0u, count - 2);
        // A device loss can interrupt either half of the pair. Only a
        // successful BeginScene by this scaler gives us a scene to close.
        if (DeviceUnavailable(draw) || FAILED(calls.Run<EndScene>(device))) return false;
        calls.pendingEnd = false;
        return SUCCEEDED(draw);
    }

    static bool DrawPass(FrameCalls& calls, void* device, IUnknown*& buffer, IUnknown* target, LONG width, LONG height, IUnknown* source,
        const Vertex* vertices, UINT count, D3DTEXTUREFILTERTYPE filter)
    {
        // The horizontal pass leaves its output as the render target. Unbind
        // that target before the vertical pass samples the same texture.
        if (FAILED(calls.Run<SetRenderTarget>(device, target, static_cast<IUnknown*>(nullptr))) ||
            !BindTexture(calls, device, 0, source, filter) ||
            !SetRasterState(calls, device, width, height, DWORD{D3DFVF_XYZRHW | D3DFVF_TEX1}, 0))
            return false;
        return DrawStrip(calls, device, buffer, vertices, count, sizeof(Vertex));
    }

    static bool PrepareEdges(FrameCalls& calls, void* device)
    {
        if (edges.directions) return true;
        // A managed texture survives a transient loss. Publish it only once
        // both rows have been written and unlocked. Keep a completed shader
        // across a retry instead of overwriting its handle with a new one.
        if (!edges.shader)
        {
            DWORD shader = 0;
            if (FAILED(calls.Run<CreatePixelShader>(device, static_cast<const DWORD*>(edgePixelShader), &shader)) ||
                !shader) return false;
            edges.shader = shader;
        }
        Surface pending, directions;
        if (FAILED(calls.Run<CreateTexture>(device, 2u, 2u, 1u, DWORD{0}, D3DFMT_A8R8G8B8, D3DPOOL_MANAGED,
                &pending.value)) || !pending.value) return false;
        D3DLOCKED_RECT lock = {};
        constexpr auto noRect = static_cast<const RECT*>(nullptr);
        if (FAILED(calls.Run<15>(pending.value, 0u, &directions.value)) || !directions.value ||
            FAILED(calls.Run<9>(directions.value, &lock, noRect, DWORD{0})))
            return false;
        if (!lock.pBits || lock.Pitch < 8)
        {
            calls.Run<10>(directions.value);
            return false;
        }
        for (int row = 0; row < 2; ++row)
        {
            auto* pixels = reinterpret_cast<DWORD*>(static_cast<BYTE*>(lock.pBits) + row * lock.Pitch);
            pixels[0] = D3DCOLOR_XRGB(0, row * 255, 0);
            pixels[1] = D3DCOLOR_XRGB(255, row * 255, 0);
        }
        if (FAILED(calls.Run<10>(directions.value))) return false;
        edges.directions = pending.value;
        pending.value = nullptr;
        return true;
    }

    static bool CopyFrame(FrameCalls& calls, void* device, IUnknown* backBuffer, const RECT& canvas, bool pad)
    {
        // The padded source uses one replicated row and column to clamp all
        // neighbor reads to this pane, including at the lower-right corner.
        const LONG width = canvas.right, height = canvas.bottom;
        const RECT bounds[] = {canvas, {width - 1, 0, width, height}, {0, height - 1, width, height},
            {width - 1, height - 1, width, height}};
        const POINT destinations[] = {{0, 0}, {width, 0}, {0, height}, {width, height}};
        return SUCCEEDED(calls.Run<CopyRects>(device, backBuffer, static_cast<const RECT*>(bounds),
            pad ? UINT{ARRAYSIZE(bounds)} : 1u, textureSurface, static_cast<const POINT*>(destinations)));
    }

    // Pixel centers map to (2*i+1)*source/(2*target). With the fraction
    // reduced, ties are possible only for an odd denominator. An even
    // numerator then ties at a texel edge, an odd one at a quadrant edge.
    // The tiled 2x2 lookup wraps at integers AND changes at half-texels.
    // Move each lookup with ties by at most half its nearest gap.
    struct SamplingBias { float texel, corner; };
    static SamplingBias EdgeBias(LONG source, LONG target)
    {
        LONG a = source, b = target;
        while (b)
        {
            const LONG remainder = a % b;
            a = b;
            b = remainder;
        }
        const LONG denominator = target / a;
        if (!(denominator & 1)) return {};
        const auto bounded = [](float gap) { return gap < 1.0f / 1024 ? gap : 1.0f / 1024; };
        const float halfGap = 0.5f / denominator;
        return {((source / a) & 1) ? 0.0f : bounded(halfGap), bounded(halfGap * 0.5f)};
    }

    static bool DrawEdges(FrameCalls& calls, void* device, IUnknown*& buffer, IUnknown* target, const RECT& canvas, const RECT& client)
    {
        struct EdgeVertex
        {
            float x, y, z, rhw;
            float u, v, cornerU, cornerV, leftU, leftV, topU, topV, bottomU, bottomV, rightU, rightV;
        };
        const float dx = 1.0f / textureWidth, dy = 1.0f / textureHeight;
        const auto biasX = EdgeBias(canvas.right, client.right), biasY = EdgeBias(canvas.bottom, client.bottom);
        const auto vertex = [dx,dy,biasX,biasY](LONG x, LONG y, LONG outputX, LONG outputY) -> EdgeVertex
        {
            const float u = (x + biasX.texel) * dx, v = (y + biasY.texel) * dy;
            return {outputX - 0.5f, outputY - 0.5f, 0, 1, u, v, x + biasX.corner, y + biasY.corner,
                u - dx, v, u, v - dy, u, v + dy, u + dx, v};
        };
        const EdgeVertex quad[] = {vertex(0, 0, 0, 0), vertex(canvas.right, 0, client.right, 0),
            vertex(0, canvas.bottom, 0, client.bottom), vertex(canvas.right, canvas.bottom, client.right, client.bottom)};
        for (DWORD slot = 0; slot < 5; ++slot)
            if (!BindTexture(calls, device, slot, texture, D3DTEXF_POINT)) return false;
        // Applying the client's state block between the game and chat
        // passes can leave the GPU using stale c0..c4 even after rebinding
        // this shader. Upload its five DEF values before each edge pass.
        static_assert(edgePixelShader[1] == 0x51 && edgePixelShader[25] == 0x51 &&
            edgePixelShader[26] == 0xa00f0004, "Expected the five leading edge shader constants");
        DWORD constants[5][4];
        for (unsigned i = 0; i < 5; ++i)
            for (unsigned j = 0; j < 4; ++j)
                constants[i][j] = edgePixelShader[3 + 6 * i + j];
        if (!BindTexture(calls, device, 5, edges.directions, D3DTEXF_POINT, D3DTADDRESS_WRAP) ||
            FAILED(calls.Run<SetRenderTarget>(device, target, static_cast<IUnknown*>(nullptr))) ||
            !SetRasterState(calls, device, client.right, client.bottom, DWORD{D3DFVF_XYZRHW | D3DFVF_TEX6}, edges.shader) ||
            FAILED(calls.Run<SetPixelShaderConstant>(device, DWORD{0}, static_cast<const void*>(constants), DWORD{5})))
            return false;
        return DrawStrip(calls, device, buffer, quad, ARRAYSIZE(quad), sizeof(EdgeVertex));
    }

    // Copying the source and allocating temporary textures do not change
    // the client's drawing state. Finish them before taking a snapshot.
    // Otherwise a lost device here can replay the previous room's textures
    // over the game's new bindings when it next calls Present.
    static ScaleMethod PrepareFrame(FrameCalls& calls, void* device, IUnknown* backBuffer,
        const RECT& canvas, const RECT& client, D3DFORMAT format, Output& output, ULONGLONG now)
    {
        const LONG width = canvas.right, height = canvas.bottom;
        if (!FixedFunction() && backBuffer && width < textureWidth && height < textureHeight &&
            client.right >= width && client.bottom >= height &&
            (client.right > width || client.bottom > height) && now >= edges.retryAt)
        {
            const bool ready = PrepareEdges(calls, device);
            if (ready && CopyFrame(calls, device, backBuffer, canvas, true))
                return ScaleMethod::EdgeReconstruction;
            if (calls.Fatal()) return ScaleMethod::None;
            ClearEdges(device);
            edges.retryAt = ~ULONGLONG{0};
            if (ready) return ScaleMethod::None;
        }
        if (backBuffer && !CopyFrame(calls, device, backBuffer, canvas, false)) return ScaleMethod::None;
        if (UsesCoverage(canvas, client) && now >= output.coverageRetryAt)
        {
            if (PrepareCoverage(calls, device, canvas, client, format, output))
                return ScaleMethod::PixelCoverage;
            output.coverageRetryAt = ~ULONGLONG{0};
            if (calls.Fatal()) return ScaleMethod::None;
        }
        return ScaleMethod::Point;
    }

    static ScaleMethod DrawFrame(FrameCalls& calls, void* device, ScaleMethod method, IUnknown* target,
        const RECT& canvas, const RECT& client, Output& output)
    {
        const LONG width = canvas.right, height = canvas.bottom;
        if (output.geometryPlan != method || output.canvasWidth != width || output.canvasHeight != height)
        {
            for (auto& buffer : output.geometry) Release(buffer);
            output.geometryPlan = method;
            output.canvasWidth = width;
            output.canvasHeight = height;
        }
        if (method == ScaleMethod::EdgeReconstruction)
        {
            if (DrawEdges(calls, device, output.geometry[0], target, canvas, client)) return method;
            if (!calls.Fatal() && !calls.pendingEnd)
            {
                calls.dropEdges = true;
            }
            return ScaleMethod::None;
        }
        if (method == ScaleMethod::PixelCoverage)
        {
            if (DrawPass(calls, device, output.geometry[0], output.rowSurface, client.right, height, texture,
                    output.columns.data(), static_cast<UINT>(output.columns.size()), D3DTEXF_LINEAR) &&
                DrawPass(calls, device, output.geometry[1], target, client.right, client.bottom, output.rowTexture,
                    output.rows.data(), static_cast<UINT>(output.rows.size()), D3DTEXF_LINEAR))
                return method;
            output.coverageRetryAt = ~ULONGLONG{0};
            return ScaleMethod::None;
        }
        if (method != ScaleMethod::Point) return ScaleMethod::None;
        const float x = client.right - 0.5f, y = client.bottom - 0.5f;
        const float u = static_cast<float>(width) / textureWidth, v = static_cast<float>(height) / textureHeight;
        const Vertex quad[] = {
            {-0.5f, -0.5f, 0, 1, 0, 0}, {x, -0.5f, 0, 1, u, 0},
            {-0.5f, y, 0, 1, 0, v}, {x, y, 0, 1, u, v}
        };
        return DrawPass(calls, device, output.geometry[0], target, client.right, client.bottom, texture, quad, ARRAYSIZE(quad), D3DTEXF_POINT)
            ? ScaleMethod::Point : ScaleMethod::None;
    }

    struct PresentationResult
    {
        ScaleMethod method = ScaleMethod::None;
        HRESULT error = E_FAIL;
        bool restoreFailed = false;
    };

    // Only retry work needed to give the client back its own drawing state.
    // A memory error still disables the scaler after recovery. Do not allocate
    // new resources here, and never send another state change after loss.
    template <size_t slot, typename... Args>
    static HRESULT RestoreState(FrameCalls& calls, void* device, Args... args)
    {
        HRESULT result = E_FAIL;
        for (unsigned i = 0; i < 3 && FAILED(result); ++i)
        {
            if (DeviceUnavailable(calls.error)) return calls.error;
            result = calls.Run<slot>(device, args...);
        }
        return result;
    }

    static HRESULT RestoreClientFrame(FrameCalls& calls, void* device, IUnknown* color, IUnknown* depth,
        DWORD saved, const D3DVIEWPORT9& viewport)
    {
        if (DeviceUnavailable(calls.error)) return calls.error;
        if (calls.pendingEnd)
        {
            // A rejected EndScene can leave the driver's scene open. A
            // later BeginScene then fails, even with a restored target.
            // A driver that already closed it returns INVALIDCALL on this
            // retry. Never submit a second draw or close a client scene.
            constexpr auto noActiveScene = static_cast<HRESULT>(0x8876086c);
            const auto result = calls.Run<EndScene>(device);
            if (FAILED(result) && result != noActiveScene) return result;
            calls.pendingEnd = false;
        }
        auto& done = calls.restored;
        HRESULT targets = done.targets ? S_OK : calls.Run<SetRenderTarget>(device, color, depth);
        done.targets = SUCCEEDED(targets);
        if (done.targets) done.partialDepth = false;
        // Reapplying the game bindings removes references to the temporary
        // textures. Retry a rejected target after that change, while the
        // original surfaces, state block and output chain are still alive.
        if (DeviceUnavailable(calls.error)) return calls.error;
        HRESULT bindings = done.bindings ? S_OK : calls.Run<ApplyStateBlock>(device, saved);
        done.bindings = SUCCEEDED(bindings);
        if (DeviceUnavailable(calls.error)) return calls.error;
        if (FAILED(targets))
        {
            targets = calls.Run<SetRenderTarget>(device, color, depth);
            if (DeviceUnavailable(calls.error)) return calls.error;
            if (FAILED(targets))
            {
                // A driver can reject the pair. D3D8 accepts a color-only
                // bind followed by a depth-only bind retaining that color.
                targets = calls.Run<SetRenderTarget>(device, color, static_cast<IUnknown*>(nullptr));
                if (SUCCEEDED(targets) && depth)
                {
                    targets = RestoreState<SetRenderTarget>(calls, device, static_cast<IUnknown*>(nullptr), depth);
                    done.partialDepth = FAILED(targets);
                }
            }
            done.targets = SUCCEEDED(targets);
        }
        if (FAILED(bindings))
        {
            bindings = RestoreState<ApplyStateBlock>(calls, device, saved);
            done.bindings = SUCCEEDED(bindings);
        }
        // SetRenderTarget resets the viewport. It must be restored last.
        const HRESULT view = RestoreState<SetViewport>(calls, device, &viewport);
        done.viewport = SUCCEEDED(view);
        if (DeviceUnavailable(calls.error)) return calls.error;
        return FAILED(targets) ? targets : FAILED(bindings) ? bindings : view;
    }

    // Record only the render states the scaler changes. An ALL block also
    // rewinds the index buffer, other streams and unrelated texture stages
    // that the game may have selected while recovering. Leave them alone.
    static HRESULT SavePipeline(void* device, ScaleMethod plan, GameInputs& inputs,
        DrawSettings& settings, DWORD& token)
    {
        const bool edge = plan == ScaleMethod::EdgeReconstruction;
        const DWORD count = edge ? ARRAYSIZE(inputs.textures) : 1;
        for (DWORD i = 0; i < count; ++i)
        {
            const auto hr = Call<GetTexture>(device, i, &inputs.textures[i]);
            if (FAILED(hr)) return hr;
        }
        auto hr = Call<GetStreamSource>(device, 0u, &inputs.stream, &inputs.stride);
        if (FAILED(hr)) return hr;
        inputs.edge = edge;
        hr = Call<GetVertexShader>(device, &inputs.vertex);
        if (FAILED(hr)) return hr;
        hr = Call<GetPixelShader>(device, &inputs.pixel);
        if (FAILED(hr)) return hr;
        if (edge)
        {
            hr = Call<GetPixelShaderConstant>(device, DWORD{0}, static_cast<void*>(inputs.constants), DWORD{5});
            if (FAILED(hr)) return hr;
        }
        hr = Call<BeginStateBlock>(device);
        if (FAILED(hr)) return hr;
        recordingPending = true;
        FrameCalls mask;
        mask.recording = &settings;
        if (SetRasterState(mask, device, 1, 1, D3DFVF_XYZRHW | D3DFVF_TEX1, 0))
        {
            const auto filter = plan == ScaleMethod::PixelCoverage ? D3DTEXF_LINEAR : D3DTEXF_POINT;
            for (DWORD i = 0; i < count; ++i)
                if (!BindTexture(mask, device, i, nullptr, filter,
                        edge && i == 5 ? D3DTADDRESS_WRAP : D3DTADDRESS_CLAMP)) break;
        }
        if (DeviceUnavailable(mask.error)) return mask.error;
        hr = EndRecording(device, token);
        if (FAILED(hr)) return hr;
        if (FAILED(mask.error)) return mask.error;
        if (!token) return E_FAIL;
        hr = settings.SaveOriginals(device);
        if (FAILED(hr)) return hr;
        return Call<CaptureStateBlock>(device, token);
    }

    // Shader handles and vertex formats are tied to the client's current
    // geometry. Do not replay a handle saved for a different mesh.
    template <size_t get, size_t set>
    static HRESULT RestoreProgram(void* device, bool resumed, bool& pending, DWORD scaled, DWORD original)
    {
        if (!pending) return S_OK;
        DWORD active = scaled;
        if (resumed)
        {
            const auto hr = Call<get>(device, &active);
            if (FAILED(hr)) return hr;
        }
        if (active == scaled && active != original)
        {
            const auto hr = Call<set>(device, original);
            if (FAILED(hr)) return hr;
        }
        pending = false;
        return S_OK;
    }

    static HRESULT RestorePrograms(void* device, GameInputs& inputs, bool resumed)
    {
        const DWORD format = D3DFVF_XYZRHW | (inputs.edge ? D3DFVF_TEX6 : D3DFVF_TEX1);
        auto hr = RestoreProgram<GetVertexShader, SetVertexShader>(device, resumed,
            inputs.restoreVertex, format, inputs.vertex);
        if (FAILED(hr)) return hr;
        hr = RestoreProgram<GetPixelShader, SetPixelShader>(device, resumed,
            inputs.restorePixel, inputs.edge ? edges.shader : 0, inputs.pixel);
        if (FAILED(hr) || !inputs.restoreConstants) return hr;
        if (resumed)
        {
            // A new draw can change individual registers between presents.
            DWORD current[5][4];
            hr = Call<GetPixelShaderConstant>(device, DWORD{0}, static_cast<void*>(current), DWORD{5});
            if (FAILED(hr)) return hr;
            for (DWORD i = 0; i < 5; ++i)
                if (!std::memcmp(current[i], &edgePixelShader[3 + 6 * i], sizeof(current[i])))
                {
                    hr = Call<SetPixelShaderConstant>(device, i, static_cast<const void*>(inputs.constants[i]), DWORD{1});
                    if (FAILED(hr)) return hr;
                }
        }
        else
        {
            hr = Call<SetPixelShaderConstant>(device, DWORD{0}, static_cast<const void*>(inputs.constants), DWORD{5});
            if (FAILED(hr)) return hr;
        }
        inputs.restoreConstants = false;
        return S_OK;
    }

    // A late client binding takes priority, including an explicit null.
    static HRESULT RestoreInputs(void* device, GameInputs& inputs, IUnknown* row, bool resumed)
    {
        const auto programs = RestorePrograms(device, inputs, resumed);
        if (FAILED(programs)) return programs;
        for (DWORD i = 0; i < ARRAYSIZE(inputs.textures); ++i)
        {
            const auto bit = 1u << i;
            if (!(inputs.pending & bit)) continue;
            if (resumed)
            {
                Surface current;
                const auto hr = Call<GetTexture>(device, i, &current.value);
                if (FAILED(hr)) return hr;
                if (!current.value || (current.value != texture && current.value != row &&
                                       current.value != edges.directions))
                {
                    inputs.pending &= ~bit;
                    continue;
                }
            }
            const auto hr = Call<SetTexture>(device, i, inputs.textures[i]);
            if (FAILED(hr)) return hr;
            inputs.pending &= ~bit;
        }
        if (inputs.scaled)
        {
            if (resumed)
            {
                Surface current;
                UINT stride = 0;
                const auto hr = Call<GetStreamSource>(device, 0u, &current.value, &stride);
                if (FAILED(hr)) return hr;
                if (current.value != inputs.scaled) return S_OK;
            }
            const auto hr = Call<SetStreamSource>(device, 0u, inputs.stream, inputs.stride);
            if (FAILED(hr)) return hr;
        }
        return S_OK;
    }

    // SetRenderTarget alone leaves a full-surface viewport. Distinguish
    // that intermediate state from a view explicitly set by a new scene.
    static HRESULT DefaultView(IUnknown* surface, const D3DVIEWPORT9& view)
    {
        if (view.X || view.Y || view.MinZ != 0 || view.MaxZ != 1) return S_FALSE;
        SurfaceDescription desc{};
        const HRESULT hr = Call<8>(surface, &desc);
        if (FAILED(hr)) return hr;
        return view.Width == desc.width && view.Height == desc.height ? S_OK : S_FALSE;
    }

    // Decide who owns the *current* surface, even if we did not make
    // it as far as restoring the original target before the interruption.
    static HRESULT CheckDestination(void* device)
    {
        auto& frame = interrupted;
        Surface active;
        HRESULT hr = Call<GetRenderTarget>(device, &active.value);
        if (FAILED(hr) || !active.value) return FAILED(hr) ? hr : E_FAIL;
        if (active.value == frame.output || active.value == frame.row) return S_OK;

        Surface depth;
        D3DVIEWPORT9 view{};
        hr = Call<GetDepthStencilSurface>(device, &depth.value);
        if (FAILED(hr) && hr != noDepthSurface) return hr;
        hr = Call<GetViewport>(device, &view);
        if (FAILED(hr)) return hr;
        // A successful color-only fallback also resets the viewport.
        // Complete the outstanding depth bind before accepting this pair.
        if (frame.restored.partialDepth && active.value == frame.color && !depth.value) return S_OK;
        if (active.value == frame.color && depth.value == frame.depth)
        {
            if (frame.restored.targets && !frame.restored.viewport)
            {
                hr = DefaultView(active.value, view);
                if (hr != S_FALSE) return hr;
            }
            frame.viewport = view;
            return S_OK;
        }
        // RestoreClientFrame reapplies the previous viewport. It may
        // exceed the new surface, so restore on the original target and
        // keep both surfaces until the handoff succeeds.
        if (!frame.restored.bindings)
        {
            hr = Call<SetRenderTarget>(device, frame.color, frame.depth);
            if (FAILED(hr)) return hr;
            frame.restored.targets = true;
        }
        Release(frame.next.color);
        Release(frame.next.depth);
        frame.next = {active.value, depth.value, view};
        active.value = depth.value = nullptr;
        frame.handedOff = frame.restored.bindings;
        if (frame.handedOff) frame.recovered = true;
        return S_OK;
    }

    static HRESULT FinishBindings(void* device)
    {
        if (!interrupted.restored.bindings)
        {
            const auto captured = interrupted.changes.Capture(device, interrupted.settings);
            if (FAILED(captured)) return captured;
        }
        FrameCalls recovery;
        recovery.pendingEnd = interrupted.pendingEnd;
        recovery.restored = interrupted.restored;
        const auto hr = RestoreClientFrame(recovery, device, interrupted.color, interrupted.depth,
            interrupted.state, interrupted.viewport);
        interrupted.pendingEnd = recovery.pendingEnd;
        interrupted.restored = recovery.restored;
        return hr;
    }

    // Once the old state block has been applied, only the handoff can
    // still be pending. A new destination chosen during another loss owns
    // its viewport and textures, even when a texture was explicitly cleared.
    static HRESULT FinishHandoff(void* device, bool retry)
    {
        auto& frame = interrupted;
        if (retry)
        {
            Surface active;
            auto hr = Call<GetRenderTarget>(device, &active.value);
            if (FAILED(hr) || !active.value) return FAILED(hr) ? hr : E_FAIL;
            if (active.value != (frame.handedOff ? frame.next.color : frame.color)) return S_OK;
            D3DVIEWPORT9 view{};
            hr = Call<GetViewport>(device, &view);
            if (FAILED(hr)) return hr;
            if (frame.handedOff)
            {
                hr = DefaultView(active.value, view);
                if (FAILED(hr)) return hr;
                if (hr == S_FALSE) return S_OK;
            }
            else if (view.X != frame.viewport.X || view.Y != frame.viewport.Y ||
                view.Width != frame.viewport.Width || view.Height != frame.viewport.Height ||
                view.MinZ != frame.viewport.MinZ || view.MaxZ != frame.viewport.MaxZ) return S_OK;
        }
        if (frame.next.color)
        {
            if (!frame.handedOff)
            {
                const auto hr = Call<SetRenderTarget>(device, frame.next.color, frame.next.depth);
                if (FAILED(hr)) return hr;
                frame.handedOff = true;
            }
            const auto hr = Call<SetViewport>(device, &frame.next.viewport);
            if (FAILED(hr)) return hr;
            Release(frame.depth);
            Release(frame.color);
            frame.color = frame.next.color;
            frame.depth = frame.next.depth;
            frame.viewport = frame.next.viewport;
            frame.next = {};
            frame.handedOff = false;
        }
        return S_OK;
    }

    static HRESULT ResumeInterruptedFrame(void* device)
    {
        if (recordingPending)
        {
            DWORD partial = 0;
            const auto hr = EndRecording(device, partial);
            if (FAILED(hr) && (recordingPending || DeviceUnavailable(hr))) return hr;
            if (partial) return RetireBlock(device, partial);
        }
        if (pendingRetirement) return RetireBlock(device, pendingRetirement);
        if (!interrupted.state) return S_OK;
        auto& frame = interrupted;
        const bool retry = frame.recovered;
        if (!retry)
        {
            HRESULT hr = CheckDestination(device);
            if (FAILED(hr)) return hr;
            if (!frame.recovered)
            {
                hr = FinishBindings(device);
                if (FAILED(hr)) return hr;
                frame.recovered = true;
            }
        }
        const auto settings = frame.changes.Restore(device);
        if (FAILED(settings)) return settings;
        const HRESULT handoff = FinishHandoff(device, retry);
        if (FAILED(handoff)) return handoff;
        const auto restoredInputs = RestoreInputs(device, frame.inputs, frame.rowInput, true);
        if (FAILED(restoredInputs)) return restoredInputs;
        // The back buffer may still be on the PresentPixels stack. Only
        // retire the swap chain after those references have unwound.
        const bool drop = frame.dropEdges;
        const auto retired = RetireBlock(device, interrupted.state);
        ReleaseSnapshot();
        if (drop && SUCCEEDED(retired)) RetireEdges(device);
        return retired;
    }

    static PresentationResult PresentPixels(void* device, HWND window, const RECT& canvas, const RECT& client,
        Output& output, ULONGLONG now)
    {
        constexpr size_t swapChainPresent = 3, swapChainGetBackBuffer = 4, surfaceGetDesc = 8;
        constexpr auto noRect = static_cast<const RECT*>(nullptr);
        constexpr auto noDirty = static_cast<const RGNDATA*>(nullptr);
        Surface source, target, previous, depth;
        SurfaceDescription description = {};
        if (!WithinBudget(canvas, client)) return {ScaleMethod::None, E_INVALIDARG};
        FrameCalls calls;
        if (FAILED(calls.Run<GetBackBuffer>(device, 0u, D3DBACKBUFFER_TYPE_MONO, &source.value)) ||
            !source.value || FAILED(calls.Run<surfaceGetDesc>(source.value, &description)) ||
            description.width < static_cast<UINT>(canvas.right) ||
            description.height < static_cast<UINT>(canvas.bottom) ||
            !Prepare(calls, device, window, client, output, description) ||
            FAILED(calls.Run<swapChainGetBackBuffer>(output.chain, 0u, D3DBACKBUFFER_TYPE_MONO, &target.value)) ||
            !target.value || FAILED(calls.Run<GetRenderTarget>(device, &previous.value)) || !previous.value)
            return {ScaleMethod::None, calls.Failure()};

        const auto plan = PrepareFrame(calls, device, source.value, canvas, client, description.format, output, now);
        if (plan == ScaleMethod::None) return {ScaleMethod::None, calls.Failure()};

        // Preserve the client's drawing state and both render surfaces.
        const HRESULT depthResult = Call<GetDepthStencilSurface>(device, &depth.value);
        if (FAILED(depthResult) && depthResult != noDepthSurface)
            return {ScaleMethod::None, depthResult};
        D3DVIEWPORT9 previousViewport = {};
        DWORD saved = 0;
        if (FAILED(calls.Run<GetViewport>(device, &previousViewport)))
            return {ScaleMethod::None, calls.Failure()};
        GameInputs inputs{};
        DrawSettings settings{};
        const auto capture = SavePipeline(device, plan, inputs, settings, saved);
        if (FAILED(capture))
        {
            inputs.Clear();
            if (saved)
            {
                if (DeviceUnavailable(capture)) pendingRetirement = saved;
                else
                {
                    const auto hr = RetireBlock(device, saved);
                    if (FAILED(hr)) return {ScaleMethod::None, hr, true};
                }
            }
            return {ScaleMethod::None, capture, recordingPending};
        }
        const auto method = DrawFrame(calls, device, plan, target.value, canvas, client, output);

        inputs.pending = calls.textureSlots;
        inputs.restoreVertex = calls.vertexSet;
        inputs.restorePixel = calls.pixelSet;
        inputs.restoreConstants = calls.constantsSet;
        if (calls.boundStream)
        {
            inputs.scaled = *calls.boundStream;
            *calls.boundStream = nullptr;
        }
        HRESULT restore = RestoreClientFrame(calls, device, previous.value, depth.value, saved, previousViewport);
        if (SUCCEEDED(restore))
        {
            restore = RestoreInputs(device, inputs, output.rowTexture, false);
            if (SUCCEEDED(restore) && calls.boundStream)
            {
                *calls.boundStream = inputs.scaled;
                inputs.scaled = nullptr;
            }
        }
        if (FAILED(restore))
        {
            // A cooperative driver can still reject all the target, state
            // or viewport retries. Discarding the saved state in that case
            // strands the game on the scaler's temporary render target.
            // Transfer the references returned by GetRenderTarget and
            // GetDepthStencilSurface. Do not capture a new state block on
            // top of the partially applied one. A healthy device can be
            // rebound now, before the game begins its next frame.
            interrupted = {previous.value, depth.value, saved, previousViewport, calls.pendingEnd, calls.restored};
            previous.value = depth.value = nullptr;
            // Transfer the chain together with the pane buffer so that a
            // window close cannot release the chain ahead of its buffer.
            interrupted.chain = output.chain;
            interrupted.output = target.value;
            interrupted.row = output.rowSurface;
            interrupted.rowInput = output.rowTexture;
            interrupted.inputs = inputs;
            interrupted.settings = settings;
            interrupted.dropEdges = calls.dropEdges;
            target.value = output.chain = output.rowSurface = output.rowTexture = nullptr;
            if (Call<TestCooperativeLevel>(device) == S_OK)
            {
                const auto resumed = ResumeInterruptedFrame(device);
                if (DeviceUnavailable(resumed)) return {ScaleMethod::None, resumed, true};
            }
            return {ScaleMethod::None, restore, true};
        }
        inputs.Clear();
        const HRESULT retired = RetireBlock(device, saved);
        if (calls.dropEdges && SUCCEEDED(retired)) RetireEdges(device);
        if (FAILED(retired)) return {ScaleMethod::None, retired, true};
        if (method == ScaleMethod::None || calls.Fatal()) return {ScaleMethod::None, calls.Failure()};
        const HRESULT result = Call<swapChainPresent>(output.chain, noRect, noRect, HWND{}, noDirty);
        return {SUCCEEDED(result) ? method : ScaleMethod::None, result};
    }

    static void UseNative(void* device, HRESULT reason, bool isChat, bool failedRestore)
    {
        // Avoid toggling between two swap chains every few seconds. Leave
        // recovery to the next successful Reset owned by the client.
        nativeOnly = true;
        restoreFailed = failedRestore;
        ++nativeFallbacks;
        AradClientExitTrace::Record(AradClientExitTrace::ScaleFallback,
            static_cast<DWORD>(reason), isChat, failedRestore);
        // Do not release a swap chain while the device is still drawing
        // into it. PresentationBlocked retires it after restoring the game.
        if (interrupted.state || recordingPending) return;
        ClearSurfaces();
        ClearEdges(device);
    }

    static bool PresentScaled(void* device, HWND window, const RECT& canvas, const RECT& client, bool isChat,
        HRESULT* unavailable = nullptr)
    {
        if (unavailable) *unavailable = S_OK;
        if (!device || InDeviceTransition()) return false;
        if (FindHold(device) || NoFreeHold() || (renderer == device && (rendererLost || interrupted.state || recordingPending)))
        {
            if (unavailable) *unavailable = lostDevice;
            return false;
        }
        if (OtherDeviceDuringRecovery(device) || !WithinBudget(canvas, client)) return false;
        if (renderer && renderer != device) ClearDevice(renderer);
        renderer = device;
        if (rendererLost || nativeOnly || restoreFailed) return false;
        const HRESULT cooperative = Call<TestCooperativeLevel>(device);
        if (FAILED(cooperative))
        {
            ObserveDeviceLoss(device, cooperative);
            if (rendererLost && unavailable) *unavailable = cooperative;
            return false;
        }
        const auto now = GetTickCount64();
        auto& output = isChat ? chat : game;
        if (output.window != window)
        {
            Clear(output);
            output.window = window;
        }
        // Resizing should neither cancel a pending retry nor continuously
        // probe a failed driver. A different window or device starts clean.
        if (output.useNativePane || now < output.retryAt) return false;
        if (output.width != client.right || output.height != client.bottom)
        {
            ReleaseTargets(output);
            output.width = client.right;
            output.height = client.bottom;
        }
        if (AddressSpaceTight(now, PendingTargets(output, canvas, client, now)))
        {
            UseNative(device, E_OUTOFMEMORY, isChat, false);
            return false;
        }
        const auto result = PresentPixels(device, window, canvas, client, output, now);
        SetMethod(output, result.method);
        if (result.method != ScaleMethod::None)
        {
            if (output.retrying) AradClientExitTrace::Record(AradClientExitTrace::ScaleResumed,
                static_cast<DWORD>(result.method), isChat);
            output.retrying = false;
            return true;
        }
        ObserveDeviceLoss(device, result.error);
        if (rendererLost)
        {
            if (unavailable) *unavailable = result.error;
            return false;
        }
        if (result.restoreFailed || LowMemory(result.error))
        {
            UseNative(device, result.error, isChat, result.restoreFailed);
            // Suppress native fallback too until the original state is bound.
            if ((interrupted.state || recordingPending) && unavailable) *unavailable = lostDevice;
            return false;
        }
        ReleaseTargets(output);
        if (output.retrying)
        {
            // The device is still cooperative and all client state was
            // restored. Retire just this pane, leaving its sibling intact.
            output.retrying = false;
            output.useNativePane = true;
            ++nativeFallbacks;
            AradClientExitTrace::Record(AradClientExitTrace::ScaleFallback,
                static_cast<DWORD>(result.error), isChat);
            return false;
        }
        output.retryAt = now + 500;
        AradClientExitTrace::Record(AradClientExitTrace::ScaleFallback, static_cast<DWORD>(result.error), isChat);
        output.retrying = true;
        return false;
    }
}
