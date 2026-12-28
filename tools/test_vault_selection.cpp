// Offscreen tests of the exact tab state used by the warehouse. No input.
#include "../setup/localization/VaultSelection.h"
#include <cstdio>
#include <initializer_list>
using AradAccountVault::ViewRequest;

int main()
{
    unsigned cases = 0;
    for (auto start : {0u, 19045u, 0xfffffe00u, 0xffffffffu})
    for (bool displayed : {true, false})
    for (bool retry : {true, false})
    {
        ViewRequest view{};
        if (!view.Acknowledge(0) || view.CanChoose(displayed, displayed, start) ||
            !view.CanChoose(!displayed, displayed, start)) return 1;
        auto id = view.Begin(!displayed, start);
        if (view.Acknowledge(0) || !view.waiting || view.account == displayed) return 2;
        for (bool tab : {true, false})
            if (view.CanChoose(tab, displayed, start + 1499u) ||
                !view.CanChoose(tab, displayed, start + 1500u) || !view.waiting) return 3;
        auto next = view.Begin(retry, start + 1500u);
        if (view.Acknowledge(id) || !view.waiting || view.Retryable(start + 1501u)) return 4;
        if (!view.Acknowledge(next) || view.waiting || view.account != retry ||
            view.Retryable(start + 9999u)) return 5;
        view.serial = 0xffffffffu;
        if (!view.Begin(true, start) || view.Acknowledge(0)) return 6;
        if (!view.Acknowledge(view.serial) || !view.Acknowledge(0)) return 7;
        ++cases;
    }
    std::printf("PASS %u tab retries, stale replies, late acknowledgements and counter wrap\n", cases);
    return cases == 16 ? 0 : 8;
}
