#include "../setup/localization/GamepadKeyboard.h"
#include <cassert>
#include <cstring>
#include <thread>

static void Press(unsigned char* frame, unsigned scan)
{
    frame[scan / 8] |= 1u << (scan % 8);
}

int main()
{
    constexpr unsigned attack = 0x2d, left = 0xcb;
    unsigned char down[32] = {}, none[32] = {}, keys[256] = {}, last[256] = {};
    Press(down, attack);
    Press(down, left);
    GamepadKeyboard gamepad;
    gamepad.Update(down, 10);
    gamepad.Update(none, 12);
    gamepad.Apply(keys, last, 20, true);
    assert(keys[attack] == 0x80 && keys[left] == 0x80 && last[attack] == 0);
    std::memcpy(last, keys, sizeof(keys));
    std::memset(keys, 0, sizeof(keys));
    gamepad.Apply(keys, last, 36, true);
    assert(keys[attack] == 0 && last[attack] == 0x80);

    gamepad.Update(down, 50);
    std::memset(last, 0, sizeof(last));
    gamepad.Apply(keys, last, 50, true);
    assert(keys[attack] == 0x80 && last[attack] == 0);
    std::memcpy(last, keys, sizeof(keys));
    std::memset(keys, 0, sizeof(keys));
    gamepad.Apply(keys, last, 60, true);
    assert(keys[attack] == 0x80 && last[attack] == 0x80);
    std::memcpy(last, keys, sizeof(keys));
    std::memset(keys, 0, sizeof(keys));
    gamepad.Apply(keys, last, 401, true);
    assert(keys[attack] == 0 && last[attack] == 0x80);

    gamepad.Update(down, 500);
    std::memset(keys, 0, sizeof(keys));
    gamepad.Apply(keys, last, 500, false);
    assert(keys[attack] == 0);
    gamepad.Apply(keys, last, 510, true);
    assert(keys[attack] == 0);

    gamepad.Update(down, 600);
    keys[attack] = last[attack] = 0x80;
    gamepad.Apply(keys, last, 600, true);
    gamepad.Update(none, 610);
    gamepad.Apply(keys, last, 610, true);
    assert(keys[attack] == 0x80 && last[attack] == 0x80);

    gamepad.Update(down, 0xfffffff0u);
    std::memset(keys, 0, sizeof(keys));
    std::memset(last, 0, sizeof(last));
    gamepad.Apply(keys, last, 0x10u, true);
    assert(keys[attack] == 0x80);
    std::memset(keys, 0, sizeof(keys));
    gamepad.Apply(keys, last, 0x200u, true);
    assert(keys[attack] == 0);

    GamepadKeyboard shared;
    unsigned char all[32];
    std::memset(all, 0xff, sizeof(all));
    std::thread producer([&]()
    {
        for (unsigned i = 0; i < 5000; ++i) shared.Update(i % 2 ? all : none, 100);
    });
    for (unsigned i = 0; i < 5000; ++i)
    {
        std::memcpy(last, keys, sizeof(keys));
        std::memset(keys, 0, sizeof(keys));
        shared.Apply(keys, last, 110, true);
        for (unsigned key = 1; key < 256; ++key) assert(keys[key] == keys[0]);
    }
    producer.join();
    return 0;
}
