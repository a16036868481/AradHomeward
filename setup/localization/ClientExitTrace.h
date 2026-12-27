// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <windows.h>
#include <strsafe.h>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <intrin.h>

namespace AradClientExitTrace
{
    // Local metadata only: no memory dump, account names, chat or save data.
    enum Kind : DWORD { Window = 1, ResetBegin, ResetEnd, PresentFailure, ReleaseBegin, ReleaseEnd,
        ScaleFallback, ScaleResumed, ResetDeferred };
    struct Entry
    {
        std::atomic<DWORD> tick{0}, kind{0}, a{0}, b{0}, c{0};
    };
    static Entry entries[24];
    static std::atomic<unsigned> next{0};
    static wchar_t outputPath[32768];
    static LONG writing;
    static bool ready;
    static decltype(&ExitProcess) originalExit;
    static decltype(&TerminateProcess) originalTerminate;

    static void Record(Kind kind, DWORD a = 0, DWORD b = 0, DWORD c = 0)
    {
        auto& entry = entries[next.fetch_add(1) % ARRAYSIZE(entries)];
        entry.tick = 0;
        entry.kind = kind;
        entry.a = a; entry.b = b; entry.c = c;
        entry.tick = GetTickCount();
    }

    static void WindowMessage(UINT message, WPARAM wParam, LPARAM lParam)
    {
        switch (message)
        {
        case WM_ACTIVATEAPP: case WM_SIZE: case WM_CLOSE: case WM_DESTROY:
        case WM_NCDESTROY: case WM_DISPLAYCHANGE: case WM_POWERBROADCAST:
        case WM_QUERYENDSESSION: case WM_ENDSESSION:
            Record(Window, message, static_cast<DWORD>(wParam), static_cast<DWORD>(lParam));
        }
    }

    static HRESULT PresentResult(HRESULT result)
    {
        if (FAILED(result)) Record(PresentFailure, static_cast<DWORD>(result));
        return result;
    }

#ifdef _MSC_VER
#pragma optimize("y", off)
#endif
    static __declspec(noinline) void WriteExit(DWORD code, const char* reason, void* caller)
    {
        if (!ready || InterlockedCompareExchange(&writing, 1, 0)) return;
        char output[16384] = {};
        SYSTEMTIME time; GetSystemTime(&time);
        char* cursor = output;
        size_t remaining = sizeof(output);
        StringCchPrintfExA(cursor, remaining, &cursor, &remaining, 0,
            "{\"schema\":1,\"pid\":%lu,\"timeUtc\":\"%04u-%02u-%02uT%02u:%02u:%02uZ\","
            "\"reason\":\"%s\",\"exitCode\":\"0x%08lX\",\"recentEvents\":[",
            GetCurrentProcessId(), time.wYear, time.wMonth, time.wDay, time.wHour,
            time.wMinute, time.wSecond, reason, code);
        const unsigned count = next.load();
        const unsigned first = count > ARRAYSIZE(entries) ? count - ARRAYSIZE(entries) : 0;
        bool comma = false;
        for (unsigned i = first; i < count; ++i)
        {
            const auto& entry = entries[i % ARRAYSIZE(entries)];
            const auto tick = entry.tick.load();
            if (!tick) continue;
            StringCchPrintfExA(cursor, remaining, &cursor, &remaining, 0,
                "%s{\"tick\":%lu,\"kind\":%lu,\"a\":%lu,\"b\":%lu,\"c\":%lu}",
                comma ? "," : "", tick, entry.kind.load(), entry.a.load(), entry.b.load(), entry.c.load());
            comma = true;
        }
        StringCchCatExA(cursor, remaining, "],\"stack\":[", &cursor, &remaining, 0);
        void* frames[24];
        // Optimized x86 callers may omit frame pointers. Always retain the
        // exact imported-exit caller even if the OS cannot unwind further.
        frames[0] = caller;
        const auto frameCount = static_cast<USHORT>(1 + CaptureStackBackTrace(1,
            ARRAYSIZE(frames) - 1, frames + 1, nullptr));
        for (USHORT i = 0; i < frameCount; ++i)
        {
            HMODULE module = nullptr;
            char name[256] = "unknown";
            if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, reinterpret_cast<LPCWSTR>(frames[i]), &module))
            {
                wchar_t path[1024];
                const DWORD length = GetModuleFileNameW(module, path, ARRAYSIZE(path));
                if (length && length < ARRAYSIZE(path))
                {
                    const wchar_t* start = wcsrchr(path, L'\\');
                    start = start ? start + 1 : path;
                    size_t j = 0;
                    for (; start[j] && j < ARRAYSIZE(name) - 1; ++j)
                    {
                        const wchar_t c = start[j];
                        name[j] = (c >= L'a' && c <= L'z') || (c >= L'A' && c <= L'Z') ||
                            (c >= L'0' && c <= L'9') || c == L'.' || c == L'_' || c == L'-'
                            ? static_cast<char>(c) : '_';
                    }
                    name[j] = 0;
                }
            }
            const auto address = reinterpret_cast<std::uintptr_t>(frames[i]);
            const auto offset = address - reinterpret_cast<std::uintptr_t>(module);
            StringCchPrintfExA(cursor, remaining, &cursor, &remaining, 0,
                "%s{\"module\":\"%s\",\"offset\":\"0x%08lX\"}",
                i ? "," : "", name, static_cast<DWORD>(offset));
        }
        StringCchCatExA(cursor, remaining, "]}\n", &cursor, &remaining, 0);
        HANDLE file = CreateFileW(outputPath, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
            nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (file != INVALID_HANDLE_VALUE)
        {
            DWORD bytes;
            WriteFile(file, output, static_cast<DWORD>(strlen(output)), &bytes, nullptr);
            CloseHandle(file);
        }
        InterlockedExchange(&writing, 0);
    }

    static __declspec(noinline) void WINAPI Exit(UINT code)
    {
        WriteExit(code, "ExitProcess", _ReturnAddress());
        originalExit(code);
    }

    static __declspec(noinline) BOOL WINAPI Terminate(HANDLE process, UINT code)
    {
        if (process == GetCurrentProcess() || GetProcessId(process) == GetCurrentProcessId())
            WriteExit(code, "TerminateProcess-self", _ReturnAddress());
        return originalTerminate(process, code);
    }
#ifdef _MSC_VER
#pragma optimize("", on)
#endif

    static bool Install(BYTE* image, const wchar_t* root)
    {
        wchar_t folder[32768];
        if (FAILED(StringCchPrintfW(folder, ARRAYSIZE(folder), L"%s\\logs", root))) return false;
        CreateDirectoryW(folder, nullptr);
        if (FAILED(StringCchPrintfW(outputPath, ARRAYSIZE(outputPath), L"%s\\client-native-%lu.json",
            folder, GetCurrentProcessId()))) return false;
        const auto kernel = GetModuleHandleW(L"kernel32.dll");
        originalExit = reinterpret_cast<decltype(originalExit)>(GetProcAddress(kernel, "ExitProcess"));
        originalTerminate = reinterpret_cast<decltype(originalTerminate)>(GetProcAddress(kernel, "TerminateProcess"));
        if (!originalExit || !originalTerminate) return false;
        const auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(image + reinterpret_cast<IMAGE_DOS_HEADER*>(image)->e_lfanew);
        auto import = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(image +
            nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
        unsigned found = 0;
        ready = true;
        for (; import->Name; ++import)
        {
            if (!import->OriginalFirstThunk) continue;
            auto names = reinterpret_cast<IMAGE_THUNK_DATA*>(image + import->OriginalFirstThunk);
            auto slots = reinterpret_cast<IMAGE_THUNK_DATA*>(image + import->FirstThunk);
            for (; names->u1.AddressOfData; ++names, ++slots)
            {
                if (IMAGE_SNAP_BY_ORDINAL(names->u1.Ordinal)) continue;
                const char* name = reinterpret_cast<const char*>(
                    reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(image + names->u1.AddressOfData)->Name);
                void* replacement = nullptr;
                if (!strcmp(name, "ExitProcess") && slots->u1.Function == reinterpret_cast<ULONG_PTR>(originalExit))
                    replacement = reinterpret_cast<void*>(&Exit);
                if (!strcmp(name, "TerminateProcess") && slots->u1.Function == reinterpret_cast<ULONG_PTR>(originalTerminate))
                    replacement = reinterpret_cast<void*>(&Terminate);
                if (!replacement) continue;
                DWORD protection, ignored;
                if (!VirtualProtect(&slots->u1.Function, sizeof(void*), PAGE_READWRITE, &protection)) continue;
                InterlockedExchangePointer(reinterpret_cast<void**>(&slots->u1.Function), replacement);
                VirtualProtect(&slots->u1.Function, sizeof(void*), protection, &ignored);
                ++found;
            }
        }
        ready = found != 0;
        return ready;
    }
}
