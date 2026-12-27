// Copyright (c) 2026 eirros. All rights reserved.
#pragma once

namespace AradSummonOwnership
{
    using SetSimulationOwner = void (__thiscall*)(BYTE*, BYTE*);
    static SetSimulationOwner originalSetOwner;
    static BYTE* image;
    static volatile LONG localMonsterAssignments;

    static BYTE* SimulationOwner(BYTE* candidate, BYTE* local, const BYTE* summoner)
    {
        // A bot does not run a second client to simulate ordinary enemies. Only
        // take that work if every other live player was verified as a bot.
        // Preserve the existing rule for our own carried summons in LAN play.
        if (summoner && summoner != local) return candidate;
        if (!AradCompanionDoors::IsCompanionCharacter(candidate, local, !summoner)) return candidate;
        if (!summoner) InterlockedIncrement(&localMonsterAssignments);
        return local;
    }

    static BYTE* SelectOwner(BYTE* monster, BYTE* candidate)
    {
        using AradCompanionDoors::Read;
        if (!image || !monster || !candidate || !AradCompanionDoors::party.count) return candidate;
        __try
        {
            const auto local = Read<BYTE*>(image + 0xe07e14);
            if (!local || candidate == local) return candidate;
            return SimulationOwner(candidate, local, Read<BYTE*>(monster + 0x2a84));
        }
        __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ||
                  GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER
                                                               : EXCEPTION_CONTINUE_SEARCH)
        {
            return candidate;
        }
    }

    static void __fastcall SetOwner(BYTE* monster, void*, BYTE* candidate)
    {
        originalSetOwner(monster, SelectOwner(monster, candidate));
    }

#ifndef ARAD_OWNER_TEST
    static bool Install(BYTE* client)
    {
        BYTE* setter = client + 0x11bc80;
        const BYTE setterSignature[] = {0x55, 0x8b, 0xec, 0x56, 0x8b, 0xf1, 0x57, 0x8d, 0x4e, 0x20};
        const BYTE summonerField[] = {0x8b, 0x81, 0x84, 0x2a, 0, 0, 0xc3};
        if (memcmp(setter, setterSignature, sizeof(setterSignature)) ||
            memcmp(client + 0x4141c0, summonerField, sizeof(summonerField))) return false;
        image = client;
        if (MH_CreateHook(setter, reinterpret_cast<void*>(&SetOwner),
                          reinterpret_cast<void**>(&originalSetOwner)) != MH_OK) return false;
        if (MH_EnableHook(setter) == MH_OK) return true;
        MH_RemoveHook(setter);
        return false;
    }
#endif
}
