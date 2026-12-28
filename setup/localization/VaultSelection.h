// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <cstdint>

namespace AradAccountVault
{
    // The selected tab and the displayed inventory must refer to the same
    // server response. A timeout only permits another read, never a transfer.
    struct ViewRequest
    {
        std::uint32_t serial = 0, sent = 0;
        bool waiting = false, account = false;

        std::uint32_t Begin(bool shared, std::uint32_t now)
        {
            waiting = true;
            account = shared;
            sent = now;
            if (++serial == 0) ++serial; // zero is the initial personal inventory
            return serial;
        }

        bool Retryable(std::uint32_t now) const
        {
            return waiting && now - sent >= 1500u;
        }

        bool CanChoose(bool tab, bool displayed, std::uint32_t now) const
        {
            return waiting ? Retryable(now) : tab != displayed;
        }

        bool Acknowledge(std::uint32_t received)
        {
            if (waiting && received != serial) return false;
            waiting = false;
            return true;
        }
    };
}
