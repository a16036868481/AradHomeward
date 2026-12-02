// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <windows.h>

namespace AradSkillListWheel
{
    // Closing a native skill confirmation dialog clears both wheel-focus
    // slots. Restore the parent list through the game's own focus method,
    // only when a wheel event arrives over that list and no modal owns input.
    static BYTE* image;
    static void* queuedWindow;
    static bool available;

    template <typename T> static T Address(DWORD address)
    { return reinterpret_cast<T>(image + address - 0x400000); }
    template <typename T> static T& Field(void* value, size_t offset)
    { return *reinterpret_cast<T*>(static_cast<BYTE*>(value) + offset); }

    static void Clear()
    {
        queuedWindow = nullptr;
    }

    static bool Visible(void* control)
    { return control && Field<BYTE>(control, 0x10) && Field<BYTE>(control, 0x11); }

    static void* SkillWindow(RECT* list = nullptr, void** context = nullptr)
    {
        if (!available) return nullptr;
        const auto manager = *Address<void**>(0x11b1644);
        if (!manager || Field<void*>(manager, 0) != Address<void*>(0xdf8df4)) return nullptr;
        const int mode = Field<int>(manager, 0x1c78);
        // Native confirmation/modal windows block the underlying skill list.
        if (mode == 1 || mode == 2 || Field<void*>(manager, 0x1d0c) ||
            Field<void*>(manager, 0x1d10)) return nullptr;
        const auto window = Field<void*>(manager, 0x7c);
        if (!window || Field<void*>(window, 0) != Address<void*>(0xf94cec) ||
            !Field<BYTE>(window, 0x10)) return nullptr;
        const auto frame = Field<void*>(window, 4), scroll = Field<void*>(window, 0xe0);
        if (!Visible(frame) || !Visible(scroll) ||
            Field<void*>(frame, 0) != Address<void*>(0xf94a14) ||
            Field<void*>(scroll, 0) != Address<void*>(0xf96218) || !Field<void*>(scroll, 0x78))
            return nullptr;
        if (list)
        {
            list->left = Field<int>(frame, 0x14) + 1;
            list->top = Field<int>(scroll, 0x18);
            list->right = Field<int>(scroll, 0x14) + Field<int>(scroll, 0x1c);
            list->bottom = list->top + Field<int>(scroll, 0x20);
            if (list->right <= list->left || list->bottom <= list->top) return nullptr;
        }
        if (context) *context = manager;
        return window;
    }

    static void Queue(POINT nativePoint)
    {
        RECT list;
        const auto window = SkillWindow(&list);
        if (window && PtInRect(&list, nativePoint)) queuedWindow = window;
    }

    static void Drain(HWND viewport)
    {
        const auto pending = queuedWindow;
        Clear();
        if (!pending || !viewport || GetForegroundWindow() != viewport) return;
        void* manager = nullptr;
        if (SkillWindow(nullptr, &manager) != pending) return;
        // Run in the normal input update, as the native scrollbar click does.
        // Keep the original wheel message, delta, limits and callbacks intact.
        using FocusWindow = bool (__thiscall*)(void*, void*);
        Address<FocusWindow>(0x9cb900)(manager, pending);
    }

    static bool Initialize(BYTE* executable)
    {
        image = executable;
        const auto windowTable = Address<void**>(0xf94cec);
        const auto scrollTable = Address<void**>(0xf96218);
        const BYTE focusCode[] = {0x55,0x8b,0xec,0x8b,0x45,0x08,0x33,0xd2};
        available = windowTable[12] == Address<void*>(0xa0e4b0) &&
            windowTable[23] == Address<void*>(0x49c210) &&
            scrollTable[3] == Address<void*>(0xc89330) &&
            !memcmp(Address<void*>(0x9cb900), focusCode, sizeof(focusCode));
        Clear();
        return available;
    }
}
