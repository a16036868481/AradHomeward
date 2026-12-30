// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <cstdint>

// Shape the single held action in the game's input snapshot. Text messages,
// other keys and the Windows input queue are never generated or replayed.
class HoldRepeat
{
    unsigned binding = 0;
    bool waitingForRelease = true, held = false, output = false;
    std::uint32_t lastSample = 0;
    std::uint64_t phase = 0;

public:
    void Suspend() { waitingForRelease = true; held = output = false; }
    bool Shaping() const { return held; }
    bool WasDown() const { return output; }

    bool Sample(unsigned setting, bool eligible, bool down, std::uint32_t now)
    {
        const unsigned rate = setting >> 8;
        if (setting != binding || !eligible || !rate)
        {
            binding = setting;
            Suspend();
        }
        // An empty keyboard snapshot while unfocused must not rearm a held key.
        if (!eligible || !rate) return down;
        if (!down)
        {
            waitingForRelease = false;
            held = output = false;
            return false;
        }
        if (waitingForRelease) return true;
        if (!held)
        {
            held = output = true;
            phase = 0;
        }
        else
        {
            // One full press/release cycle is 1000 units. Carry fractional
            // frames forward, but drop missed transitions after a stall.
            phase += static_cast<std::uint64_t>(now - lastSample) * rate;
            if (phase >= 500)
            {
                output = !output;
                phase = phase < 1000 ? phase - 500 : 0;
            }
        }
        lastSample = now;
        return output;
    }
};
