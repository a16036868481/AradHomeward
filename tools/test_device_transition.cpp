// Reset/final Release can dispatch messages before returning to the caller.
#include "../setup/localization/WindowInput.h"
#include <cstdio>

static unsigned reentrantDeviceCalls;
static HRESULT WINAPI NativePresent(void*, const RECT*, const RECT*, HWND, const RGNDATA*)
{
    ++reentrantDeviceCalls;
    return S_OK;
}
static HRESULT WINAPI NativeReset(void* device, AradPixelPresentation::SwapChainParameters*)
{
    AradWindowInput::PresentFullFrame(device, nullptr, nullptr, nullptr, nullptr);
    return static_cast<HRESULT>(0x88760868); // Preserve the original device-lost result.
}
static ULONG WINAPI NativeRelease(void* device)
{
    AradWindowInput::PresentFullFrame(device, nullptr, nullptr, nullptr, nullptr);
    return 7;
}

int main()
{
    void* methods[16] = {};
    methods[2] = reinterpret_cast<void*>(&NativeRelease);
    methods[14] = reinterpret_cast<void*>(&NativeReset);
    methods[15] = reinterpret_cast<void*>(&NativePresent);
    void** device = methods;
    const auto reset = AradPixelPresentation::ResetDevice(&device, nullptr);
    const auto release = AradPixelPresentation::ReleaseDevice(reinterpret_cast<IUnknown*>(&device));
    std::printf("reentrant D3D calls=%u reset=0x%08lx release=%lu\n", reentrantDeviceCalls, reset, release);
    return reentrantDeviceCalls || reset != static_cast<HRESULT>(0x88760868) || release != 7 ? 1 : 0;
}
