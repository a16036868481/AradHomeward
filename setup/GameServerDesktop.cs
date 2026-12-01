// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

// The normal ACT12 service owns a window and shuts down cleanly on WM_CLOSE.
// Run it on a non-input desktop so its UI cannot take focus during play.
internal sealed class GameServerDesktop : SafeHandleZeroOrMinusOneIsInvalid
{
    private const string DesktopName = "AradHomewardGameServer";
    private const uint ReadObjects = 0x0001, CreateWindow = 0x0002, Enumerate = 0x0040;
    private const uint CreateNoWindow = 0x08000000;

    internal GameServerDesktop() : base(true)
    {
        SetHandle(CreateDesktopW(DesktopName, IntPtr.Zero, IntPtr.Zero, 0,
            CreateWindow | ReadObjects | Enumerate, IntPtr.Zero));
        if (IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
    }

    internal Process Start(string serverDirectory, string dataDirectory)
    {
        string executable = Path.Combine(serverDirectory, "a12_server.exe");
        var startup = new StartupInfo {
            Size = Marshal.SizeOf(typeof(StartupInfo)), Desktop = DesktopName,
            Flags = 1, ShowWindow = 0 // STARTF_USESHOWWINDOW, SW_HIDE
        };
        var command = new StringBuilder("\"" + executable + "\" --native-panel --data-dir \"" + dataDirectory + "\"");
        ProcessInformation child;
        if (!CreateProcessW(executable, command, IntPtr.Zero, IntPtr.Zero, false, CreateNoWindow,
                IntPtr.Zero, serverDirectory, ref startup, out child))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        try { return Process.GetProcessById(child.ProcessId); }
        finally { CloseHandle(child.Thread); CloseHandle(child.Process); }
    }

    internal static void VisitWindows(Action<IntPtr> visit)
    {
        IntPtr desktop = OpenDesktopW(DesktopName, 0, false, ReadObjects | Enumerate);
        if (desktop == IntPtr.Zero) return;
        try { EnumDesktopWindows(desktop, (window, unused) => { visit(window); return true; }, IntPtr.Zero); }
        finally { CloseDesktop(desktop); }
    }

    protected override bool ReleaseHandle() { return CloseDesktop(handle); }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct StartupInfo
    {
        public int Size;
        public IntPtr Reserved;
        public string Desktop;
        public IntPtr Title;
        public int X, Y, XSize, YSize, XChars, YChars, FillAttribute, Flags;
        public short ShowWindow, ReservedSize;
        public IntPtr ReservedData, StdInput, StdOutput, StdError;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInformation
    {
        public IntPtr Process, Thread;
        public int ProcessId, ThreadId;
    }

    private delegate bool EnumWindow(IntPtr window, IntPtr unused);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    private static extern IntPtr CreateDesktopW(string name, IntPtr device, IntPtr mode,
        uint flags, uint access, IntPtr security);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern IntPtr OpenDesktopW(string name, uint flags, bool inherit, uint access);
    [DllImport("user32.dll")]
    private static extern bool EnumDesktopWindows(IntPtr desktop, EnumWindow callback, IntPtr unused);
    [DllImport("user32.dll")]
    private static extern bool CloseDesktop(IntPtr desktop);
    [DllImport("kernel32.dll")]
    private static extern bool CloseHandle(IntPtr handle);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    private static extern bool CreateProcessW(string executable, StringBuilder command,
        IntPtr processSecurity, IntPtr threadSecurity, bool inherit, uint flags, IntPtr environment,
        string directory, ref StartupInfo startup, out ProcessInformation process);
}
