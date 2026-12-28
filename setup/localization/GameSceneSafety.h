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

    // First Spine room changes: two different per-frame receivers were
    // observed in the reserved first 64 KiB (0x32bf/0x3698 and 0x1206).
    // Never retain pointers across a room teardown. Skip just the invalid
    // call for this frame, and let the client reload the receiver next frame.
    constexpr BYTE tickSignature[] = {
        0x8b,0x0d,0xd8,0x01,0x29,0x01,
        0x8b,0x01,0x57,0xff,0x50,0x34,0x8b,0x86,0xd4,0x08,0x00,0x00
    };
    constexpr BYTE drawSignature[] = {
        0x8b,0x0d,0x70,0x64,0x29,0x01,0x8b,0x40,0x08,
        0x8b,0x11,0x6a,0x00,0x6a,0x00,0x50,0xff,0x52,0x08,
        0x8b,0x0d,0xe0,0xea,0x28,0x01,0xc6,0x01,0x00,0xc3
    };
    static void *tickCall, *afterTick, *drawCall, *afterDraw;
    static bool tickReady, drawReady;
    static volatile LONG skippedTicks, skippedDraws;

    // A room can disappear after the client extracts its receiver. The old
    // low-address check alone accepted decommitted objects, stale vtables
    // and non-code method slots. Inspect only the two words used at this
    // call site. Never dispatch a probe call or cache an object across frames.
    static bool Accessible(ULONG_PTR address, bool code)
    {
        if (address < 0x10000) return false;
        MEMORY_BASIC_INFORMATION page;
        if (VirtualQuery(reinterpret_cast<const void*>(address), &page, sizeof(page)) != sizeof(page) ||
            page.State != MEM_COMMIT || (page.Protect & (PAGE_GUARD | PAGE_NOACCESS))) return false;
        const DWORD access = page.Protect & 0xff;
        if (code)
            return access == PAGE_EXECUTE || access == PAGE_EXECUTE_READ ||
                   access == PAGE_EXECUTE_READWRITE || access == PAGE_EXECUTE_WRITECOPY;
        const ULONG_PTR offset = address - reinterpret_cast<ULONG_PTR>(page.BaseAddress);
        return access && access != PAGE_EXECUTE && page.RegionSize >= sizeof(ULONG_PTR) &&
               offset <= page.RegionSize - sizeof(ULONG_PTR);
    }

    static bool ReadableDispatch(ULONG_PTR object, ULONG_PTR slot)
    {
        if (!Accessible(object, false)) return false;
        // The page may still be unmapped between a query and a load.
        // Handle only failed reads, never exceptions in a real game method.
        __try
        {
            const auto table = *reinterpret_cast<const volatile ULONG_PTR*>(object);
            if (table < 0x10000 || table > static_cast<ULONG_PTR>(-1) - slot ||
                !Accessible(table + slot, false)) return false;
            return Accessible(*reinterpret_cast<const volatile ULONG_PTR*>(table + slot), true);
        }
        __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ||
                  GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER
                                                               : EXCEPTION_CONTINUE_SEARCH)
        {
            return false;
        }
    }

    __declspec(noinline) static bool __cdecl CanDispatch(ULONG_PTR object, ULONG_PTR slot)
    {
        const DWORD error = GetLastError();
        const bool valid = ReadableDispatch(object, slot);
        SetLastError(error);
        return valid;
    }

    __declspec(naked) static void TickReceiver()
    {
        __asm
        {
            pushfd
            push eax
            push edx
            push ecx
            push 34h
            push ecx
            call CanDispatch
            add esp, 8
            test al, al
            pop ecx
            pop edx
            pop eax
            jz absent
            popfd
            jmp dword ptr [tickCall]
        absent:
            lock inc dword ptr [skippedTicks]
            popfd
            push edi  // function prologue also saves EDI within this call site
            jmp dword ptr [afterTick]
        }
    }

    __declspec(naked) static void DrawReceiver()
    {
        __asm
        {
            pushfd
            push eax
            push edx
            push ecx
            push 08h
            push ecx
            call CanDispatch
            add esp, 8
            test al, al
            pop ecx
            pop edx
            pop eax
            jz absent
            popfd
            jmp dword ptr [drawCall]
        absent:
            lock inc dword ptr [skippedDraws]
            popfd
            // No arguments pushed. Resume at the native end-of-frame cleanup.
            jmp dword ptr [afterDraw]
        }
    }

    static bool Matches(const BYTE* context, const BYTE* skip)
    {
        return !std::memcmp(context, contextSignature, sizeof(contextSignature)) &&
               !std::memcmp(skip, skipSignature, sizeof(skipSignature));
    }

    static volatile LONG skippedSceneCopies;

    // During a room change either pointer can be stale. Only guard the
    // two reads. A real zero is still a value that needs to be copied.
    __declspec(noinline) static bool __cdecl TryReadSceneValue(const BYTE* parent, DWORD* value)
    {
        const auto address = reinterpret_cast<ULONG_PTR>(parent);
        if (address >= 0x10000 && address <= static_cast<ULONG_PTR>(-1) - 0x3b)
        {
            __try
            {
                const auto child = *reinterpret_cast<const volatile ULONG_PTR*>(address + 0x38);
                if (child >= 0x10000 && child <= static_cast<ULONG_PTR>(-1) - 3)
                {
                    *value = *reinterpret_cast<const volatile DWORD*>(child);
                    return true;
                }
            }
            __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ||
                      GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER
                                                                   : EXCEPTION_CONTINUE_SEARCH)
            {
            }
        }
        InterlockedIncrement(&skippedSceneCopies);
        return false;
    }

    __declspec(naked) static void CopyContextValue()
    {
        __asm
        {
            pushfd
            push edx
            push ecx
            push 0
            mov ecx, esp
            push ecx
            push eax
            call TryReadSceneValue
            add esp, 8
            test al, al
            pop eax
            pop ecx
            pop edx
            jz absent
            popfd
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
    template<size_t N>
    static bool InstallReceiver(BYTE* start, const BYTE (&expected)[N], size_t offset,
                                size_t length, void* guard, void** original, void** resume)
    {
        if (offset + length >= N || std::memcmp(start, expected, N)) return false;
        auto site = start + offset;
        *resume = site + length;
        if (MH_CreateHook(site, guard, original) != MH_OK) return false;
        if (MH_EnableHook(site) == MH_OK) return true;
        MH_RemoveHook(site);
        return false;
    }

    static void InstallReceivers(BYTE* image)
    {
        tickReady = InstallReceiver(image + 0x516fd, tickSignature, 6, 6,
                                    &TickReceiver, &tickCall, &afterTick);
        drawReady = InstallReceiver(image + 0x7a9c12, drawSignature, 9, 10,
                                    &DrawReceiver, &drawCall, &afterDraw);
    }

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
