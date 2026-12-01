// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <cstdint>
#include <cstring>
#include <mutex>

class GamepadKeyboard
{
public:
    static constexpr unsigned keyCount = 256, packetBytes = keyCount / 8;

    void Update(const unsigned char* input, std::uint32_t now)
    {
        const std::lock_guard<std::mutex> lock(mutex);
        for (unsigned i = 0; i < packetBytes; ++i)
        {
            pending[i] |= input[i] & ~held[i];
            held[i] = input[i];
        }
        receivedAt = now;
        received = true;
    }

    void Suspend()
    {
        const std::lock_guard<std::mutex> lock(mutex);
        Clear();
    }

    void Apply(unsigned char* keys, unsigned char* last, std::uint32_t now, bool eligible)
    {
        const std::lock_guard<std::mutex> lock(mutex);
        if (!eligible || !received || now - receivedAt > 350) Clear();
        for (unsigned key = 0; key < keyCount; ++key)
        {
            const unsigned byte = key / 8, bit = 1u << (key % 8);
            const bool down = ((held[byte] | pending[byte]) & bit) != 0;
            const bool previous = (applied[byte] & bit) != 0;
            if (down)
            {
                if (!(keys[key] & 0x80))
                    last[key] = previous ? last[key] | 0x80 : last[key] & ~0x80;
                keys[key] |= 0x80;
            }
            else if (previous) last[key] |= 0x80;
            if (down) applied[byte] |= bit;
            else applied[byte] &= ~bit;
        }
        std::memset(pending, 0, sizeof(pending));
    }

private:
    void Clear()
    {
        std::memset(held, 0, sizeof(held));
        std::memset(pending, 0, sizeof(pending));
        received = false;
    }

    std::mutex mutex;
    unsigned char held[packetBytes] = {}, pending[packetBytes] = {}, applied[packetBytes] = {};
    std::uint32_t receivedAt = 0;
    bool received = false;
};
