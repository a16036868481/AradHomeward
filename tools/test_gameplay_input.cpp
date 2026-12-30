#include "../setup/localization/HoldRepeat.h"
#include "../setup/localization/TownPace.h"
#include <cassert>
#include <cstdlib>
#include <initializer_list>

static void CheckCadence(unsigned rate, unsigned fps)
{
    HoldRepeat key;
    const unsigned setting = rate * 256 + 'X';
    const std::uint32_t start = 0xfffffff0u; // Cross the GetTickCount wrap during the hold.
    assert(!key.Sample(setting, true, false, start - 1));
    unsigned presses = 0;
    for (unsigned frame = 0; frame < 10 * fps; ++frame)
    {
        const unsigned ms = frame * 1000 / fps;
        const bool previous = key.WasDown();
        const bool down = key.Sample(setting, true, true, start + ms);
        if (down && !previous)
        {
            // Each press lands on the first poll at or after its deadline.
            assert(ms * rate >= presses * 1000);
            if (frame) assert(((frame - 1) * 1000 / fps) * rate < presses * 1000);
            ++presses;
        }
    }
    assert(presses == 10 * rate);
    assert(!key.Sample(setting, true, false, start + 10000) && !key.Shaping());
}

static void CheckReleaseAndSuspend()
{
    HoldRepeat key;
    const unsigned x = 12 * 256 + 'X', other = 8 * 256 + '5';
    assert(!key.Sample(x, true, false, 0));
    assert(key.Sample(x, true, true, 1));
    assert(!key.Sample(x, true, false, 20)); // Tap.
    assert(key.Sample(x, true, true, 23));
    assert(!key.Sample(x, true, true, 65));
    assert(!key.Sample(x, true, false, 70)); // Release during the up phase.
    assert(!key.Sample(x, true, false, 108));
    assert(key.Sample(x, true, true, 110));
    assert(!key.Sample(x, true, true, 2200)); // A stall must not queue a burst.
    assert(!key.Sample(x, true, true, 2201));
    assert(key.Sample(x, true, true, 2242));

    key.Suspend();
    for (unsigned dt = 0; dt < 500; dt += 12)
    {
        assert(key.Sample(x, true, true, 2300 + dt));
        assert(!key.Shaping());
    }
    assert(!key.Sample(x, true, false, 2900));
    assert(key.Sample(x, true, true, 3010) && key.Shaping());
    assert(!key.Sample(x, false, false, 3011)); // A blank unfocused frame is not a release.
    assert(key.Sample(x, true, true, 3100) && !key.Shaping());
    assert(!key.Sample(x, true, false, 3200));
    assert(key.Sample(x, true, true, 3201) && key.Shaping());
    assert(key.Sample(other, true, true, 3210) && !key.Shaping());
    assert(!key.Sample(other, true, false, 3300));
    assert(key.Sample(other, true, true, 3301) && key.Shaping());
    assert(key.Sample(0, true, true, 3302) && !key.Shaping());
    assert(key.Sample(0, true, true, 3400) && !key.Shaping());
}

int main()
{
    for (unsigned rate : {4u, 8u, 12u})
        for (unsigned fps : {30u, 60u, 120u, 144u})
            CheckCadence(rate, fps);
    CheckReleaseAndSuspend();
    const float nativeMultiplier = 1.25f;
    for (unsigned rate = 0; rate <= 100; ++rate)
    {
        const float expected = nativeMultiplier * rate / 100.0f;
        assert(std::abs(ScaleTownSpeed(nativeMultiplier, rate + 1) - expected) < 0.00001f);
        assert(std::abs(ScaleTownSpeed(-nativeMultiplier, rate + 1) + expected) < 0.00001f);
        assert(ScaleTownSpeed(0.0f, rate + 1) == 0.0f);
    }
    for (unsigned setting : {0u, 125u})
        assert(ScaleTownSpeed(nativeMultiplier, setting) == nativeMultiplier);
}
