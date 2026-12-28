// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include "VaultSelection.h"

namespace AradMailbox { static void Observe(const BYTE* packet); }

namespace AradAccountVault
{
    using namespace AradGameSettings;
    using SendBytes = int (__thiscall*)(void*, const BYTE*, int);
    using Notify = int (__thiscall*)(void*, const BYTE*);
    using FindItem = void* (__thiscall*)(void*, int);
    using GridOffset = int (__thiscall*)(void*, int);
    using GetItemInfo = void* (__thiscall*)(void*);
    using AddWarehouseButton = void* (__thiscall*)(void*, void*, const wchar_t*);

    constexpr WORD viewCommand = 0xf810;
    constexpr WORD transferCommand = 0xf811;
    constexpr WORD moveCommand = 19, sortCommand = 20;
    constexpr BYTE capability[] = {0xf1, 'A', 'r', 'a', 'd', 'V', 'a', 'u', 'l', 't', 0x05, 0x9e};
    constexpr WORD accountMove = 0xf813, accountSort = 0xf814, waitingMove = 0xf823, waitingSort = 0xf824;
    constexpr DWORD windowTable = 0xfa1fa4;
    constexpr DWORD notificationCall = 0x40fb3d;
    constexpr DWORD nativeNotification = 0x42ad50;
    constexpr DWORD nativeSend = 0xc4dea0;
    constexpr int maxSlots = 120;
    constexpr int storageSpace = 2;
    constexpr int putMode = 14, takeMode = 15;

    struct Captions { const wchar_t* personal; const wchar_t* account; };
    constexpr Captions captions[] =
    {
        {L"个人仓库", L"账号仓库"}, {L"個人倉庫", L"帳號倉庫"},
        {L"Personal", L"Account"}, {L"個人倉庫", L"共有倉庫"},
        {L"개인 창고", L"공용 창고"}
    };
    static const Captions* text = captions;
    static OpenWindow openOriginal;
    static AradGameSettings::UpdateWindow updateOriginal, closeOriginal;
    static AradGameSettings::DestroyWindow destroyOriginal;
    static SendBytes sendOriginal;
    static void* warehouse;
    static void* personalButton;
    static void* accountButton;
    static bool supported, shared, displayedShared, displayedRetry, opened;
    static ViewRequest view;
    static constexpr const wchar_t* retryLabels[] = {L"重试", L"重試", L"Retry", L"再試行", L"재시도"};
    static int previousHeight;
    static DWORD specialKeys[maxSlots];

    static void* Connection()
    {
        return *Address<void**>(0x12901d8);
    }

    template <typename T>
    static T Read(const BYTE* p)
    {
        T value;
        memcpy(&value, p, sizeof(value));
        return value;
    }

    template <typename T>
    static void Write(BYTE* p, T value)
    {
        memcpy(p, &value, sizeof(value));
    }

    static bool ReadWarehouseMode(const BYTE* packet, DWORD& serial, bool& account, DWORD (&keys)[maxSlots])
    {
        if (packet[0] != 0 || Read<WORD>(packet + 1) != 13) return false;
        const DWORD length = Read<DWORD>(packet + 3);
        constexpr size_t trailer = sizeof(capability) + sizeof(DWORD) + 1 + maxSlots / 8 + 4;
        if (length < 12 + trailer || length > 4 * 1024 * 1024) return false;
        // This dispatcher receives the decoded list with one trailing framing byte.
        // Find the extension after the last cargo item rather than from that byte.
        if (packet[7] != 2) return false;
        constexpr size_t cargoEntrySize = 21;
        const auto count = Read<WORD>(packet + 10);
        const size_t offset = 12 + count * cargoEntrySize;
        if (count > maxSlots || offset + trailer > length) return false;
        const auto suffix = packet + offset;
        if (memcmp(suffix, capability, sizeof(capability))) return false;
        const auto selection = suffix + sizeof(capability);
        if (selection[sizeof(DWORD)] > 1) return false;
        serial = Read<DWORD>(selection);
        account = selection[sizeof(DWORD)] != 0;
        const auto special = selection + sizeof(DWORD) + 1;
        for (size_t i = 0; i < count; ++i)
        {
            const auto item = packet + 12 + i * cargoEntrySize;
            const auto slot = Read<WORD>(item);
            if (slot < maxSlots && (special[slot / 8] & (1 << (slot % 8)))) keys[slot] = Read<DWORD>(item + 2);
        }
        return true;
    }

    static int __fastcall ReceiveNotification(void* client, void*, const BYTE* packet)
    {
        BYTE original[AradCompanionDoors::originalCapacity];
        packet = AradCompanionDoors::Observe(packet, original);
        AradMailbox::Observe(packet);
        DWORD serial = 0;
        bool account = false;
        DWORD keys[maxSlots] = {};
        const bool mode = ReadWarehouseMode(packet, serial, account, keys);
        const auto result = Address<Notify>(nativeNotification)(client, packet);
        if (mode)
        {
            supported = true;
            if (view.Acknowledge(serial))
            {
                shared = account;
                memcpy(specialKeys, keys, sizeof(keys));
            }
        }
        return result;
    }

    static void Transfer(BYTE space, WORD slot, DWORD key)
    {
        auto client = Connection();
        if (!client || !key) return;
        constexpr size_t start = 13 + sizeof(capability);
        constexpr DWORD length = start + 7;
        BYTE request[length] = {1};
        Write(request + 1, transferCommand);
        Write(request + 3, length);
        memcpy(request + 13, capability, sizeof(capability));
        request[start] = space;
        Write(request + start + 1, slot);
        Write(request + start + 3, key);
        sendOriginal(client, request, sizeof(request));
    }

    static int StorageSlot(int x, int y)
    {
        auto frame = Frame(warehouse);
        const auto rectangles = Field<const RECT*>(warehouse, 0xd4);
        auto scrollbar = Field<void*>(warehouse, 0x108);
        const int visibleSlots = min(Field<int>(warehouse, 0x114), 64);
        if (!rectangles || !scrollbar) return -1;
        const int row = Address<int (__thiscall*)(void*)>(0xc89310)(scrollbar);
        x -= X(frame);
        y -= Y(frame);
        for (int i = 0; i < visibleSlots; ++i)
        {
            const auto& box = rectangles[i];
            if (box.left <= x && x < box.right && box.top <= y && y < box.bottom) return row * 8 + i;
        }
        return -1;
    }

    static int BagSlot(void* pane, bool avatar, int x, int y)
    {
        auto panel = Field<void*>(pane, 4);
        if (!panel) return -1;
        constexpr int columns = 7, step = 30, icon = 28;
        x -= X(panel) + 10;
        if (x < 0 || x / step >= columns || x % step >= icon) return -1;
        const int firstY = avatar ? Address<GridOffset>(0x9e88a0)(pane, 0) : Y(panel) + 207;
        y -= firstY;
        const int visible = avatar ? Field<int>(pane, 0x114) : 28;
        if (y < 0 || y >= visible / columns * step || y % step >= icon) return -1;
        const int page = Field<int>(pane, avatar ? 0x108 : 0x11c);
        if (page < 0 || page > (avatar ? 1 : 3)) return -1;
        const int firstRow = Field<int>(pane, (avatar ? 0x10c : 0x120) + page * sizeof(int));
        return (firstRow + y / step) * columns + x / step;
    }

    static void OnWarehouseClick(int x, int y)
    {
        if (!opened || !shared || view.waiting || !warehouse || !Field<BYTE>(Frame(warehouse), 0x10)) return;
        auto manager = Field<void*>(warehouse, 0x10);
        if (!manager) return;
        const int mode = Field<int>(manager, 0x1c78);
        if (mode == takeMode)
        {
            const int slot = StorageSlot(x, y);
            if (slot >= 0 && slot < maxSlots) Transfer(storageSpace, static_cast<WORD>(slot), specialKeys[slot]);
            return;
        }
        if (mode != putMode) return;

        // The legacy Put In action handles the main bag. Reuse the same hit
        // testing and scroll offsets for the avatar and creature grids.
        const int page = Field<int>(manager, 0xd0);
        if (page != 1 && page != 2) return;
        const bool avatar = page == 1;
        auto pane = Field<void*>(manager, 0x6c + page * sizeof(void*));
        if (!pane || !Field<BYTE>(pane, 0x10)) return;
        const bool emblem = avatar && Field<int>(pane, 0x108) == 1;
        int slot = BagSlot(pane, avatar, x, y);
        if (slot < 0) return;
        if (emblem) slot += 169;
        else if (!avatar) slot += Address<int (__thiscall*)(void*)>(0x9f37c0)(pane);
        auto inventory = *Address<void**>(emblem ? 0x11b1648 : avatar ? 0x11b1650 : 0x11b1654);
        if (!inventory) return;
        auto item = Address<FindItem>(0x404460)(inventory, slot);
        if (!item) return;
        auto info = Field<GetItemInfo*>(item, 0)[6](item);
        if (info) Transfer(emblem ? 0 : avatar ? 1 : 7, static_cast<WORD>(slot), Field<DWORD>(info, 8));
    }

    static int __fastcall SendInventory(void* client, void*, const BYTE* data, int size)
    {
        if ((shared || view.waiting) && client == Connection() && size >= 13 && size <= 61 && data[0] == 1 &&
            Read<DWORD>(data + 3) == static_cast<DWORD>(size))
        {
            const WORD opcode = Read<WORD>(data + 1);
            if (opcode == moveCommand || opcode == sortCommand)
            {
                BYTE marked[61];
                memcpy(marked, data, size);
                const WORD destination = opcode == moveCommand ? (view.waiting ? waitingMove : accountMove)
                     : (view.waiting ? waitingSort : accountSort);
                Write(marked + 1, destination);
                return sendOriginal(client, marked, size);
            }
        }
        return sendOriginal(client, data, size);
    }

    static void RequestMode(bool account)
    {
        auto client = Connection();
        if (!supported || !client) return;
        constexpr DWORD length = 13 + sizeof(capability) + sizeof(DWORD) + 1;
        BYTE request[length] = {1};
        Write(request + 1, viewCommand);
        Write(request + 3, length);
        memcpy(request + 13, capability, sizeof(capability));
        const DWORD requested = view.Begin(account, GetTickCount());
        Write(request + 13 + sizeof(capability), requested);
        request[length - 1] = account ? 1 : 0;
        sendOriginal(client, request, sizeof(request));
    }

    static void* AddButton(void* window, const wchar_t* title)
    {
        return Address<AddWarehouseButton>(0xa162d0)(window, nullptr, title);
    }

    static void LayoutVault(void* window)
    {
        const auto frame = Frame(window);
        const int height = Field<int>(frame, 0x20);
        if (previousHeight != height && previousHeight > 0)
        {
            const int y = max(26, min(450 - height, Y(frame) + previousHeight - height));
            Move(frame, X(frame), y);
        }
        previousHeight = height;
    }

    static void UpdateTabs(void* window)
    {
        displayedShared = shared;
        displayedRetry = view.Retryable(GetTickCount());
        const auto retry = retryLabels[text - captions];
        if (personalButton) Caption(personalButton, displayedRetry && !view.account ? retry : text->personal,
            !shared ? selectedInk : normalInk);
        if (accountButton) Caption(accountButton, displayedRetry && view.account ? retry : text->account,
            shared ? selectedInk : normalInk);
        // The second button in the native Sort/Upgrade pair upgrades personal storage.
        auto warehouseButtons = Field<BYTE*>(window, 0xdc);
        if (warehouseButtons) Visible(warehouseButtons + 0xd4, !shared);
    }

    static bool __fastcall Open(void* window, void*, int context, int argument)
    {
        if (!openOriginal(window, context, argument)) return false;
        if (!supported) return true;
        opened = true;
        previousHeight = 0;
        if (warehouse != window)
        {
            warehouse = window;
            personalButton = AddButton(window, text->personal);
            accountButton = AddButton(window, text->account);
        }
        if (view.waiting) RequestMode(false);
        LayoutVault(window);
        UpdateTabs(window);
        return true;
    }

    static void __fastcall Update(void* window, void*)
    {
        if (warehouse == window && personalButton && accountButton)
        {
            LayoutVault(window);
            const DWORD now = GetTickCount();
            if (displayedShared != shared || displayedRetry != view.Retryable(now)) UpdateTabs(window);
            if (view.CanChoose(true, shared, now) && Clicked(accountButton)) RequestMode(true);
            else if (view.CanChoose(false, shared, now) && Clicked(personalButton)) RequestMode(false);
        }
        updateOriginal(window);
    }

    static void __fastcall Close(void* window, void*)
    {
        if (warehouse == window)
        {
            opened = false;
            if (shared || view.waiting) RequestMode(false);
        }
        closeOriginal(window);
    }

    static void* __fastcall Destroy(void* window, void*, unsigned flags)
    {
        if (warehouse == window)
        {
            opened = false;
            warehouse = personalButton = accountButton = nullptr;
        }
        return destroyOriginal(window, flags);
    }

    static bool Install()
    {
        if (!AradGameSettings::image) return false;
        auto methods = Address<void**>(windowTable);
        auto call = Address<BYTE*>(notificationCall);
        const BYTE sendStart[] = {0x55, 0x8b, 0xec, 0x51, 0x56, 0x57, 0x8b, 0x7d, 0x0c};
        auto send = Address<BYTE*>(nativeSend);
        if (methods[0] != Address<void*>(0xaba8e0) || methods[2] != Address<void*>(0xab8d50) ||
            methods[4] != Address<void*>(0xab8530) || methods[5] != Address<void*>(0xab85e0) ||
            !IsCall(call, Address<void*>(nativeNotification)) || memcmp(send, sendStart, sizeof(sendStart)))
            return false;
        if (MH_CreateHook(send, reinterpret_cast<void*>(&SendInventory), reinterpret_cast<void**>(&sendOriginal)) != MH_OK)
            return false;
        DWORD methodsProtection, callProtection, ignored;
        if (!VirtualProtect(methods, 6 * sizeof(void*), PAGE_READWRITE, &methodsProtection))
        {
            MH_RemoveHook(send);
            return false;
        }
        if (!VirtualProtect(call, 5, PAGE_EXECUTE_READWRITE, &callProtection))
        {
            VirtualProtect(methods, 6 * sizeof(void*), methodsProtection, &ignored);
            MH_RemoveHook(send);
            return false;
        }
        const bool enabled = MH_EnableHook(send) == MH_OK;
        if (enabled)
        {
            text = captions + (AradGameSettings::text - localized);
            destroyOriginal = reinterpret_cast<AradGameSettings::DestroyWindow>(methods[0]);
            updateOriginal = reinterpret_cast<AradGameSettings::UpdateWindow>(methods[2]);
            openOriginal = reinterpret_cast<OpenWindow>(methods[4]);
            closeOriginal = reinterpret_cast<AradGameSettings::UpdateWindow>(methods[5]);
            methods[0] = reinterpret_cast<void*>(&Destroy);
            methods[2] = reinterpret_cast<void*>(&Update);
            methods[4] = reinterpret_cast<void*>(&Open);
            methods[5] = reinterpret_cast<void*>(&Close);
            ReplaceCall(call, reinterpret_cast<void*>(&ReceiveNotification));
            FlushInstructionCache(GetCurrentProcess(), call, 5);
            AradWindowInput::gameLeftButtonUp = &OnWarehouseClick;
        }
        else MH_RemoveHook(send);
        VirtualProtect(call, 5, callProtection, &ignored);
        VirtualProtect(methods, 6 * sizeof(void*), methodsProtection, &ignored);
        return enabled;
    }
}
