// Exercise the actual x86 guard's present/missing branches and calling state.
#define ARAD_SCENE_SAFETY_TEST
#include "../setup/localization/GameSceneSafety.h"
#include <cassert>
#include <cstdio>
#include <memory>

static int branch;
__declspec(naked) static void NormalResume()
{
    __asm { mov branch, 1 }
    __asm { ret }
}
__declspec(naked) static void MissingResume()
{
    __asm { mov branch, 2 }
    __asm { ret }
}

static void Check(void* parent, BYTE* output, int expected)
{
    DWORD beforeStack, afterStack, beforeFlags, afterFlags, savedC, savedD, actual;
    branch = 0;
    __asm
    {
        mov eax, parent
        mov edi, output
        mov ecx, 45671234h
        mov edx, 12345678h
        stc
        mov beforeStack, esp
        pushfd
        pop beforeFlags
        call AradSceneSafety::CopyContextValue
        pushfd
        pop afterFlags
        mov savedC, ecx
        mov savedD, edx
        mov actual, eax
        mov afterStack, esp
    }
    assert(branch == expected);
    assert(savedC == 0x45671234 && savedD == 0x12345678);
    assert(actual == (expected == 1 ? *reinterpret_cast<DWORD*>(output + 0x20a61c) : 0));
    assert(beforeStack == afterStack);
    assert((beforeFlags & 0x8d5) == (afterFlags & 0x8d5));
}

static void CheckFrameContext(const void* context, DWORD expected)
{
    DWORD beforeStack, afterStack, actual, restoredContext, restoredEdx, flags;
    __asm
    {
        mov ecx, context
        mov edx, 12345678h
        mov beforeStack, esp
        call AradSceneSafety::ReadOptionalFrameContext
        pushfd
        pop flags
        mov afterStack, esp
        mov actual, eax
        mov restoredContext, ecx
        mov restoredEdx, edx
    }
    assert(beforeStack == afterStack);
    assert(restoredContext == reinterpret_cast<DWORD>(context) && restoredEdx == 0x12345678);
    assert(actual == expected);
    assert(((flags & 0x40) != 0) == (expected == 0));
}

__declspec(naked) static void AbsentTick()
{
    __asm { pop edi }
    __asm { jmp MissingResume }
}

static void CheckReceiver(void (*guard)(), DWORD receiver, int expected)
{
    DWORD spBefore, spAfter, actualReceiver, saved, beforeFlags, afterFlags;
    branch = 0;
    __asm
    {
        mov spBefore, esp
        mov edi, 12345678h
        mov ecx, receiver
        cmp ecx, ecx
        pushfd
        pop beforeFlags
        call guard
        pushfd
        pop afterFlags
        mov actualReceiver, ecx
        mov saved, edi
        mov spAfter, esp
    }
    assert(spBefore == spAfter && actualReceiver == receiver && saved == 0x12345678);
    assert(beforeFlags == afterFlags && branch == expected);
}

int main()
{
    using namespace AradSceneSafety;
    tickCall = drawCall = &NormalResume;
    afterTick = &AbsentTick;
    afterDraw = &MissingResume;
    for (auto guard : { &TickReceiver, &DrawReceiver })
    {
        for (auto value : { 0, 0x1206, 0x32bf, 0x3698, 0xffff })
            CheckReceiver(guard, value, 2);
        CheckReceiver(guard, 0x10000, 1);
        CheckReceiver(guard, 0x80000000u, 1);
    }
    assert(skippedTicks == 5 && skippedDraws == 5);
    std::puts("Room transition guards: observed low receivers, bounds, stack, EDI and flags passed");
    AradSceneSafety::resumeContextCopy = reinterpret_cast<DWORD>(&NormalResume);
    AradSceneSafety::skipContextCopy = reinterpret_cast<DWORD>(&MissingResume);
    BYTE parent[0x3c] = {};
    auto output = std::make_unique<BYTE[]>(0x20a624);
    auto& cached = *reinterpret_cast<DWORD*>(output.get() + 0x20a61c);
    cached = 0x12345678;
    Check(parent, output.get(), 2);
    assert(cached == 0x12345678);
    DWORD value = 0x87654321;
    *reinterpret_cast<DWORD**>(parent + 0x38) = &value;
    Check(parent, output.get(), 1);
    assert(cached == value);
    value = 0;
    Check(parent, output.get(), 1);
    assert(cached == 0);
    BYTE signature[sizeof(AradSceneSafety::contextSignature)];
    std::memcpy(signature, AradSceneSafety::contextSignature, sizeof(signature));
    assert(AradSceneSafety::Matches(signature, AradSceneSafety::skipSignature));
    signature[1] ^= 1;
    assert(!AradSceneSafety::Matches(signature, AradSceneSafety::skipSignature));
    AradSceneSafety::resumeFrameContext = reinterpret_cast<DWORD>(&NormalResume);
    DWORD frameContext[9] = {};
    CheckFrameContext(frameContext, 0);
    frameContext[8] = 0x56781234;
    CheckFrameContext(frameContext, frameContext[8]);
    CheckFrameContext(nullptr, 0);
    CheckFrameContext(reinterpret_cast<void*>(0x479c), 0);
    void* inaccessible = VirtualAlloc(nullptr, 4096, MEM_RESERVE | MEM_COMMIT, PAGE_NOACCESS);
    assert(inaccessible);
    CheckFrameContext(inaccessible, 0);
    cached = 0x24681357;
    for (auto stale : { DWORD{0}, DWORD{0x1234}, reinterpret_cast<DWORD>(inaccessible), DWORD{0xffffffff} })
    {
        Check(reinterpret_cast<void*>(stale), output.get(), 2);
        *reinterpret_cast<DWORD*>(parent + 0x38) = stale;
        Check(parent, output.get(), 2);
        assert(cached == 0x24681357);
    }
    assert(skippedSceneCopies == 9);
    *reinterpret_cast<DWORD**>(parent + 0x38) = &value;
    value = 42;
    Check(parent, output.get(), 1);
    assert(cached == 42 && skippedSceneCopies == 9);
    assert(VirtualFree(inaccessible, 0, MEM_RELEASE));
    assert(AradSceneSafety::skippedFrameContexts == 3);
    std::puts("scene context guard: missing child, valid value, zero value, stack, flags and signature checks passed");
    std::puts("frame context guard: valid, absent, invalid and inaccessible pointers preserved the native branch");
    return 0;
}
