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
    DWORD beforeStack, afterStack, beforeFlags, afterFlags;
    branch = 0;
    __asm
    {
        mov eax, parent
        mov edi, output
        xor ecx, ecx
        stc
        mov beforeStack, esp
        pushfd
        pop beforeFlags
        call AradSceneSafety::CopyContextValue
        pushfd
        pop afterFlags
        mov afterStack, esp
    }
    assert(branch == expected);
    assert(beforeStack == afterStack);
    assert((beforeFlags & 0x8d5) == (afterFlags & 0x8d5));
}

int main()
{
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
    std::puts("scene context guard: missing child, valid value, zero value, stack, flags and signature checks passed");
}
