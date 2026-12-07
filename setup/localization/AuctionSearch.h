// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <windows.h>
#include <cstring>

namespace AradAuctionSearch
{
    static int __cdecl IsQueryDigit(unsigned character)
    {
        if (character > 0xffff) return 0;
        const wchar_t value = static_cast<wchar_t>(character);
        WORD classification = 0;
        if (!GetStringTypeW(CT_CTYPE1, &value, 1, &classification)) return 0;
        return classification & C1_DIGIT;
    }

    static bool Install(BYTE* image)
    {
        // The auction search reads UTF-16. Its CRT isdigit can classify the
        // low byte alone, turning 然 (U+7136) into the ASCII digit '6'.
        const BYTE expected[] = {
            0x0f, 0xb7, 0xd0, 0x52, 0xe8, 0x4b, 0xbb, 0x34, 0x00, 0x83, 0xc4, 0x04, 0x85, 0xc0
        };
        BYTE* instructions = image + 0x5e54bc;
        if (std::memcmp(instructions, expected, sizeof(expected))) return false;
        BYTE* relativeCall = instructions + 5;
        const auto displacement = reinterpret_cast<DWORD>(&IsQueryDigit) -
                                  reinterpret_cast<DWORD>(relativeCall + sizeof(DWORD));
        DWORD protection, ignored;
        if (!VirtualProtect(relativeCall, sizeof(displacement), PAGE_EXECUTE_READWRITE, &protection)) return false;
        std::memcpy(relativeCall, &displacement, sizeof(displacement));
        FlushInstructionCache(GetCurrentProcess(), relativeCall, sizeof(displacement));
        VirtualProtect(relativeCall, sizeof(displacement), protection, &ignored);
        return true;
    }
}
