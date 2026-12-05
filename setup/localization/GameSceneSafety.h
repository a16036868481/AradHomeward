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
    static DWORD resumeContextCopy;
    static DWORD skipContextCopy;
    static bool ready;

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
#endif
}
