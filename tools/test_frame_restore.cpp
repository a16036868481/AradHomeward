// Force restore failures in a test-owned forwarding device, then read the real
// D3D8 back buffer. No desktop activation, game process or user input.
#include "../setup/localization/WindowInput.h"
#include <cstdio>
#include <tuple>
#include <cstring>

using namespace AradPixelPresentation;
namespace
{
void* slots[92 + 1] = {};
struct Probe
{
    void** table = slots;
    IUnknown* real;
    IUnknown* mainTarget;
    size_t failSlot;
    HRESULT error;
    unsigned remaining;
    unsigned attempts = 0;
    bool restoring = false;
    bool lost = false;
    unsigned callsAfterLoss = 0;
    bool canResume = false;
    unsigned retired = 0;
    unsigned nativeCalls = 0;
    unsigned rejectDeletes = 0;
    HRESULT deleteError = S_OK;
    DWORD token = 0;
    unsigned skip = 0;
    unsigned ends = 0;
    bool delivered = false;
    bool splitDepth = false;
    bool setup = false;
    bool waitForApply = false;
};

template <size_t slot, typename... Args>
static HRESULT WINAPI Forward(Probe* p, Args... args)
{
    if constexpr (slot == SetRenderTarget)
    {
        const auto [color, depth] = std::tie(args...);
        if (color == p->mainTarget) p->restoring = true;
        if (p->splitDepth && p->restoring && color)
            return depth ? E_FAIL : Call<slot>(p->real, args...);
    }
    if constexpr (slot == TestCooperativeLevel)
    {
        if (p->lost && !p->canResume) return p->error;
        p->lost = false;
    }
    if constexpr (slot == ApplyStateBlock) p->waitForApply = false;
    if (p->setup && !p->waitForApply && p->failSlot == slot && p->remaining)
    {
        --p->remaining;
        p->lost = true;
        return p->error;
    }
    if constexpr (slot == 53)
    {
        if (p->lost) ++p->callsAfterLoss;
        const auto hr = Call<slot>(p->real, args...);
        if (SUCCEEDED(hr)) p->token = *std::get<0>(std::tie(args...));
        return hr;
    }
    if constexpr (slot == CreateStateBlock)
    {
        const auto hr = Call<slot>(p->real, args...);
        if (SUCCEEDED(hr)) p->token = *std::get<1>(std::tie(args...));
        return hr;
    }
    if constexpr (slot == DeleteStateBlock)
    {
        if (!p->token || std::get<0>(std::tie(args...)) != p->token) return E_INVALIDARG;
        if (p->rejectDeletes)
        {
            --p->rejectDeletes;
            p->lost = DeviceUnavailable(p->deleteError);
            return p->deleteError;
        }
        const auto hr = Call<slot>(p->real, args...);
        if (SUCCEEDED(hr)) { ++p->retired; p->token = 0; }
        return hr;
    }
    else if (p->lost) ++p->callsAfterLoss;
    if constexpr (slot == EndScene) ++p->ends;
    // Exercise either the old immediate draw or the cached pane geometry.
    const bool draw = p->failSlot == DrawPrimitiveUP && slot == 70;
    if (!p->setup && (p->failSlot == slot || draw) && (draw || (p->restoring || slot == BeginScene || slot == DrawPrimitiveUP ||
        slot == EndScene || slot == CopyRects || slot == CreateTexture || slot == CreatePixelShader)))
    {
        if (++p->attempts > p->skip && p->remaining)
        {
            if constexpr (slot == EndScene)
                if (p->delivered && FAILED(Call<EndScene>(p->real))) return E_UNEXPECTED;
            --p->remaining;
            p->lost = DeviceUnavailable(p->error);
            return p->error;
        }
    }
    return Call<slot>(p->real, args...);
}

static HRESULT WINAPI NativeCall(Probe* p, const RECT*, const RECT*, HWND, const RGNDATA*)
{
    ++p->nativeCalls;
    return S_OK;
}

static ULONG WINAPI ReleaseProbe(Probe* p)
{
    return p->real->Release();
}

static void Configure()
{
    using U = IUnknown*;
    using D = DWORD;
#define ROUTE(slot, ...) slots[slot] = reinterpret_cast<void*>(&Forward<slot, __VA_ARGS__>)
    slots[2] = reinterpret_cast<void*>(&ReleaseProbe);
    slots[AradPixelPresentation::Present] = reinterpret_cast<void*>(&NativeCall);
    slots[TestCooperativeLevel] = reinterpret_cast<void*>(&Forward<TestCooperativeLevel>);
    slots[BeginScene] = reinterpret_cast<void*>(&Forward<BeginScene>);
    slots[EndScene] = reinterpret_cast<void*>(&Forward<EndScene>);
    ROUTE(CreateAdditionalSwapChain, SwapChainParameters*, U*);
    ROUTE(GetBackBuffer, UINT, D3DBACKBUFFER_TYPE, U*);
    ROUTE(23, UINT, D, D, D3DPOOL, U*);
    ROUTE(70, D3DPRIMITIVETYPE, UINT, UINT);
    ROUTE(CreateTexture, UINT, UINT, UINT, D, D3DFORMAT, D3DPOOL, U*);
    ROUTE(CopyRects, U, const RECT*, UINT, U, const POINT*);
    ROUTE(SetRenderTarget, U, U);
    ROUTE(GetRenderTarget, U*);
    ROUTE(GetDepthStencilSurface, U*);
    ROUTE(SetViewport, const D3DVIEWPORT9*);
    ROUTE(GetViewport, D3DVIEWPORT9*);
    ROUTE(SetRenderState, D3DRENDERSTATETYPE, D);
    slots[52] = reinterpret_cast<void*>(&Forward<52>);
    ROUTE(53, D*);
    ROUTE(55, D);
    ROUTE(ApplyStateBlock, D);
    ROUTE(DeleteStateBlock, D);
    ROUTE(CreateStateBlock, D3DSTATEBLOCKTYPE, D*);
    ROUTE(60, D, U*);
    ROUTE(SetTexture, D, U);
    ROUTE(SetTextureStageState, D, D, D);
    ROUTE(DrawPrimitiveUP, D3DPRIMITIVETYPE, UINT, const void*, UINT);
    ROUTE(51, D, D*);
    ROUTE(62, D, D, D*);
    ROUTE(77, D*);
    ROUTE(92, D, void*, D);
    ROUTE(SetVertexShader, D);
    ROUTE(83, UINT, U, UINT);
    ROUTE(84, UINT, U*, UINT*);
    ROUTE(85, U, UINT);
    ROUTE(86, U*, UINT*);
    ROUTE(CreatePixelShader, const DWORD*, D*);
    ROUTE(SetPixelShader, D);
    ROUTE(GetPixelShader, D*);
    ROUTE(DeletePixelShader, D);
    ROUTE(SetPixelShaderConstant, D, const void*, D);
#undef ROUTE
}

static bool Marker(IUnknown* device, IUnknown* back)
{
    constexpr DWORD color = 0xff4c91ea;
    if (FAILED(Call<36>(device, 0u, static_cast<const RECT*>(nullptr), DWORD{D3DCLEAR_TARGET},
            color, 1.0f, DWORD{0}))) return false;
    D3DLOCKED_RECT lock = {};
    if (FAILED(Call<9>(back, &lock, static_cast<const RECT*>(nullptr), DWORD{D3DLOCK_READONLY}))) return false;
    bool correct = lock.pBits && lock.Pitch >= 640 * 4 &&
        ((*reinterpret_cast<DWORD*>(static_cast<BYTE*>(lock.pBits) + 120 * lock.Pitch + 125 * 4) ^ color) & 0xffffff) == 0;
    return SUCCEEDED(Call<10>(back)) && correct;
}

// A driver may reject the paired bind, accept the color-only bind,
// then lose the device before accepting the depth buffer. This is our
// partial change, not a request to discard the game's depth buffer.
static bool RunSplitDepth(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned count = 0, errors = 0;
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    {
        {
            Surface color, saved, current;
            D3DVIEWPORT9 view{5,8,556,429,0.2f,0.98f}, actual{};
            if (FAILED(Call<GetRenderTarget>(device, &color.value)) || !color.value ||
                FAILED(Call<GetDepthStencilSurface>(device, &saved.value)) || !saved.value ||
                FAILED(Call<SetViewport>(device, &view))) return false;
            Probe p{slots, device, color.value, SetRenderTarget, error, 1};
            p.splitDepth = true;
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.callsAfterLoss) return false;
            p.canResume = true;
            p.splitDepth = false;
            if (PresentationBlocked(&p) || interrupted.state || p.retired != 1 || p.callsAfterLoss) return false;
            if (FAILED(Call<GetDepthStencilSurface>(device, &current.value)) || current.value != saved.value ||
                FAILED(Call<GetViewport>(device, &actual)) || std::memcmp(&actual, &view, sizeof(view))) ++errors;
            ClearDevice(&p);
        }
        auto params = initial;
        if (FAILED(Call<Reset>(device, &params))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++count;
    }
    std::printf("Split depth: %u cases, %u lost depth buffers or views\n", count, errors);
    return count == 4 && !errors;
}

static bool SolidTexture(IUnknown* source, unsigned size, DWORD color)
{
    Surface level;
    D3DLOCKED_RECT lock{};
    if (FAILED(Call<15>(source, 0u, &level.value)) || !level.value ||
        FAILED(Call<9>(level.value, &lock, static_cast<const RECT*>(nullptr), DWORD{0}))) return false;
    const bool valid = lock.pBits && lock.Pitch >= static_cast<int>(size * 4);
    if (valid)
        for (unsigned y = 0; y < size; ++y)
        {
            auto* row = reinterpret_cast<DWORD*>(static_cast<BYTE*>(lock.pBits) + y * lock.Pitch);
            for (unsigned x = 0; x < size; ++x) row[x] = color;
        }
    return SUCCEEDED(Call<10>(level.value)) && valid;
}

// Draw immediately, without repairing any device bindings in the test.
// A successful Present alone does not prove that the right texture reached
// the new surface. Read one pixel from the intended destination.
static bool CheckSample(IUnknown*, IUnknown*, D3DFORMAT, DWORD);

static bool RoomPixels(IUnknown* device, IUnknown* target, D3DFORMAT format, DWORD color)
{
    const Vertex quad[] = {{40,40,0.5f,1,0,0},{160,40,0.5f,1,1,0},
                           {40,180,0.5f,1,0,1},{160,180,0.5f,1,1,1}};
    if (FAILED(Call<BeginScene>(device))) return false;
    const auto draw = Call<DrawPrimitiveUP>(device, D3DPT_TRIANGLESTRIP, 2u,
                                            static_cast<const void*>(quad), UINT{sizeof(Vertex)});
    if (FAILED(Call<EndScene>(device)) || FAILED(draw)) return false;
    return CheckSample(device, target, format, color);
}

static bool CheckSample(IUnknown* device, IUnknown* target, D3DFORMAT format, DWORD color)
{
    Surface pixel;
    const RECT sample{85,105,86,106};
    const POINT origin{};
    D3DLOCKED_RECT lock{};
    if (FAILED(Call<27>(device, 1u, 1u, format, &pixel.value)) || !pixel.value ||
        FAILED(Call<CopyRects>(device, target, &sample, 1u, pixel.value, &origin)) ||
        FAILED(Call<9>(pixel.value, &lock, static_cast<const RECT*>(nullptr), DWORD{D3DLOCK_READONLY}))) return false;
    const bool match = lock.pBits && !((*static_cast<DWORD*>(lock.pBits) ^ color) & 0xffffff);
    return SUCCEEDED(Call<10>(pixel.value)) && match;
}

static bool WriteBuffer(IUnknown* buffer, const void* data, UINT size)
{
    BYTE* dst = nullptr;
    if (FAILED(Call<11>(buffer, 0u, size, &dst, DWORD{0})) || !dst) return false;
    std::memcpy(dst, data, size);
    return SUCCEEDED(Call<12>(buffer));
}

// A client can submit a new vertex format, shader or raster state before
// the next Present. Reusing the previous room's bindings can turn a valid
// draw black even with fresh textures and the correct destination.
static bool RunDrawChanges(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    struct Colored { float x, y, z, rhw; DWORD color; float u, v; };
    constexpr DWORD tint = 0xff279463, black = 0xff000000;
    constexpr DWORD layout = D3DFVF_XYZRHW | D3DFVF_DIFFUSE | D3DFVF_TEX1;
    constexpr DWORD other = D3DFVF_XYZRHW | D3DFVF_SPECULAR | D3DFVF_TEX1;
    const Colored quad[] = {{40,40,.5f,1,tint,0,0},{160,40,.5f,1,tint,1,0},
                            {40,180,.5f,1,tint,0,1},{160,180,.5f,1,tint,1,1}};
    // ps_1_1: mov r0, c0
    constexpr DWORD program[] = {0xffff0101, 1, 0x800f0000, 0xa0e40000, 0xffff};
    const float green[4] = {39/255.f, 148/255.f, 99/255.f, 1.f};
    const float dark[4] = {0,0,0,1};
    unsigned count = 0, formats = 0, writes = 0, stages = 0, shaders = 0, constants = 0, wrong = 0;
    enum Change { Format, WriteMask, Stage, Shader, Constant };
    for (auto change : {Format, WriteMask, Stage, Shader, Constant})
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (auto slot : {BeginScene, DrawPrimitiveUP, EndScene, SetRenderTarget, ApplyStateBlock, SetViewport})
    for (bool smaller : {false, true})
    {
        {
            Surface back, depth, next, target;
            FrameCalls calls;
            DWORD shader = 0;
            const bool programmable = change == Shader || change == Constant;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<GetDepthStencilSurface>(device, &depth.value)) ||
                !CreateTargetTexture(calls, device, 256u, initial.format, next.value, target.value) ||
                (programmable && FAILED(Call<CreatePixelShader>(device, program, &shader))) ||
                FAILED(Call<SetPixelShaderConstant>(device, 0u, change == Constant ? dark : green, 1u)) ||
                FAILED(Call<SetPixelShader>(device, change == Constant ? shader : 0u)) ||
                FAILED(Call<SetVertexShader>(device, change == Format ? other : layout)) ||
                FAILED(Call<SetRenderState>(device, D3DRS_CULLMODE, DWORD{D3DCULL_NONE})) ||
                FAILED(Call<SetRenderState>(device, D3DRS_ZENABLE, DWORD{0})) ||
                FAILED(Call<SetRenderState>(device, D3DRS_LIGHTING, DWORD{0})) ||
                FAILED(Call<SetRenderState>(device, D3DRS_TEXTUREFACTOR, black)) ||
                FAILED(Call<SetRenderState>(device, D3DRS_COLORWRITEENABLE, change == WriteMask ? 8u : 7u)) ||
                FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLOROP, D3DTOP_SELECTARG1)) ||
                FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLORARG1,
                    DWORD(change == Stage || change == Shader ? D3DTA_TFACTOR : D3DTA_DIFFUSE)))) return false;
            Probe p{slots, device, back.value, slot, error, 1};
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.callsAfterLoss) return false;
            p.canResume = true;
            auto dest = smaller ? target.value : back.value;
            if (FAILED(Call<SetRenderTarget>(device, dest, smaller ? nullptr : depth.value)) ||
                (change == Format && FAILED(Call<SetVertexShader>(device, layout))) ||
                (change == WriteMask && FAILED(Call<SetRenderState>(device, D3DRS_COLORWRITEENABLE, 7u))) ||
                (change == Stage && FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLORARG1, DWORD{D3DTA_DIFFUSE}))) ||
                (change == Shader && FAILED(Call<SetPixelShader>(device, shader))) ||
                (change == Constant && FAILED(Call<SetPixelShaderConstant>(device, 0u, green, 1u))) ||
                PresentationBlocked(&p) || interrupted.state || p.retired != 1 || p.callsAfterLoss) return false;
            DWORD gotLayout = 0, mask = 0, arg = 0, pixel = 0;
            float c[4]{};
            if (FAILED(Call<77>(device, &gotLayout)) || FAILED(Call<51>(device, D3DRS_COLORWRITEENABLE, &mask)) ||
                FAILED(Call<62>(device, 0u, D3DTSS_COLORARG1, &arg)) ||
                FAILED(Call<GetPixelShader>(device, &pixel)) || FAILED(Call<92>(device, 0u, c, 1u))) return false;
            formats += gotLayout != layout;
            writes += mask != 7;
            stages += arg != (change == Shader ? D3DTA_TFACTOR : D3DTA_DIFFUSE);
            shaders += pixel != shader;
            constants += std::memcmp(c, green, sizeof(c)) != 0;
            if (gotLayout != layout && gotLayout != other) return false;
            if (FAILED(Call<36>(device, 0u, static_cast<const RECT*>(nullptr), DWORD{D3DCLEAR_TARGET},
                    black, 1.0f, DWORD{0})) || FAILED(Call<BeginScene>(device)) ||
                FAILED(Call<DrawPrimitiveUP>(device, D3DPT_TRIANGLESTRIP, 2u, static_cast<const void*>(quad),
                    UINT{sizeof(Colored)})) || FAILED(Call<EndScene>(device))) return false;
            if (!CheckSample(device, dest, initial.format, tint)) ++wrong;
            if (FAILED(Call<SetRenderTarget>(device, back.value, depth.value)) ||
                FAILED(Call<SetPixelShader>(device, DWORD{0})) ||
                (shader && FAILED(Call<DeletePixelShader>(device, shader)))) return false;
            ClearDevice(&p);
        }
        auto params = initial;
        if (FAILED(Call<Reset>(device, &params))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++count;
    }
    std::printf("Draw changes: %u cases, %u stale formats, %u stale masks, %u stale stages, %u stale shaders, %u stale constants, %u wrong pixels\n",
        count, formats, writes, stages, shaders, constants, wrong);
    return count == 240 && !formats && !writes && !stages && !shaders && !constants && !wrong;
}

// Lose the device during the retry itself. Keep a newer edit while the
// original change is pending, or discard it safely on a real device reset.
static bool RunDrawRetries(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    constexpr DWORD oldLayout = D3DFVF_XYZRHW | D3DFVF_SPECULAR;
    constexpr DWORD newLayout = D3DFVF_XYZRHW | D3DFVF_DIFFUSE;
    unsigned count = 0, stale = 0;
    for (bool side : {false, true})
    for (auto slot : {51u, 62u, 50u, 63u, 77u, 89u, 76u, 88u, 91u, 92u, 40u, 54u})
    for (bool afterApply : {false, true})
    for (unsigned action = 0; action < 3; ++action)
    {
        // Interrupt the same getter on each side of ApplyStateBlock.
        if (afterApply && slot != 51 && slot != 62) continue;
        if (FixedFunction() && (slot == 88 || slot == 91 || slot == 92)) continue;
        Probe p{slots, device, nullptr, ApplyStateBlock, lostDevice, 1};
        {
            Surface back;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<SetVertexShader>(device, oldLayout)) ||
                FAILED(Call<SetRenderState>(device, D3DRS_COLORWRITEENABLE, 8u)) ||
                FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLORARG1, DWORD{D3DTA_TFACTOR}))) return false;
            p.mainTarget = back.value;
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != lostDevice ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            if (FAILED(Call<SetRenderState>(device, D3DRS_COLORWRITEENABLE, 7u)) ||
                FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLORARG1, DWORD{D3DTA_DIFFUSE}))) return false;
            p.failSlot = slot;
            p.remaining = 1;
            p.canResume = true;
            p.setup = true;
            p.waitForApply = afterApply;
            if (!PresentationBlocked(&p) || p.remaining || p.retired || p.callsAfterLoss) return false;
            p.canResume = false;
            if (!PresentationBlocked(&p) || p.retired || p.callsAfterLoss) return false;
            AradPixelPresentation::CloseWindow(side);
            if (action != 2)
            {
                p.canResume = true;
                if (action && (FAILED(Call<SetVertexShader>(device, newLayout)) ||
                    FAILED(Call<SetRenderState>(device, D3DRS_COLORWRITEENABLE, 3u)) ||
                    FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLORARG1, DWORD{D3DTA_CURRENT})))) return false;
                DWORD format = 0, mask = 0, arg = 0;
                if (PresentationBlocked(&p) || interrupted.state || p.retired != 1 || p.callsAfterLoss ||
                    FAILED(Call<77>(device, &format)) || FAILED(Call<51>(device, D3DRS_COLORWRITEENABLE, &mask)) ||
                    FAILED(Call<62>(device, 0u, D3DTSS_COLORARG1, &arg))) return false;
                if (format != (action ? newLayout : oldLayout) || mask != (action ? 3u : 7u) ||
                    arg != (action ? D3DTA_CURRENT : D3DTA_DIFFUSE)) ++stale;
                ClearDevice(&p);
            }
        }
        auto params = initial;
        if (FAILED(ResetWith(&p, &params, [&](void*, SwapChainParameters* x)
        {
            const auto hr = Call<Reset>(device, x);
            if (SUCCEEDED(hr)) p.lost = false;
            return hr;
        })) || renderer || p.retired != 1 || p.token || interrupted.state || p.callsAfterLoss) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++count;
    }
    std::printf("Draw retries: %u cases, %u stale changes\n", count, stale);
    return count == (FixedFunction() ? 66u : 84u) && !stale;
}

// Draw a layered background through a client vertex/index buffer. Changing
// the stream and its stride, the index offset or a secondary texture between
// loss and the next Present must not resurrect the previous room.
static bool RunLayers(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned count = 0, staleStreams = 0, staleIndices = 0, staleLayers = 0, badPixels = 0;
    constexpr DWORD before = 0xff000000, after = 0xff43b77d;
    constexpr DWORD fvf = D3DFVF_XYZRHW | D3DFVF_TEX1;
    constexpr UINT stride = sizeof(Vertex);
    const Vertex mesh[] = {{240,280,0.5f,1,0,0}, {40,40,0.5f,1,0,0},{160,40,0.5f,1,1,0},
                           {40,180,0.5f,1,0,1},{160,180,0.5f,1,1,1}, {240,280,0.5f,1,1,1}};
    const WORD indices[] = {0,1,2,3};
    // All old combinations are safe to draw but leave the sample black.
    struct OtherVertex { Vertex v; DWORD extra; };
    OtherVertex shifted[ARRAYSIZE(mesh)]{};
    for (UINT i = 0; i < ARRAYSIZE(mesh); ++i)
    {
        shifted[i].v = mesh[i];
        shifted[i].v.x += 182;
    }
    const WORD blank[] = {0,0,0,0};
    enum Change { Layer, Vertices, Indices, All };
    for (auto change : {Layer, Vertices, Indices, All})
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (auto slot : {BeginScene, DrawPrimitiveUP, EndScene, SetRenderTarget, ApplyStateBlock, SetViewport})
    for (bool smaller : {false, true})
    {
        {
            Surface back, depth, next, surface, old, fresh, vb, ib, oldVB, oldIB, stream, index, layer;
            FrameCalls calls;
            IUnknown* none = nullptr;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<GetDepthStencilSurface>(device, &depth.value)) || !depth.value ||
                !CreateTargetTexture(calls, device, 256u, initial.format, next.value, surface.value) ||
                FAILED(Call<23>(device, UINT{sizeof(mesh)}, DWORD{0}, fvf, D3DPOOL_MANAGED, &vb.value)) ||
                FAILED(Call<24>(device, UINT{sizeof(indices)}, DWORD{0}, D3DFMT_INDEX16, D3DPOOL_MANAGED, &ib.value)) ||
                FAILED(Call<23>(device, UINT{sizeof(shifted)}, DWORD{0}, fvf, D3DPOOL_MANAGED, &oldVB.value)) ||
                FAILED(Call<24>(device, UINT{sizeof(blank)}, DWORD{0}, D3DFMT_INDEX16, D3DPOOL_MANAGED, &oldIB.value)) ||
                !oldVB.value || !oldIB.value || !WriteBuffer(oldVB.value, shifted, sizeof(shifted)) ||
                !WriteBuffer(oldIB.value, blank, sizeof(blank)) ||
                !vb.value || !ib.value || !WriteBuffer(vb.value, mesh, sizeof(mesh)) ||
                !WriteBuffer(ib.value, indices, sizeof(indices)) ||
                FAILED(Call<CreateTexture>(device, 32u, 32u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &old.value)) || !old.value || !SolidTexture(old.value, 32, before) ||
                FAILED(Call<CreateTexture>(device, 16u, 16u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &fresh.value)) || !fresh.value || !SolidTexture(fresh.value, 16, after) ||
                FAILED(Call<SetTexture>(device, 0u, old.value)) ||
                FAILED(Call<SetTexture>(device, 1u, change == Layer || change == All ? old.value : fresh.value)) ||
                FAILED(Call<83>(device, 0u, change == Vertices || change == All ? oldVB.value : vb.value,
                    change == Vertices || change == All ? UINT{sizeof(OtherVertex)} : stride)) ||
                FAILED(Call<85>(device, change == Indices || change == All ? oldIB.value : ib.value,
                    change == Indices || change == All ? 0u : 1u)) ||
                FAILED(Call<SetVertexShader>(device, fvf)) ||
                FAILED(Call<SetRenderState>(device, D3DRS_CULLMODE, DWORD{D3DCULL_NONE})) ||
                FAILED(Call<SetRenderState>(device, D3DRS_ZENABLE, DWORD{0})) ||
                FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLOROP, D3DTOP_SELECTARG1)) ||
                FAILED(Call<SetTextureStageState>(device, 1u, D3DTSS_TEXCOORDINDEX, DWORD{0})) ||
                FAILED(Call<SetTextureStageState>(device, 1u, D3DTSS_COLORARG1, DWORD{D3DTA_TEXTURE})) ||
                FAILED(Call<SetTextureStageState>(device, 1u, D3DTSS_COLOROP, D3DTOP_SELECTARG1))) return false;
            Probe p{slots, device, back.value, slot, error, 1};
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            p.canResume = true;
            IUnknown* target = smaller ? surface.value : back.value;
            if (FAILED(Call<SetRenderTarget>(device, target, smaller ? none : depth.value)) ||
                ((change == Layer || change == All) && FAILED(Call<SetTexture>(device, 1u, fresh.value))) ||
                ((change == Vertices || change == All) && FAILED(Call<83>(device, 0u, vb.value, stride))) ||
                ((change == Indices || change == All) && FAILED(Call<85>(device, ib.value, 1u))) ||
                PresentationBlocked(&p) || interrupted.state || p.retired != 1 || p.callsAfterLoss) return false;
            UINT gotStride = 0, base = 0;
            if (FAILED(Call<84>(device, 0u, &stream.value, &gotStride)) ||
                FAILED(Call<86>(device, &index.value, &base)) ||
                FAILED(Call<GetTexture>(device, 1u, &layer.value))) return false;
            const bool vertices = stream.value == vb.value && gotStride == stride;
            const bool indexed = index.value == ib.value && base == 1;
            if (!vertices) ++staleStreams;
            if (!indexed) ++staleIndices;
            if (layer.value != fresh.value) ++staleLayers;
            if (FAILED(Call<36>(device, 0u, static_cast<const RECT*>(nullptr), DWORD{D3DCLEAR_TARGET},
                    before, 1.0f, DWORD{0})) || FAILED(Call<BeginScene>(device))) return false;
            if (!(vertices || (stream.value == oldVB.value && gotStride == sizeof(OtherVertex))) ||
                !(indexed || (index.value == oldIB.value && !base))) return false;
            if (FAILED(Call<71>(device, D3DPT_TRIANGLESTRIP, 0u, 4u, 0u, 2u))) return false;
            if (FAILED(Call<EndScene>(device))) return false;
            if (!CheckSample(device, target, initial.format, after)) ++badPixels;
            if (FAILED(Call<SetRenderTarget>(device, back.value, depth.value)) ||
                FAILED(Call<83>(device, 0u, none, 0u)) || FAILED(Call<85>(device, none, 0u)) ||
                FAILED(Call<SetTexture>(device, 0u, none)) || FAILED(Call<SetTexture>(device, 1u, none))) return false;
            ClearDevice(&p);
        }
        auto params = initial;
        if (FAILED(Call<Reset>(device, &params))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++count;
    }
    std::printf("Layers: %u cases, %u stale streams, %u stale indices, %u stale layers, %u wrong pixels\n",
        count, staleStreams, staleIndices, staleLayers, badPixels);
    return count == 192 && !staleStreams && !staleIndices && !staleLayers && !badPixels;
}

// Interrupt a binding read or write, then reuse the buffer, change only
// its interpretation, detach the layer, or tear the device down.
static bool RunLayerRetries(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned count = 0, stale = 0;
    for (bool side : {false, true})
    for (size_t slot : {60u, 84u, 61u, 83u, 54u, 40u})
    for (unsigned action = 0; action < 6; ++action)
    {
        Probe p{slots, device, nullptr, ApplyStateBlock, lostDevice, 1};
        {
            Surface back, layer, vb, ib, alt, buffer, index, current;
            IUnknown* none = nullptr;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<23>(device, 1024u, DWORD{0}, DWORD{0}, D3DPOOL_MANAGED, &vb.value)) ||
                FAILED(Call<23>(device, 1024u, DWORD{0}, DWORD{0}, D3DPOOL_MANAGED, &alt.value)) ||
                FAILED(Call<24>(device, 64u, DWORD{0}, D3DFMT_INDEX16, D3DPOOL_MANAGED, &ib.value)) ||
                FAILED(Call<CreateTexture>(device, 16u, 16u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &layer.value)) || !layer.value || !vb.value || !ib.value || !alt.value)
                return false;
            if (FAILED(Call<83>(device, 0u, vb.value, 24u))) return false;
            p.mainTarget = back.value;
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != lostDevice ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            AradPixelPresentation::CloseWindow(side);
            if (FAILED(Call<SetTexture>(device, 1u, layer.value)) ||
                (slot != 83 && FAILED(Call<83>(device, 0u, vb.value, 24u))) ||
                FAILED(Call<85>(device, ib.value, 1u))) return false;
            p.failSlot = slot;
            p.remaining = 1;
            p.attempts = 0;
            p.canResume = true;
            if (!PresentationBlocked(&p) || p.remaining || p.retired || p.callsAfterLoss) return false;
            p.canResume = false;
            if (!PresentationBlocked(&p) || p.retired || p.callsAfterLoss) return false;
            if (action < 4)
            {
                p.canResume = true;
                const bool clear = action == 3;
                auto stream = clear ? none : action == 1 ? alt.value : vb.value;
                auto ibuf = clear ? none : ib.value;
                auto image = clear ? none : layer.value;
                const UINT stride = clear ? 0 : action == 2 ? 32 : 24;
                const UINT offset = clear ? 0 : action == 2 ? 3 : 1;
                if (action && (FAILED(Call<83>(device, 0u, stream, stride)) ||
                    FAILED(Call<85>(device, ibuf, offset)) || FAILED(Call<SetTexture>(device, 1u, image)))) return false;
                UINT actual = 0, base = 0;
                if (PresentationBlocked(&p) || interrupted.state || pendingRetirement || p.retired != 1 ||
                    p.token || p.nativeCalls || p.callsAfterLoss || FAILED(Call<84>(device, 0u, &buffer.value, &actual)) ||
                    FAILED(Call<86>(device, &index.value, &base)) || FAILED(Call<GetTexture>(device, 1u, &current.value)))
                    return false;
                if (buffer.value != stream || index.value != ibuf || current.value != image ||
                    (!clear && (actual != stride || base != offset))) ++stale;
                if (FAILED(Call<83>(device, 0u, none, 0u)) || FAILED(Call<85>(device, none, 0u)) ||
                    FAILED(Call<SetTexture>(device, 1u, none)) || !Marker(device, back.value)) return false;
                ClearDevice(&p);
            }
        }
        if (action == 5)
        {
            device->AddRef();
            ReleaseDevice(reinterpret_cast<IUnknown*>(&p));
        }
        auto params = initial;
        if (FAILED(ResetWith(&p, &params, [&](void*, SwapChainParameters* x)
        {
            const auto hr = Call<Reset>(device, x);
            if (SUCCEEDED(hr)) p.lost = false;
            return hr;
        })) || renderer || p.retired != 1 || p.token || interrupted.state || p.callsAfterLoss) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++count;
    }
    std::printf("Layer retries: %u cases, %u stale bindings\n", count, stale);
    return count == 72 && !stale;
}

// Fail before the first draw, including in the middle of recording the
// render-state mask. Prove that the driver is out of record mode after
// either a cooperative retry or a real reset, and every token is retired.
static bool RunPipelineLoss(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned count = 0;
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (size_t slot : {52u, 53u, 55u, 50u, 63u, 51u, 62u, 84u, 60u, 23u, 83u, 61u, 77u, 89u, 76u, 88u, 92u, 91u})
    for (bool reset : {false, true})
    {
        if (FixedFunction() && (slot == 91 || slot == 92)) continue;
        Probe p{slots, device, nullptr, slot, error, 1};
        p.setup = true;
        const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
        HRESULT status = S_OK;
        if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
            !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
        AradPixelPresentation::CloseWindow(side);
        if (!reset)
        {
            p.canResume = true;
            if (slot == 50 || slot == 63 || slot == 53)
            {
                p.failSlot = 53;
                p.remaining = 1;
                if (!PresentationBlocked(&p) || p.remaining || p.retired || p.callsAfterLoss) return false;
            }
            if (PresentationBlocked(&p) || p.token || p.callsAfterLoss || p.nativeCalls || interrupted.state ||
                pendingRetirement || rendererLost || !PresentScaled(&p, window, canvas, size, side)) return false;
        }
        auto params = initial;
        if (FAILED(ResetWith(&p, &params, [&](void*, SwapChainParameters* x)
        {
            const auto hr = Call<Reset>(device, x);
            if (SUCCEEDED(hr)) p.lost = false;
            return hr;
        })) || renderer || p.token || interrupted.state || p.callsAfterLoss) return false;
        DWORD token = 0;
        if (FAILED(Call<52>(device)) || FAILED(Call<53>(device, &token)) || !token ||
            FAILED(Call<DeleteStateBlock>(device, token))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++count;
    }
    std::printf("Pipeline loss: %u cases, no open recordings or pending tokens\n", count);
    return count == (FixedFunction() ? 128u : 144u);
}

// A device can become cooperative between frames. The game has already
// chosen the next texture, target, depth buffer and viewport by the time
// Present is called. Check both the game back buffer and a smaller target.
static bool RunNextRoom(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0, staleTargets = 0, staleTextures = 0, staleViews = 0, dirtyStates = 0, badPixels = 0;
    constexpr DWORD before = 0xff94341c, after = 0xff287acf;
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (auto slot : {BeginScene, DrawPrimitiveUP, EndScene, SetRenderTarget, ApplyStateBlock, SetViewport})
    for (bool smaller : {false, true})
    for (bool changed : {false, true})
    {
        {
            Surface back, depth, next, surface, current, currentDepth, old, fresh, bound;
            FrameCalls calls;
            D3DVIEWPORT9 original{4,7,601,451,0.1f,0.8f};
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<GetDepthStencilSurface>(device, &depth.value)) || !depth.value ||
                !CreateTargetTexture(calls, device, 256u, initial.format, next.value, surface.value) ||
                FAILED(Call<CreateTexture>(device, 32u, 32u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &old.value)) || !old.value ||
                !SolidTexture(old.value, 32, before) ||
                FAILED(Call<SetTexture>(device, 0u, old.value)) ||
                FAILED(Call<SetVertexShader>(device, DWORD{D3DFVF_XYZRHW | D3DFVF_TEX1})) ||
                FAILED(Call<SetRenderState>(device, D3DRS_CULLMODE, DWORD{D3DCULL_NONE})) ||
                FAILED(Call<SetRenderState>(device, D3DRS_ZENABLE, DWORD{0})) ||
                FAILED(Call<SetTextureStageState>(device, 0u, D3DTSS_COLOROP, D3DTOP_SELECTARG1)) ||
                FAILED(Call<SetRenderState>(device, D3DRS_ALPHABLENDENABLE, DWORD{1})) ||
                FAILED(Call<SetViewport>(device, &original))) return false;
            Probe p{slots, device, back.value, slot, error, 1};
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            p.canResume = true;
            IUnknown* target = smaller ? surface.value : back.value;
            IUnknown* stencil = smaller ? nullptr : depth.value;
            D3DVIEWPORT9 view{3,6,245,300,0.1f,0.92f}, actual{};
            if (FAILED(Call<SetRenderTarget>(device, target, stencil)) ||
                FAILED(Call<SetViewport>(device, &view))) return false;
            if (changed && (FAILED(Call<CreateTexture>(device, 16u, 16u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &fresh.value)) || !fresh.value ||
                !SolidTexture(fresh.value, 16, after) ||
                FAILED(Call<SetTexture>(device, 0u, fresh.value)))) return false;
            if (PresentationBlocked(&p) || interrupted.state || pendingRetirement ||
                p.retired != 1 || p.nativeCalls || p.callsAfterLoss) return false;
            DWORD blend = 0, shader = 0;
            const auto depthResult = Call<GetDepthStencilSurface>(device, &currentDepth.value);
            if ((FAILED(depthResult) && depthResult != noDepthSurface) ||
                FAILED(Call<GetRenderTarget>(device, &current.value)) || FAILED(Call<GetViewport>(device, &actual)) ||
                FAILED(Call<60>(device, 0u, &bound.value)) ||
                FAILED(Call<51>(device, D3DRS_ALPHABLENDENABLE, &blend)) ||
                FAILED(Call<GetPixelShader>(device, &shader))) return false;
            if (current.value != target || currentDepth.value != stencil) ++staleTargets;
            if (bound.value != (changed ? fresh.value : old.value)) ++staleTextures;
            if (std::memcmp(&actual, &view, sizeof(actual))) ++staleViews;
            if (!blend || shader) ++dirtyStates;
            if (!RoomPixels(device, target, initial.format, changed ? after : before)) ++badPixels;
            if (FAILED(Call<BeginScene>(device)) || FAILED(Call<EndScene>(device)) ||
                FAILED(Call<SetRenderTarget>(device, back.value, depth.value)) || !Marker(device, back.value) ||
                FAILED(Call<SetTexture>(device, 0u, static_cast<IUnknown*>(nullptr)))) return false;
            ClearDevice(&p);
        }
        auto params = initial;
        if (FAILED(Call<Reset>(device, &params))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++cases;
    }
    std::printf("Next room: %u cases, %u stale targets, %u stale textures, %u stale views, %u dirty states, %u wrong pixels\n",
        cases, staleTargets, staleTextures, staleViews, dirtyStates, badPixels);
    return cases == 96 && !staleTargets && !staleTextures && !staleViews && !dirtyStates && !badPixels;
}

// Interrupt the transfer itself. Close the pane before resuming, then
// either finish, select a third destination, reset or release the device.
static bool RunRoomRetries(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0, wrongTargets = 0, wrongTextures = 0, wrongViews = 0;
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (size_t slot : {size_t(60), size_t(ApplyStateBlock), size_t(SetRenderTarget), size_t(SetViewport), size_t(SetTexture)})
    for (unsigned action = 0; action < 6; ++action)
    {
        Probe p{slots, device, nullptr, ApplyStateBlock, error, 1};
        {
            Surface back, depth, first, one, second, two, fresh, replacement, bound, current;
            FrameCalls calls;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<GetDepthStencilSurface>(device, &depth.value)) ||
                !CreateTargetTexture(calls, device, 256u, initial.format, first.value, one.value) ||
                !CreateTargetTexture(calls, device, 128u, initial.format, second.value, two.value) ||
                FAILED(Call<CreateTexture>(device, 16u, 16u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &fresh.value)) || !fresh.value) return false;
            // If a new texture is already bound, recovery must not write to
            // that slot. Exercise the setter failure on a genuine pending bind.
            if (slot == SetTexture && FAILED(Call<SetTexture>(device, 0u, fresh.value))) return false;
            p.mainTarget = back.value;
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            AradPixelPresentation::CloseWindow(side);
            D3DVIEWPORT9 view{2,3,235,370,0.1f,0.9f}, actual{};
            IUnknown* none = nullptr;
            if (FAILED(Call<SetRenderTarget>(device, one.value, none)) ||
                FAILED(Call<SetViewport>(device, &view)) ||
                (slot != SetTexture && FAILED(Call<SetTexture>(device, 0u, fresh.value)))) return false;
            p.failSlot = slot;
            p.remaining = 1;
            p.attempts = 0;
            p.skip = slot == SetRenderTarget || slot == SetViewport ? 1 : 0;
            p.canResume = true;
            if (!PresentationBlocked(&p) || p.remaining || p.retired || p.callsAfterLoss) return false;
            p.canResume = false;
            if (!PresentationBlocked(&p) || p.retired || p.callsAfterLoss) return false;
            if (action < 2 || action >= 4)
            {
                p.canResume = true;
                IUnknown* target = one.value;
                IUnknown* selected = fresh.value;
                if (action == 5)
                {
                    if (FAILED(Call<CreateTexture>(device, 32u, 32u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                            D3DPOOL_MANAGED, &replacement.value)) || !replacement.value ||
                        FAILED(Call<SetTexture>(device, 0u, replacement.value))) return false;
                    selected = replacement.value;
                }
                else if (action)
                {
                    target = action == 4 ? one.value : two.value;
                    selected = none;
                    view = {2,3,120,260,0,1};
                    if (FAILED(Call<SetRenderTarget>(device, target, none)) ||
                        FAILED(Call<SetViewport>(device, &view)) || FAILED(Call<SetTexture>(device, 0u, none))) return false;
                }
                if (PresentationBlocked(&p) || interrupted.state || pendingRetirement || p.retired != 1 ||
                    p.token || p.nativeCalls || p.callsAfterLoss || FAILED(Call<60>(device, 0u, &bound.value)) ||
                    FAILED(Call<GetRenderTarget>(device, &current.value)) || FAILED(Call<GetViewport>(device, &actual))) return false;
                if (current.value != target) ++wrongTargets;
                if (bound.value != selected) ++wrongTextures;
                if (std::memcmp(&actual, &view, sizeof(view))) ++wrongViews;
                if (FAILED(Call<SetRenderTarget>(device, back.value, depth.value)) || !Marker(device, back.value) ||
                    FAILED(Call<SetTexture>(device, 0u, none))) return false;
                ClearDevice(&p);
            }
        }
        if (action == 3)
        {
            device->AddRef();
            ReleaseDevice(reinterpret_cast<IUnknown*>(&p));
        }
        auto params = initial;
        if (FAILED(ResetWith(&p, &params, [&](void*, SwapChainParameters* x)
        {
            const auto hr = Call<Reset>(device, x);
            if (SUCCEEDED(hr)) p.lost = false;
            return hr;
        })) || renderer || p.retired != 1 || p.token || interrupted.state || p.callsAfterLoss) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++cases;
    }
    std::printf("Room retries: %u cases, %u stale targets, %u stale textures, %u stale views\n",
        cases, wrongTargets, wrongTextures, wrongViews);
    return cases == 120 && !wrongTargets && !wrongTextures && !wrongViews;
}

// A newly bound (smaller) game target has its own viewport. A retry of
// the remaining state block or viewport must not reselect the old target,
// or try to install a full-size viewport on the smaller surface.
static bool RunTargetChanges(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0, stale = 0, blocked = 0;
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (auto slot : {ApplyStateBlock, SetViewport})
    for (bool replaceTexture : {false, true})
    {
        {
            Surface back, depth, next, surface, current, fresh, bound;
            FrameCalls calls;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<GetDepthStencilSurface>(device, &depth.value)) ||
                !CreateTargetTexture(calls, device, 256u, initial.format, next.value, surface.value)) return false;
            Probe p{slots, device, back.value, slot, error, 1};
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            p.canResume = true;
            D3DVIEWPORT9 updated{3,6,245,300,0.1f,0.92f}, actual{};
            if (FAILED(Call<SetRenderTarget>(device, surface.value, static_cast<IUnknown*>(nullptr))) ||
                FAILED(Call<SetViewport>(device, &updated))) return false;
            if (replaceTexture &&
                (FAILED(Call<CreateTexture>(device, 32u, 32u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &fresh.value)) || !fresh.value ||
                 FAILED(Call<SetTexture>(device, 0u, fresh.value)))) return false;
            if (PresentationBlocked(&p) || interrupted.state || pendingRetirement || p.retired != 1) ++blocked;
            if (FAILED(Call<60>(device, 0u, &bound.value)) || bound.value != fresh.value ||
                FAILED(Call<GetRenderTarget>(device, &current.value)) || current.value != surface.value ||
                FAILED(Call<GetViewport>(device, &actual)) || std::memcmp(&updated, &actual, sizeof(actual))) ++stale;
            if (p.callsAfterLoss || p.nativeCalls ||
                FAILED(Call<SetRenderTarget>(device, back.value, depth.value)) || !Marker(device, back.value))
                return false;
            ClearDevice(&p);
        }
        auto params = initial;
        if (FAILED(Call<Reset>(device, &params))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++cases;
    }
    std::printf("Target changes: %u cases, %u stale targets or views, %u blocked frames\n",cases,stale,blocked);
    return cases == 16 && !stale && !blocked;
}

// A second interruption can happen between the old view and the new
// one. Recovery, Reset and final Release must all drop both references.
static bool RunHandoffs(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0;
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (unsigned action = 0; action < 3; ++action)
    {
        Probe p{slots, device, nullptr, ApplyStateBlock, error, 1};
        {
            Surface back, next, surface;
            FrameCalls calls;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                !CreateTargetTexture(calls, device, 256u, initial.format, next.value, surface.value)) return false;
            p.mainTarget = back.value;
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            HRESULT status = S_OK;
            if (PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            p.remaining = 1;
            p.canResume = true;
            if (FAILED(Call<SetRenderTarget>(device, surface.value, static_cast<IUnknown*>(nullptr))) ||
                !PresentationBlocked(&p) || p.remaining || p.retired || p.callsAfterLoss) return false;
            p.canResume = false;
            if (!PresentationBlocked(&p) || p.callsAfterLoss) return false;
            if (!action)
            {
                p.canResume = true;
                Surface current;
                if (PresentationBlocked(&p) || FAILED(Call<GetRenderTarget>(device, &current.value)) ||
                    current.value != surface.value || p.callsAfterLoss ||
                    FAILED(Call<SetRenderTarget>(device, back.value, static_cast<IUnknown*>(nullptr))) ||
                    !Marker(device, back.value)) return false;
                ClearDevice(&p);
            }
        }
        if (action == 2)
        {
            device->AddRef(); // keep the test fixture alive across the client's final release
            ReleaseDevice(reinterpret_cast<IUnknown*>(&p));
        }
        auto params = initial;
        if (FAILED(ResetWith(&p, &params, [&](void*, SwapChainParameters* x)
        {
            const auto hr = Call<Reset>(device, x);
            if (SUCCEEDED(hr)) p.lost = false;
            return hr;
        })) || renderer || p.callsAfterLoss || p.retired != 1 || p.token || interrupted.state) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++cases;
    }
    std::printf("Interrupted target changes: %u recoveries, resets and releases, refs stable at 1\n", cases);
    return cases == 12;
}

// Let the client bind its next texture after a transient device loss and
// before it asks us to present again. Losing an input copy or the final
// viewport write must not put the *old* background texture back into slot 0.
static bool RunFreshBindings(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0, textures = 0, views = 0, premature = 0;
    for (bool side : {false, true})
    for (auto error : {lostDevice, needsReset})
    for (auto slot : {CopyRects, CreateTexture, CreatePixelShader, SetViewport})
    {
        if (FixedFunction() && slot == CreatePixelShader) continue;
        const bool early = slot != SetViewport;
        {
            Surface back, fresh, bound;
            if (FAILED(Call<GetRenderTarget>(device, &back.value)) || !back.value ||
                FAILED(Call<CreateTexture>(device, 32u, 32u, 1u, DWORD{0}, D3DFMT_A8R8G8B8,
                    D3DPOOL_MANAGED, &fresh.value)) || !fresh.value) return false;
            Probe p{slots, device, back.value, slot, error, 1};
            // The first CreateTexture makes the shared canvas. The next one
            // creates the horizontal pass target or the shader direction map.
            if (slot == CreateTexture) p.skip = 1;
            const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
            D3DVIEWPORT9 oldView{5,7,600,450,0.15f,0.95f}, newView{8,9,570,459,0.2f,0.7f}, actual{};
            HRESULT status = S_OK;
            if (FAILED(Call<SetViewport>(device, &oldView)) ||
                PresentScaled(&p, window, canvas, size, side, &status) || p.remaining || status != error ||
                !PresentationBlocked(&p) || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
            p.canResume = true;
            if (FAILED(Call<SetTexture>(device, 0u, fresh.value)) ||
                (early && FAILED(Call<SetViewport>(device, &newView))) ||
                PresentationBlocked(&p) || rendererLost || interrupted.state || pendingRetirement ||
                p.token || p.nativeCalls || p.callsAfterLoss || FAILED(Call<60>(device, 0u, &bound.value)) ||
                FAILED(Call<GetViewport>(device, &actual))) return false;
            if (bound.value != fresh.value) ++textures;
            if (std::memcmp(&actual, early ? &newView : &oldView, sizeof(actual))) ++views;
            if (p.retired != (early ? 0u : 1u)) ++premature;
            if (FAILED(Call<BeginScene>(device)) || FAILED(Call<EndScene>(device)) ||
                !Marker(device, back.value) || FAILED(Call<SetTexture>(device, 0u, static_cast<IUnknown*>(nullptr))))
                return false;
            ClearDevice(&p);
        }
        auto params = initial;
        if (FAILED(Call<Reset>(device, &params))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++cases;
    }
    std::printf("Fresh bindings: %u cases, %u stale textures, %u wrong viewports, %u unnecessary snapshots\n",
        cases, textures, views, premature);
    return cases == (FixedFunction() ? 12u : 16u) && !textures && !views && !premature;
}

// Reject work before the driver receives it or report an error after the
// driver has already closed the scene. Exercise both passes of the Win10 path.
static bool RunScenePairs(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0;
    for (bool side : {false, true})
    for (unsigned pass = 0; pass < (FixedFunction() ? 2u : 1u); ++pass)
    for (auto error : {lostDevice, needsReset, E_FAIL, E_OUTOFMEMORY, noVideoMemory})
    for (auto slot : {DrawPrimitiveUP, EndScene})
    for (bool delivered : {false, true})
    {
        if (delivered && slot != EndScene) continue;
        Probe p{slots, device, nullptr, slot, error, 1};
        p.skip = pass;
        p.delivered = delivered;
        HRESULT unavailable = S_OK;
        const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
        if (PresentScaled(&p, window, canvas, size, side, &unavailable) || p.remaining) return false;
        if (DeviceUnavailable(error))
        {
            if (unavailable != error || !PresentationBlocked(&p) || p.retired) return false;
            p.canResume = true;
        }
        if (PresentationBlocked(&p) || p.retired != 1 || p.callsAfterLoss || p.nativeCalls ||
            interrupted.state || rendererLost || p.ends != pass + (slot == EndScene ? 2u : 1u)) return false;
        // Clear alone can succeed inside a stale scene. Also check that
        // the game can actually begin and finish the next frame.
        if (FAILED(Call<BeginScene>(device)) || FAILED(Call<EndScene>(device))) return false;
        {
            Surface back;
            if (FAILED(Call<GetBackBuffer>(device, 0u, D3DBACKBUFFER_TYPE_MONO, &back.value)) ||
                !Marker(device, back.value)) return false;
        }
        ClearDevice(&p);
        auto params = initial;
        if (FAILED(Call<Reset>(device, &params))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++cases;
    }
    std::printf("Scene pairs: %u draw and end errors, next game frame and pixels OK\n", cases);
    return cases == (FixedFunction() ? 60u : 30u);
}

static bool RunPendingScenes(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    const RECT canvas{0,0,640,480}, size{0,0,800,600};
    for (auto error : {lostDevice, E_FAIL})
    for (bool reset : {false, true})
    {
        Probe p{slots, device, nullptr, EndScene, error, 100};
        HRESULT unavailable = S_OK;
        if (PresentScaled(&p, window, canvas, size, false, &unavailable) ||
            unavailable != lostDevice || !interrupted.state || p.retired) return false;
        const auto saved = interrupted.state;
        for (unsigned i = 0; i < 3; ++i)
            if (AradWindowInput::PresentFullFrame(&p, nullptr, nullptr, window, nullptr) != lostDevice ||
                interrupted.state != saved || p.retired || p.nativeCalls || p.callsAfterLoss) return false;
        auto params = initial;
        if (reset)
        {
            if (FAILED(ResetWith(&p, &params, [&](void*, SwapChainParameters* x)
            {
                const auto hr = Call<Reset>(device, x);
                if (SUCCEEDED(hr)) p.lost = false;
                return hr;
            }))) return false;
        }
        else
        {
            p.remaining = 0;
            p.canResume = true;
        }
        const auto before = p.ends;
        if (PresentationBlocked(&p) || p.ends != before + (reset ? 0u : 1u) ||
            interrupted.state || p.retired != 1 || rendererLost || p.callsAfterLoss ||
            FAILED(Call<BeginScene>(device)) || FAILED(Call<EndScene>(device))) return false;
        ClearDevice(&p);
        if (FAILED(Call<Reset>(device, &params))) return false;
    }
    // A failed BeginScene must never be paired with a scaler EndScene.
    Probe client{slots, device, nullptr, BeginScene, E_FAIL, 1};
    if (FAILED(Call<BeginScene>(device)) || PresentScaled(&client, window, canvas, size, false) ||
        client.ends || FAILED(Call<EndScene>(device))) return false;
    ClearDevice(&client);
    auto params = initial;
    if (FAILED(Call<Reset>(device, &params))) return false;
    device->AddRef();
    std::puts("Scene ownership: prolonged interruptions, reset and client scene preserved");
    return device->Release() == 1 && !IsWindowVisible(window);
}

static bool Exercise(IUnknown* device, HWND window, size_t slot, HRESULT error, unsigned count, bool sidebar,
    bool immediate = false, Probe* continuous = nullptr, bool rejected = false)
{
    Surface original, previousDepth, texture0;
    float appConstants[20], after[20]{};
    for (int i = 0; i < 20; ++i) appConstants[i] = (i + 1) / 32.0f;
    if (!FixedFunction() && FAILED(Call<SetPixelShaderConstant>(device, DWORD{0},
            static_cast<const void*>(appConstants), DWORD{5}))) return false;
    D3DVIEWPORT9 vp{4, 6, 604, 456, 0.2f, 0.9f};
    if (FAILED(Call<GetRenderTarget>(device, &original.value)) || !original.value ||
        FAILED(Call<GetDepthStencilSurface>(device, &previousDepth.value)) || !previousDepth.value ||
        FAILED(Call<CreateTexture>(device, 16u, 16u, 1u, DWORD{0}, D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, &texture0.value)) ||
        FAILED(Call<SetTexture>(device, 0u, texture0.value)) ||
        FAILED(Call<SetViewport>(device, &vp))) return false;
    if (FAILED(Call<36>(device, 0u, static_cast<const RECT*>(nullptr), DWORD{D3DCLEAR_TARGET},
            DWORD{0xff100816}, 1.0f, DWORD{0}))) return false;
    Probe local{};
    auto& probe = continuous ? *continuous : local;
    probe = Probe{slots,device,original.value,slot,error,count};
    probe.canResume = immediate;
    HRESULT unavailable = S_OK;
    const RECT canvas{0,0,sidebar ? 332 : 640,480}, size{0,0,sidebar ? 415 : 800,600};
    const bool presented = PresentScaled(&probe, window, canvas, size, sidebar, &unavailable);
    bool sequenceOK = true;
    if (DeviceUnavailable(error))
    {
        sequenceOK = !presented && rendererLost && unavailable == error;
        const PresentationScope frame;
        if (!frame.entered) return false;
        if (immediate && count == 1 && probe.retired != 1) sequenceOK = false;
        if (!immediate)
        {
            for (unsigned i = 0; i < 3; ++i)
                if (!PresentationBlocked(&probe)) sequenceOK = false;
            probe.canResume = true;
        }
        // The device may disappear again on the first resume attempt.
        // A failed resume must keep the original snapshot intact.
        if (probe.remaining && (!PresentationBlocked(&probe) || !rendererLost || probe.retired))
            sequenceOK = false;
        if (PresentationBlocked(&probe) || rendererLost || probe.retired != 1 || probe.callsAfterLoss)
            sequenceOK = false;
    }
    if (rejected)
    {
        // A cooperative driver can reject every retry in the same frame.
        // Keep the first snapshot, and do not submit either pane until the
        // actual client state is restored. No reset between these attempts.
        sequenceOK = !presented && nativeOnly;
        if (!immediate)
        {
            sequenceOK = sequenceOK && unavailable == lostDevice && interrupted.state && !probe.retired;
            const auto token = interrupted.state;
            for (unsigned i = 0; i < 3; ++i)
            {
                HRESULT other = S_OK;
                if (PresentScaled(&probe, window, canvas, size, !sidebar, &other) || other != lostDevice ||
                    AradWindowInput::PresentFullFrame(&probe, nullptr, nullptr, window, nullptr) != lostDevice ||
                    interrupted.state != token || probe.retired || probe.nativeCalls)
                    sequenceOK = false;
            }
            probe.remaining = 0;
            if (AradWindowInput::PresentFullFrame(&probe, nullptr, nullptr, window, nullptr) != S_OK ||
                probe.nativeCalls != 1) sequenceOK = false;
        }
        else if (unavailable != S_OK) sequenceOK = false;
        if (interrupted.state || rendererLost || probe.retired != 1 || game.chain || chat.chain ||
            textureSurface || texture || edges.shader || edges.directions) sequenceOK = false;
    }
    // Query the original device, bypassing the test failure.
    Surface current, currentDepth, currentTexture;
    D3DVIEWPORT9 actual = {};
    const bool targetOK = SUCCEEDED(Call<GetRenderTarget>(device, &current.value)) && current.value == original.value;
    const bool depthOK = SUCCEEDED(Call<GetDepthStencilSurface>(device, &currentDepth.value)) &&
        currentDepth.value == previousDepth.value;
    const bool textureOK = SUCCEEDED(Call<60>(device, 0u, &currentTexture.value)) && currentTexture.value == texture0.value;
    const bool viewportOK = SUCCEEDED(Call<GetViewport>(device, &actual)) && !std::memcmp(&actual, &vp, sizeof(vp));
    const bool markerOK = targetOK && Marker(device, original.value);
    const bool constantsOK = FixedFunction() || (SUCCEEDED(Call<92>(device, DWORD{0},
        static_cast<void*>(after), DWORD{5})) && !std::memcmp(after, appConstants, sizeof(after)));
    bool ok = constantsOK && probe.attempts >= count + 1 && targetOK && depthOK && textureOK && viewportOK && markerOK;
    if (rejected)
        ok = sequenceOK && targetOK && depthOK && textureOK && viewportOK && markerOK && constantsOK;
    else if (DeviceUnavailable(error))
        ok = sequenceOK && !probe.remaining && targetOK && depthOK && textureOK && viewportOK && markerOK && constantsOK;
    else if (count && LowMemory(error))
        ok = ok && !presented && nativeOnly && !restoreFailed && !game.chain && !chat.chain;
    else ok = ok && presented && !nativeOnly;
    if (!ok) std::printf("FAIL pane=%s slot=%u hr=%08lx count=%u attempts=%u target=%d depth=%d texture=%d viewport=%d nextPixel=%d constants=%d scaled=%d\n",
        sidebar ? "chat" : "game", unsigned(slot), error, count, probe.attempts, targetOK, depthOK, textureOK, viewportOK, markerOK, constantsOK, presented);
    if (continuous)
    {
        // Reuse both the actual device and the same forwarding object.
        // A successful reset between iterations could hide stale state.
        for (bool pane : {sidebar, !sidebar})
        {
            const RECT nextCanvas{0, 0, pane ? 332 : 640, 480};
            const RECT nextSize{0, 0, pane ? 415 : 800, 600};
            if (!ok || !PresentScaled(&probe, window, nextCanvas, nextSize, pane, &unavailable) ||
                unavailable != S_OK || interrupted.state || rendererLost || !Marker(device, original.value))
                return false;
        }
        return probe.retired == 3 && SUCCEEDED(Call<SetTexture>(device, 0u, static_cast<IUnknown*>(nullptr)));
    }
    // Keep the next control independent, including when run on an old build.
    Call<SetRenderTarget>(device, original.value, previousDepth.value);
    Call<SetTexture>(device, 0u, static_cast<IUnknown*>(nullptr));
    ClearDevice(&probe);
    return ok;
}

static bool RunInterruptions(IUnknown* device, HWND window, const SwapChainParameters& initial, bool continuous)
{
    Probe shared{};
    unsigned frames = 0;
    for (unsigned cycle = 0; cycle < (continuous ? 8u : 1u); ++cycle)
    for (bool sidebar : {false, true})
    for (bool immediate : {false, true})
    for (auto slot : {BeginScene, SetRenderTarget, ApplyStateBlock, SetViewport})
    for (auto loss : {lostDevice, needsReset})
    for (unsigned count = 1; count <= (slot == BeginScene ? 1u : 2u); ++count)
    {
        ++frames;
        if (!Exercise(device, window, slot, loss, count, sidebar, immediate, continuous ? &shared : nullptr))
        {
            std::puts("Aborted before resetting a device with an incomplete restore.");
            return false;
        }
        if (continuous) continue;
        auto reset = initial;
        if (FAILED(Call<Reset>(device, &reset))) return false;
        device->AddRef();
        const auto refs = device->Release();
        if (refs != 1 || IsWindowVisible(window))
        {
            std::printf("Interrupted frame %u still holds %lu device refs\n", frames, refs);
            return false;
        }
    }
    if (!continuous)
    {
        std::printf("%u interrupted frames, 0 incomplete recoveries\n", frames);
        return frames == 56;
    }
    ClearDevice(&shared);
    device->AddRef();
    const auto refs = device->Release();
    std::printf("Without reset: %u interrupted frames, %u follow-up presents, refs stable at %lu\n",
        frames, 2 * frames, refs);
    return refs == 1 && frames == 448 && !IsWindowVisible(window);
}

static bool RunRejections(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0;
    for (bool immediate : {true, false})
    for (bool side : {false, true})
    for (auto slot : {SetRenderTarget, ApplyStateBlock, SetViewport})
    for (auto hr : {E_FAIL, E_OUTOFMEMORY, noVideoMemory, static_cast<HRESULT>(0x8876086c)})
    {
        // Reject the initial operation and all in-frame retries.
        const unsigned count = immediate ? (slot == ApplyStateBlock ? 4u : 3u) : 100u;
        if (!Exercise(device, window, slot, hr, count, side, immediate, nullptr, true)) return false;
        auto reset = initial;
        if (FAILED(Call<Reset>(device, &reset))) return false;
        device->AddRef();
        const ULONG refs = device->Release();
        if (refs != 1 || IsWindowVisible(window))
        {
            std::printf("Rejection %u still holds %lu device refs\n", cases + 1, refs);
            return false;
        }
        ++cases;
    }
    std::printf("%u exhausted retries, original pixels and bindings restored, refs stable at 1\n", cases);
    return cases == 48;
}

// Let the real driver create and restore the block, but reject retirement
// at the boundary. A retry must delete that same token without applying it
// over a new frame. Clean any leaked control token before the next case.
static bool RunRetirement(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0, orphaned = 0, submitted = 0, replayed = 0, failures = 0;
    for (bool side : {false, true})
    for (unsigned stage = 0; stage < 3; ++stage) // normal, immediate resume, delayed resume
    for (auto loss : {lostDevice, needsReset})
    for (unsigned rejects : {1u, 2u})
    {
        ++cases;
        Probe p{slots, device, nullptr, BeginScene, loss, stage ? 1u : 0u};
        p.canResume = stage == 1;
        p.rejectDeletes = rejects;
        p.deleteError = loss;
        HRESULT status = S_OK;
        bool ok = !PresentScaled(&p, window, {0,0,side ? 332 : 640,480}, {0,0,side ? 415 : 800,600},
            side, &status) && status == loss;
        auto present = [&]() { return AradWindowInput::PresentFullFrame(&p, nullptr, nullptr, window, nullptr); };
        p.canResume = false;
        if (present() != lostDevice || p.nativeCalls) ok = false;
        p.canResume = true;
        if (stage == 2 && present() != lostDevice) ok = false;
        // Set the viewport after the client bindings were restored. A pending
        // retirement must not reapply the older viewport on the next frame.
        D3DVIEWPORT9 stamp{7, 8, 568, 451, 0.1f, 0.75f}, actual{};
        if (FAILED(Call<SetViewport>(device, &stamp))) return false;
        if (rejects == 2 && present() != lostDevice) ok = false;
        submitted += p.nativeCalls;
        if (present() != S_OK || p.nativeCalls != 1 || p.retired != 1 ||
            p.rejectDeletes || p.callsAfterLoss || interrupted.state || rendererLost) ok = false;
        if (FAILED(Call<GetViewport>(device, &actual)) || std::memcmp(&stamp, &actual, sizeof(stamp))) ++replayed;
        {
            Surface back;
            if (FAILED(Call<GetBackBuffer>(device, 0u, D3DBACKBUFFER_TYPE_MONO, &back.value)) ||
                !back.value || !Marker(device, back.value)) return false;
        }
        if (p.token) ++orphaned;
        ClearDevice(&p);
        if (p.token && FAILED(Call<DeleteStateBlock>(device, p.token))) return false;
        auto reset = initial;
        if (FAILED(Call<Reset>(device, &reset))) return false;
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        if (!ok) ++failures;
    }
    std::printf("Retirement: %u cases, %u orphaned, %u premature presents, %u replayed, %u failures\n",
        cases, orphaned, submitted, replayed, failures);
    return cases == 24 && !orphaned && !submitted && !replayed && !failures;
}

// A reset or final release can arrive instead of the next healthy frame.
// The token belongs to the original device even when its address is reused.
static bool RunRetirementExit(IUnknown* device, HWND window, const SwapChainParameters& initial)
{
    unsigned cases = 0;
    for (bool side : {false, true})
    for (bool reset : {false, true})
    for (auto error : {lostDevice, needsReset, E_FAIL, E_OUTOFMEMORY, noVideoMemory})
    {
        Probe p{slots, device, nullptr, 0, error, 0};
        p.rejectDeletes = 1;
        p.deleteError = error;
        HRESULT hr = S_OK;
        const RECT canvas{0,0,side ? 332 : 640,480}, size{0,0,side ? 415 : 800,600};
        if (PresentScaled(&p, window, canvas, size, side, &hr) || !p.token || p.retired ||
            (DeviceUnavailable(error) ? hr != error : !nativeOnly)) return false;
        // Non-loss errors must permit native rendering without further
        // allocations or repeated attempts to retire a refused token.
        for (unsigned i = 0; i < 8; ++i)
            if (AradWindowInput::PresentFullFrame(&p, nullptr, nullptr, window, nullptr) !=
                (DeviceUnavailable(error) ? lostDevice : S_OK)) return false;
        if (p.retired || p.nativeCalls != (DeviceUnavailable(error) ? 0u : 8u)) return false;
        auto params = initial;
        if (reset)
            hr = ResetWith(&p, &params, [&](void*, SwapChainParameters* x) {
                return p.token ? E_FAIL : Call<Reset>(device, x);
            });
        else
        {
            device->AddRef();
            ReleaseDevice(reinterpret_cast<IUnknown*>(&p));
            if (p.token) return false;
            hr = Call<Reset>(device, &params);
        }
        if (FAILED(hr) || p.retired != 1 || p.token || renderer || nativeOnly || rendererLost) return false;
        p.lost = false;
        if (!PresentScaled(&p, window, canvas, size, side, &hr) || hr != S_OK || p.retired != 2 || p.token)
            return false;
        ClearDevice(&p);
        device->AddRef();
        if (device->Release() != 1 || IsWindowVisible(window)) return false;
        ++cases;
    }
    std::printf("Deferred retirement: %u reset/release and address reuse cases passed\n", cases);
    return cases == 20;
}

// A mode switch or shutdown can replace the next Present altogether.
static bool PendingTransition(IUnknown* device, HWND window, const SwapChainParameters& initial,
    bool reset, bool side, bool cooperative)
{
    Probe p{};
    {
        Surface color;
        if (FAILED(Call<GetRenderTarget>(device, &color.value))) return false;
        p = Probe{slots,device,color.value,SetRenderTarget,E_FAIL,100};
        HRESULT unavailable = S_OK;
        if (PresentScaled(&p, window, {0,0,side ? 332 : 640,480}, {0,0,side ? 415 : 800,600},
                side, &unavailable) || unavailable != lostDevice || !interrupted.state || p.retired) return false;
    }
    if (cooperative) p.remaining = 0;
    auto params = initial;
    HRESULT hr;
    if (reset)
        hr = ResetWith(&p, &params, [device](void*, SwapChainParameters* x){ return Call<Reset>(device, x); });
    else
    {
        device->AddRef(); // retain one reference to inspect the device after the client releases its own
        ReleaseDevice(reinterpret_cast<IUnknown*>(&p));
        hr = Call<Reset>(device, &params);
    }
    device->AddRef();
    const auto refs = device->Release();
    std::printf("Pending %s side=%d cooperative=%d result=%08lx refs=%lu retired=%u\n",
        reset ? "reset" : "release", side, cooperative, hr, refs, p.retired);
    return SUCCEEDED(hr) && refs == 1 && p.retired == 1 && !renderer && !interrupted.state &&
        !game.chain && !chat.chain && !textureSurface && !texture && !edges.directions &&
        !edges.shader && !IsWindowVisible(window);
}

// Keep a real device healthy and simulate an unavailable device at a specific
// point during restore. No real calls past the synthetic loss are permitted.
static bool Interrupted(IUnknown* device, size_t slot, HRESULT error)
{
    Surface color, depth;
    D3DVIEWPORT9 vp = {};
    DWORD token = 0;
    if (FAILED(Call<GetRenderTarget>(device, &color.value)) || !color.value ||
        FAILED(Call<GetDepthStencilSurface>(device, &depth.value)) ||
        FAILED(Call<GetViewport>(device, &vp)) ||
        FAILED(Call<CreateStateBlock>(device, D3DSBT_ALL, &token)) || !token)
        return false;
    FrameCalls calls;
    Probe probe{slots,device,color.value,slot,error,100};
    const HRESULT result = RestoreClientFrame(calls, &probe, color.value, depth.value, token, vp);
    if (FAILED(Call<DeleteStateBlock>(device, token))) return false;
    if (DeviceUnavailable(error))
        return result == error && probe.attempts == 1 && !probe.callsAfterLoss && calls.error == error;
    return result == error && probe.attempts >= 1 && probe.attempts <= 4;
}
}

int main()
{
    Configure();
    HWND window = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, L"STATIC", L"Restore test", WS_POPUP,
        0, 0, 640, 480, nullptr, nullptr, GetModuleHandleW(nullptr), nullptr);
    HMODULE runtime = LoadLibraryW(L"d3d8.dll");
    using Factory = IUnknown* (WINAPI*)(UINT);
    auto create = runtime ? reinterpret_cast<Factory>(GetProcAddress(runtime, "Direct3DCreate8")) : nullptr;
    Surface api, device;
    api.value = create ? create(220) : nullptr;
    if (!window || IsWindowVisible(window) || !api.value) return 2;
    SwapChainParameters initial = {640,480,D3DFMT_X8R8G8B8,1,D3DMULTISAMPLE_NONE,D3DSWAPEFFECT_COPY,
        window,TRUE,TRUE,D3DFMT_D16,1,0,0};
    if (FAILED(Call<15>(api.value, 0u, D3DDEVTYPE_HAL, window, DWORD{0x20}, &initial, &device.value))) return 3;
    if (!RunDrawChanges(device.value, window, initial)) return 24;
    if (!RunDrawRetries(device.value, window, initial)) return 25;
    if (!RunLayers(device.value, window, initial)) return 21;
    if (!RunLayerRetries(device.value, window, initial)) return 22;
    if (!RunPipelineLoss(device.value, window, initial)) return 23;
    if (!RunNextRoom(device.value, window, initial)) return 18;
    if (!RunRoomRetries(device.value, window, initial)) return 19;
    if (!RunSplitDepth(device.value, window, initial)) return 20;
    if (!RunFreshBindings(device.value, window, initial)) return 15;
    if (!RunTargetChanges(device.value, window, initial)) return 16;
    if (!RunHandoffs(device.value, window, initial)) return 17;
    if (!RunScenePairs(device.value, window, initial)) return 13;
    if (!RunPendingScenes(device.value, window, initial)) return 14;
    if (!RunRetirement(device.value, window, initial)) return 10;
    if (!RunRetirementExit(device.value, window, initial)) return 12;
    for (bool cooperative : {true, false})
        for (bool side : {false, true})
            for (bool reset : {true, false})
                if (!PendingTransition(device.value, window, initial, reset, side, cooperative)) return 9;
    if (!RunRejections(device.value, window, initial)) return 8;
    unsigned failures=0, cases=0;
    for (bool side : {false,true})
        for (auto slot : {SetRenderTarget,ApplyStateBlock,SetViewport})
            for (auto hr : {E_FAIL,E_OUTOFMEMORY,noVideoMemory})
                for (unsigned count : {0u,1u,2u})
                {
                    ++cases;
                    if (!Exercise(device.value,window,slot,hr,count,side)) ++failures;
                    auto reset = initial;
                    if (FAILED(Call<Reset>(device.value,&reset))) return 4;
                    device.value->AddRef();
                    if (device.value->Release()!=1 || IsWindowVisible(window)) return 5;
                }
    if (!RunInterruptions(device.value, window, initial, false) ||
        !RunInterruptions(device.value, window, initial, true)) return 7;
    for (auto slot : {SetRenderTarget,ApplyStateBlock,SetViewport})
        for (auto error : {lostDevice, needsReset, E_FAIL, E_OUTOFMEMORY, noVideoMemory})
            if (!Interrupted(device.value, slot, error)) return 6;
    std::puts("15 loss and persistent-error cases passed.");
    Release(device.value);
    Release(api.value);
    DestroyWindow(window);
    FreeLibrary(runtime);
    std::printf("%u restore cases, %u failures, refs stable at 1\n",cases,failures);
    return failures ? 1 : 0;
}
