// Copyright (c) 2026 eirros. All rights reserved.
#pragma once

namespace AradCompanionDoors
{
    constexpr BYTE marker[] = {0xf1, 'A', 'r', 'a', 'd', 'D', 'o', 'o', 'r', 1};
    constexpr unsigned peerNotice = 11, removeUserNotice = 6;
    constexpr unsigned maxMembers = 4, peerSize = 22, firstPeer = 8;
    // The decoded notification dispatcher counts one additional framing byte.
    constexpr unsigned frameTail = 4 + 1;
    constexpr unsigned originalCapacity = firstPeer + peerSize * maxMembers + frameTail;
    constexpr unsigned roleSize = sizeof(marker) + sizeof(WORD) + 1;

    struct PartyPeers
    {
        WORD self;
        WORD actors[maxMembers];
        BYTE count, companions;
    };
    static PartyPeers party;
    static BYTE* image;
    static DWORD collectMember, nextMember;
    static bool available;

    template <typename T>
    static T Read(const BYTE* data)
    {
        T value;
        memcpy(&value, data, sizeof(value));
        return value;
    }

    static int PartyIndex(const PartyPeers& peers, WORD actor)
    {
        if (!actor || actor == 0xffff || peers.count > maxMembers) return -1;
        for (unsigned i = 0; i < peers.count; ++i)
            if (peers.actors[i] == actor) return i;
        return -1;
    }

    static const BYTE* Observe(const BYTE* packet, BYTE (&original)[originalCapacity])
    {
        if (!available || packet[0] != 0) return packet;
        const auto opcode = Read<WORD>(packet + 1);
        const auto length = Read<DWORD>(packet + 3);
        if (opcode == removeUserNotice && length >= 9)
        {
            if (PartyIndex(party, Read<WORD>(packet + 7)) >= 0) party = {};
            return packet;
        }
        if (opcode != peerNotice) return packet;
        party = {};
        if (length < firstPeer) return packet;
        const unsigned count = packet[7];
        const unsigned end = firstPeer + count * peerSize;
        if (count < 2 || count > maxMembers || length != end + roleSize + frameTail ||
            memcmp(packet + end, marker, sizeof(marker)))
            return packet;

        // Deliver the original peer frame to the legacy dispatcher.
        const DWORD nativeLength = end + frameTail;
        memcpy(original, packet, end);
        memcpy(original + end, packet + end + roleSize, frameTail);
        memcpy(original + 3, &nativeLength, sizeof(nativeLength));

        PartyPeers peers = {};
        const auto roles = packet + end + sizeof(marker);
        peers.self = Read<WORD>(roles);
        peers.companions = roles[sizeof(WORD)];
        for (unsigned i = 0; i < count; ++i)
        {
            const WORD actor = Read<WORD>(packet + firstPeer + i * peerSize);
            if (!actor || actor == 0xffff || PartyIndex(peers, actor) >= 0) return original;
            peers.actors[peers.count++] = actor;
        }
        const int owner = PartyIndex(peers, peers.self);
        if (owner >= 0 && peers.companions && !(peers.companions >> count) &&
            !(peers.companions & (1u << owner)))
            party = peers;
        return original;
    }

    static bool IsEligible(const BYTE* player)
    {
        const auto character = Read<BYTE*>(player + 0x2ac);
        if (!character) return false;
        const auto methods = Read<void**>(character);
        if (!methods || !methods[0x418 / sizeof(void*)] || !methods[0x44c / sizeof(void*)])
            return false;
        using IsDead = bool (__thiscall*)(void*);
        using HasStatus = bool (__thiscall*)(void*, int);
        return !reinterpret_cast<IsDead>(methods[0x418 / sizeof(void*)])(character) &&
               !reinterpret_cast<HasStatus>(methods[0x44c / sizeof(void*)])(character, 8);
    }

    // Match both actor ids and live character pointers. A cached AI bit alone
    // is not sufficient while the old room's party objects are being replaced.
    static bool MatchCompanion(const PartyPeers& peers, const BYTE* group,
                               const BYTE* character, const BYTE* local, bool requireOnlyHuman)
    {
        if (!group || !character || !local || character == local ||
            peers.count < 2 || peers.count > maxMembers) return false;
        const int self = PartyIndex(peers, peers.self);
        if (self < 0 || (peers.companions & (1u << self))) return false;
        const unsigned all = (1u << peers.count) - 1;
        if (requireOnlyHuman && (peers.companions | (1u << self)) != all) return false;
        unsigned present = 0;
        bool found = false, localInParty = false;
        for (unsigned slot = 0; slot < maxMembers; ++slot)
        {
            const auto member = Read<const BYTE*>(group + 0x10 + slot * sizeof(void*));
            if (!member) continue;
            const int index = PartyIndex(peers, Read<WORD>(member + 8));
            if (index < 0 || (present & (1u << index))) return false;
            present |= 1u << index;
            const auto person = Read<const BYTE*>(member + 0x2ac);
            if (person == local)
            {
                if (index != self) return false;
                localInParty = true;
            }
            if (person == character)
            {
                if (found || !(peers.companions & (1u << index))) return false;
                found = true;
            }
        }
        return localInParty && found && (!requireOnlyHuman || present == all);
    }

    static bool IsCompanionCharacter(const BYTE* character, const BYTE* local, bool requireOnlyHuman)
    {
        if (!image || !character || !local || character == local || !party.count) return false;
        __try
        {
            const PartyPeers peers = party;
            return MatchCompanion(peers, Read<const BYTE*>(image + 0xdb161c),
                                  character, local, requireOnlyHuman);
        }
        __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ||
                  GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER
                                                               : EXCEPTION_CONTINUE_SEARCH)
        {
            return false;
        }
    }

    // The old and new room may briefly have different objects for one actor.
    // Only skip a member from the exact, complete roster being traversed.
    static bool DoorRoster(const PartyPeers& peers, const BYTE* group,
                           const BYTE* local, const BYTE* member)
    {
        if (!group || !local || !member || member == local ||
            peers.count < 2 || peers.count > maxMembers || (peers.companions >> peers.count))
            return false;
        const int self = PartyIndex(peers, peers.self);
        if (self < 0 || (peers.companions & (1u << self))) return false;
        unsigned present = 0;
        bool found = false, localInParty = false;
        for (unsigned slot = 0; slot < maxMembers; ++slot)
        {
            const auto peer = Read<const BYTE*>(group + 0x10 + slot * sizeof(void*));
            if (!peer) continue;
            const int index = PartyIndex(peers, Read<WORD>(peer + 8));
            if (index < 0 || (present & (1u << index))) return false;
            present |= 1u << index;
            if (peer == local) localInParty = index == self;
            if (peer == member) found = (peers.companions & (1u << index)) != 0;
        }
        return found && localInParty && present == (1u << peers.count) - 1;
    }

    static bool __cdecl SkipCompanion(const BYTE* member)
    {
        if (!member || !image || !party.count) return false;
        __try
        {
            const PartyPeers peers = party;
            const auto group = Read<const BYTE*>(image + 0xdb161c);
            const auto players = Read<void*>(image + 0xdb1610);
            if (!group || !players) return false;
            using LocalPlayer = const BYTE* (__thiscall*)(void*);
            const auto local = reinterpret_cast<LocalPlayer>(image + 0x45f0)(players);
            return DoorRoster(peers, group, local, member) && IsEligible(local);
        }
        __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ||
                  GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER
                                                               : EXCEPTION_CONTINUE_SEARCH)
        {
            return false; // Keep the normal human readiness check.
        }
    }

    __declspec(naked) static void ChooseDoorMember()
    {
        __asm {
            pushfd
            push eax
            push ecx
            push edx
            push esi
            call SkipCompanion
            add esp, 4
            test al, al
            jnz skip
            pop edx
            pop ecx
            pop eax
            popfd
            lea ecx, [ebp - 14h]
            push ecx
            lea ecx, [ebp - 3ch]
            jmp dword ptr [collectMember]
        skip:
            pop edx
            pop ecx
            pop eax
            popfd
            jmp dword ptr [nextMember]
        }
    }

    static bool Install(BYTE* client)
    {
        auto site = client + 0x16dc13;
        const BYTE expected[] = {0x8d, 0x4d, 0xec, 0x51, 0x8d, 0x4d, 0xc4};
        const BYTE advance[] = {0x83, 0xc3, 0x04, 0x83, 0xfb, 0x20};
        const BYTE local[] = {0x56, 0x8b, 0xf1, 0x8b, 0x46, 0x2c};
        const BYTE actor[] = {0x66, 0x8b, 0x52, 0x08, 0x66, 0x3b, 0x55, 0x08};
        if (memcmp(site, expected, sizeof(expected)) ||
            memcmp(client + 0x16dc2f, advance, sizeof(advance)) ||
            memcmp(client + 0x45f0, local, sizeof(local)) ||
            memcmp(client + 0x18f5c0, actor, sizeof(actor))) return false;
        DWORD protection, ignored;
        if (!VirtualProtect(site, sizeof(expected), PAGE_EXECUTE_READWRITE, &protection)) return false;
        image = client;
        collectMember = reinterpret_cast<DWORD>(site + sizeof(expected));
        nextMember = reinterpret_cast<DWORD>(client + 0x16dc2f);
        const auto offset = reinterpret_cast<DWORD>(&ChooseDoorMember) - reinterpret_cast<DWORD>(site + 5);
        BYTE jump[] = {0xe9, 0, 0, 0, 0, 0x90, 0x90};
        memcpy(jump + 1, &offset, sizeof(offset));
        memcpy(site, jump, sizeof(jump));
        FlushInstructionCache(GetCurrentProcess(), site, sizeof(jump));
        VirtualProtect(site, sizeof(expected), protection, &ignored);
        available = true;
        return true;
    }
}
