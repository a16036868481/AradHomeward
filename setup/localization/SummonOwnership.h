// Copyright (c) 2026 eirros. All rights reserved.
#pragma once

namespace AradSummonOwnership
{
    using SetSimulationOwner = void (__thiscall*)(BYTE*, BYTE*);
    static SetSimulationOwner originalSetOwner;
    static BYTE* image;

    static void __fastcall SetOwner(BYTE* monster, void*, BYTE* candidate)
    {
        using AradCompanionDoors::Read;
        const auto local = Read<BYTE*>(image + 0xe07e14);
        // Room initialization can hand a carried summon to an AI teammate.
        // The native setter also resets the movement controller when authority changes.
        if (local && Read<BYTE*>(monster + 0x2a84) == local &&
            AradCompanionDoors::IsCompanionCharacter(candidate, local))
            candidate = local;
        originalSetOwner(monster, candidate);
    }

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
}
