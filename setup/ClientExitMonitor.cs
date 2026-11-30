// Copyright (c) 2026 eirros. All rights reserved.
// Custom contributions; see the project LICENSE.txt and retained third-party notices.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace Dnf60Lifecycle
{
    internal sealed class ClientExitMonitor : IDisposable
    {
        private const uint Exited = 0, Running = 258;
        private const int NoSuchProcess = 87;
        private const uint QueryAndSynchronize = 0x00101000;

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern SafeWaitHandle OpenProcess(uint access, bool inherit, int pid);
        [DllImport("kernel32.dll")]
        private static extern uint WaitForSingleObject(SafeWaitHandle process, uint milliseconds);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool GetExitCodeProcess(SafeWaitHandle process, out uint code);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern bool QueryFullProcessImageName(SafeWaitHandle process, uint flags, StringBuilder path, ref uint size);

        private readonly string directory;
        private readonly Action<string> log;
        private SafeWaitHandle tracked;
        private int trackedPid;
        private bool confirmedExit;
        private DateTime? missingSince;
        internal string State { get; private set; }

        internal ClientExitMonitor(string directory, Action<string> log)
        {
            this.directory = directory;
            this.log = log;
            State = "waiting-for-game";
        }

        internal bool Observe(bool keepManagement, DateTime now)
        {
            if (keepManagement)
            {
                Dispose();
                confirmedExit = false;
                missingSince = null;
                State = "management-mode";
                return false;
            }

            // Keep the verified process handle until the kernel signals exit.
            // Module lookup failures and PID reuse cannot end this session.
            if (tracked != null)
            {
                uint status = WaitForSingleObject(tracked, 0);
                if (status != Exited)
                {
                    State = status == Running ? "armed" : "client-status-unavailable";
                    return false;
                }

                uint code;
                log("CLIENT EXIT pid=" + trackedPid + " exitCode=" +
                    (GetExitCodeProcess(tracked, out code) ? "0x" + code.ToString("X8") : "unavailable"));
                Dispose();
                confirmedExit = true;
            }

            bool unavailable;
            tracked = FindRunningClient(directory, out trackedPid, out unavailable);
            if (tracked != null)
            {
                confirmedExit = false;
                missingSince = null;
                State = "armed";
                return false;
            }
            if (unavailable || !confirmedExit)
            {
                missingSince = null;
                State = unavailable ? "client-status-unavailable" : "waiting-for-game";
                return false;
            }

            if (!missingSince.HasValue) missingSince = now;
            State = "waiting-for-client-exit";
            return now - missingSince.Value >= TimeSpan.FromSeconds(2);
        }

        internal static bool IsClientDefinitelyAbsent(string directory)
        {
            int pid;
            bool unavailable;
            using (var client = FindRunningClient(directory, out pid, out unavailable))
                return client == null && !unavailable;
        }

        private static SafeWaitHandle FindRunningClient(string directory, out int pid, out bool unavailable)
        {
            pid = 0;
            unavailable = false;
            Process[] processes;
            try { processes = Process.GetProcessesByName("DNF"); }
            catch (Win32Exception) { unavailable = true; return null; }
            catch (InvalidOperationException) { unavailable = true; return null; }

            try
            {
                foreach (var process in processes)
                {
                    var handle = OpenProcess(QueryAndSynchronize, false, process.Id);
                    try
                    {
                        if (handle.IsInvalid)
                        {
                            unavailable |= Marshal.GetLastWin32Error() != NoSuchProcess;
                            continue;
                        }

                        var path = new StringBuilder(32768);
                        uint length = (uint)path.Capacity;
                        bool found = QueryFullProcessImageName(handle, 0, path, ref length);
                        uint status = WaitForSingleObject(handle, 0);
                        if (status == Exited) continue;
                        if (!found || status != Running)
                        {
                            unavailable = true;
                            continue;
                        }
                        if (!IsInstalledClient(path.ToString(), directory)) continue;

                        pid = process.Id;
                        var match = handle;
                        handle = null;
                        return match;
                    }
                    finally { if (handle != null) handle.Dispose(); }
                }
                return null;
            }
            finally { foreach (var process in processes) process.Dispose(); }
        }

        public void Dispose()
        {
            if (tracked == null) return;
            tracked.Dispose();
            tracked = null;
        }

        public static bool IsInstalledClient(string executablePath, string clientDirectory)
        {
            if (String.IsNullOrWhiteSpace(executablePath) || String.IsNullOrWhiteSpace(clientDirectory)) return false;
            try
            {
                return String.Equals(Path.GetFullPath(executablePath),
                    Path.GetFullPath(Path.Combine(clientDirectory, "DNF.exe")), StringComparison.OrdinalIgnoreCase);
            }
            catch (ArgumentException) { return false; }
            catch (NotSupportedException) { return false; }
            catch (PathTooLongException) { return false; }
        }
    }
}
