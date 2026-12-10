// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <windows.h>
#include <cstring>

namespace AradSceneSafety
{
    // A captured APC-room crash dereferenced a null child slot at 009BDAA7.
    // The native update already skips the same cached-context copy when its
    // parent is absent. Use that existing branch for an absent child too.
    constexpr BYTE contextSignature[] = {
        0x8b,0x80,0x80,0x00,0x00,0x00,0x85,0xc0,0x74,0x26,
        0x8b,0x40,0x38,0x8b,0x00,0x89,0x87,0x1c,0xa6,0x20,0x00
    };
    constexpr BYTE skipSignature[] = {0x8d,0x87,0xfc,0xa5,0x20,0x00};
    // The frame at 004585C8 can see an invalid context during a room change.
    // A zero field already tells the original client to skip this UI update.
    constexpr BYTE frameContextSignature[] = {
        0x8b,0x0d,0x6c,0x64,0x29,0x01,0x8b,0x41,0x20,0x85,0xc0,
        0x0f,0x84,0xda,0x00,0x00,0x00
    };
    static DWORD resumeContextCopy;
    static DWORD skipContextCopy;
    static DWORD resumeFrameContext;
    static bool ready;
    static bool frameContextReady;
    static volatile LONG skippedFrameContexts;

    static bool Matches(const BYTE* context, const BYTE* skip)
    {
        return !std::memcmp(context, contextSignature, sizeof(contextSignature)) &&
               !std::memcmp(skip, skipSignature, sizeof(skipSignature));
    }

    __declspec(naked) static void CopyContextValue()
    {
        __asm
        {
            pushfd
            mov eax, [eax + 38h]
            test eax, eax
            jz absent
            popfd
            mov eax, [eax]
            mov [edi + 20a61ch], eax
            jmp dword ptr [resumeContextCopy]
        absent:
            popfd
            jmp dword ptr [skipContextCopy]
        }
    }

    __declspec(noinline) static DWORD __cdecl ReadFrameContext(const BYTE* context)
    {
        const auto address = reinterpret_cast<ULONG_PTR>(context);
        if (address >= 0x10000 && address <= static_cast<ULONG_PTR>(-1) - 0x23)
        {
            __try
            {
                return *reinterpret_cast<const volatile DWORD*>(address + 0x20);
            }
            __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ||
                      GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER
                                                                   : EXCEPTION_CONTINUE_SEARCH)
            {
            }
        }
        InterlockedIncrement(&skippedFrameContexts);
        return 0;
    }

    __declspec(naked) static void ReadOptionalFrameContext()
    {
        __asm
        {
            push edx
            push ecx
            push ecx
            call ReadFrameContext
            add esp, 4
            pop ecx
            pop edx
            test eax, eax
            jmp dword ptr [resumeFrameContext]
        }
    }

#ifndef ARAD_SCENE_SAFETY_TEST
    static bool Install(BYTE* image)
    {
        if (!Matches(image + 0x5bda9a, image + 0x5bdaca)) return false;
        resumeContextCopy = reinterpret_cast<DWORD>(image + 0x5bdaaf);
        skipContextCopy = reinterpret_cast<DWORD>(image + 0x5bdaca);
        void* site = image + 0x5bdaa4;
        if (MH_CreateHook(site, reinterpret_cast<void*>(&CopyContextValue), nullptr) != MH_OK)
            return false;
        if (MH_EnableHook(site) == MH_OK) { ready = true; return true; }
        MH_RemoveHook(site);
        return false;
    }

    static bool InstallFrameContext(BYTE* image)
    {
        if (std::memcmp(image + 0x585c2, frameContextSignature, sizeof(frameContextSignature)))
            return false;
        auto site = image + 0x585c8;
        resumeFrameContext = reinterpret_cast<DWORD>(image + 0x585cd);
        if (MH_CreateHook(site, reinterpret_cast<void*>(&ReadOptionalFrameContext), nullptr) != MH_OK)
            return false;
        if (MH_EnableHook(site) == MH_OK) { frameContextReady = true; return true; }
        MH_RemoveHook(site);
        return false;
    }
#endif
}
