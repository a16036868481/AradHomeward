// Copyright (c) 2026 eirros. All rights reserved.
#pragma once

namespace AradMailbox
{
    using namespace AradGameSettings;
    using AradAccountVault::Read;
    using AradAccountVault::Write;

    constexpr WORD collectCommand = 0xf815;
    constexpr BYTE marker[] = {'A','H','M','a','i','l','1'};
    enum State : BYTE { Ready, Done, Empty, Partial, Busy };
    constexpr const wchar_t* labels[][5] = {
        {L"全领并删", L"已领取", L"无附件", L"请检查", L"领取中"},
        {L"全領並刪", L"已領取", L"無附件", L"請檢查", L"領取中"},
        {L"Take+Del", L"Done", L"Empty", L"Check", L"Wait..."},
        {L"受取削除", L"受取済", L"添付なし", L"要確認", L"受取中"},
        {L"수령삭제", L"완료", L"없음", L"확인", L"수령 중"},
    };
    static DWORD character;
    static State state, displayed;
    static DWORD changed;
    static void* mailbox;
    static void* collect;
    static OpenWindow openOriginal;
    static AradGameSettings::UpdateWindow updateOriginal;
    static AradGameSettings::DestroyWindow destroyOriginal;

    static const wchar_t* Label()
    {
        return labels[AradGameSettings::text - localized][state];
    }

    static void Observe(const BYTE* packet)
    {
        if (packet[0] != 0 || Read<WORD>(packet + 1) != 99) return;
        // The stock mail counter precedes our optional extension. Old hosts
        // never advertise the command, so the button stays hidden there.
        const auto length = Read<DWORD>(packet + 3);
        constexpr size_t offset = 9 + sizeof(marker);
        if (length < offset + 5 || memcmp(packet + 9, marker, sizeof(marker)))
        {
            character = 0;
            state = Ready;
            return;
        }
        const auto role = Read<DWORD>(packet + offset);
        const auto status = packet[offset + 4];
        if (character != role || (status > Ready && status < Busy))
        {
            character = role;
            state = status < Busy ? static_cast<State>(status) : Ready;
            changed = GetTickCount();
        }
    }

    static void Request()
    {
        auto client = AradAccountVault::Connection();
        if (!client || !character || !AradAccountVault::sendOriginal) return;
        constexpr DWORD length = 13 + sizeof(marker) + sizeof(DWORD);
        BYTE packet[length] = {1};
        Write(packet + 1, collectCommand);
        Write(packet + 3, length);
        memcpy(packet + 13, marker, sizeof(marker));
        Write(packet + 13 + sizeof(marker), character);
        state = Busy;
        changed = GetTickCount();
        AradAccountVault::sendOriginal(client, packet, sizeof(packet));
    }

    static bool __fastcall Open(void* window, void*, int context, int tab)
    {
        if (!openOriginal(window, context, tab)) return false;
        if (mailbox != window)
        {
            mailbox = window;
            auto frame = Frame(window);
            collect = NewButton(frame, Label(), X(frame) + Field<int>(frame, 0x1c) - 67,
                                Y(frame) + Field<int>(frame, 0x20) - 20, window);
            displayed = state;
        }
        Visible(collect, character && tab == 0);
        return true;
    }

    static void __fastcall Update(void* window, void*)
    {
        if (window == mailbox && collect)
        {
            auto tabs = *Address<void**>(0x128ead8);
            auto inbox = tabs ? Field<void*>(tabs, 4) : nullptr;
            const bool shown = character && inbox && Field<BYTE>(inbox, 0x11);
            if (shown != !!Field<BYTE>(collect, 0x11)) Visible(collect, shown);
            if (state != Ready && GetTickCount() - changed >= (state == Busy ? 30000u : 2400u))
                state = Ready;
            if (shown && state == Ready && Clicked(collect)) Request();
            if (state != displayed)
            {
                Caption(collect, Label(), state == Ready ? normalInk : selectedInk);
                displayed = state;
            }
        }
        updateOriginal(window);
    }

    static void* __fastcall Destroy(void* window, void*, unsigned flags)
    {
        if (mailbox == window) mailbox = collect = nullptr;
        return destroyOriginal(window, flags);
    }

    static bool Install()
    {
        auto methods = Address<void**>(0xfac3a4);
        if (methods[0] != Address<void*>(0xba8060) || methods[2] != Address<void*>(0xba7d60) ||
            methods[4] != Address<void*>(0xba7c10) || methods[5] != Address<void*>(0xba7af0)) return false;
        DWORD protection, ignored;
        if (!VirtualProtect(methods, 5 * sizeof(void*), PAGE_READWRITE, &protection)) return false;
        destroyOriginal = reinterpret_cast<AradGameSettings::DestroyWindow>(methods[0]);
        updateOriginal = reinterpret_cast<AradGameSettings::UpdateWindow>(methods[2]);
        openOriginal = reinterpret_cast<OpenWindow>(methods[4]);
        methods[0] = reinterpret_cast<void*>(&Destroy);
        methods[2] = reinterpret_cast<void*>(&Update);
        methods[4] = reinterpret_cast<void*>(&Open);
        VirtualProtect(methods, 5 * sizeof(void*), protection, &ignored);
        return true;
    }
}
