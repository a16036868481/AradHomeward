// Isolated x86 party snapshots. No client or player save is needed.
#define ARAD_OWNER_TEST
#include <windows.h>
#include <cassert>
#include <cstdio>
#include <cstring>
#include "../setup/localization/CompanionDoors.h"
#include "../setup/localization/SummonOwnership.h"

template<class T> void Store(BYTE* address, T value)
{
    std::memcpy(address, &value, sizeof(value));
}

int main()
{
    static_assert(sizeof(void*) == 4, "ACT12 uses the x86 client layout");
    using namespace AradCompanionDoors;
    using AradSummonOwnership::SimulationOwner;
    BYTE group[0x20] = {}, members[4][0x2b0] = {}, people[5] = {};
    BYTE* local = people + 1;
    image = static_cast<BYTE*>(VirtualAlloc(nullptr, 0xdc0000, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    assert(image);
    Store(image + 0xdb161c, group);
    // Deliberately permute peer indices relative to physical slots.
    party = {20, {40, 10, 20, 30}, 4, 0x0b};
    for (unsigned i = 0; i < 4; ++i)
    {
        Store(group + 0x10 + 4*i, members[i]);
        Store(members[i] + 8, static_cast<WORD>(10*(i+1)));
        Store(members[i] + 0x2ac, people+i);
    }
    for (unsigned i = 0; i < 4; ++i)
        assert(SimulationOwner(people+i, local, nullptr) == local);
    assert(AradSummonOwnership::localMonsterAssignments == 3);
    assert(SimulationOwner(people, local, people+3) == people);
    assert(SimulationOwner(nullptr, local, nullptr) == nullptr);
    assert(SimulationOwner(people+4, local, nullptr) == people+4);
    party.companions = 3; // actor 30 is human
    assert(SimulationOwner(people, local, nullptr) == people);
    assert(SimulationOwner(people+2, local, local) == people+2);
    assert(SimulationOwner(people, local, local) == local);
    party.companions = 0x0b;
    Store(group + 0x1c, static_cast<BYTE*>(nullptr));
    assert(SimulationOwner(people, local, nullptr) == people);
    Store(group + 0x1c, members[0]);
    assert(SimulationOwner(people, local, nullptr) == people);
    Store(group + 0x1c, members[3]);
    Store(members[3] + 8, static_cast<WORD>(777));
    assert(SimulationOwner(people, local, nullptr) == people);
    Store(group + 0x1c, static_cast<BYTE*>(nullptr));
    party = {20, {10, 20, 30}, 3, 5};
    assert(SimulationOwner(people, local, nullptr) == local);
    Store(group + 0x18, static_cast<BYTE*>(nullptr));
    party = {20, {10, 20}, 2, 1};
    assert(SimulationOwner(people, local, nullptr) == local);
    assert(SimulationOwner(people, people+4, nullptr) == people);
    Store(image + 0xdb161c, reinterpret_cast<BYTE*>(0x1234));
    assert(SimulationOwner(people, local, nullptr) == people);
    party = {};
    assert(SimulationOwner(people, local, nullptr) == people);
    assert(AradSummonOwnership::localMonsterAssignments == 5);
    assert(VirtualFree(image, 0, MEM_RELEASE));
    std::puts("Party simulation passed: 1-3 companions, mixed party, summons, unknown and stale peers.");
    return 0;
}
