// Copyright (c) 2026 eirros. All rights reserved.
// Custom contributions; see the project LICENSE.txt and retained third-party notices.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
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

        // The loader may still be initializing a 32-bit client. Query its image
        // using a single kernel handle, without enumerating managed modules.
        internal static string RunningImage(Process process)
        {
            using (var handle = OpenProcess(QueryAndSynchronize, false, process.Id))
            {
                if (handle.IsInvalid)
                {
                    int error = Marshal.GetLastWin32Error();
                    if (error == NoSuchProcess) throw new InvalidOperationException("Process exited.");
                    throw new Win32Exception(error);
                }
                var path = new StringBuilder(32768);
                for (int attempt = 0; ; ++attempt)
                {
                    path.Length = 0;
                    uint length = (uint)path.Capacity;
                    bool found = QueryFullProcessImageName(handle, 0, path, ref length);
                    int error = found ? 0 : Marshal.GetLastWin32Error();
                    uint state = WaitForSingleObject(handle, 0);
                    if (state == Exited) throw new InvalidOperationException("Process exited.");
                    if (state != Running) throw new Win32Exception(Marshal.GetLastWin32Error());
                    if (found && length != 0) return path.ToString();
                    if (attempt == 4) throw new Win32Exception(error);
                    Thread.Sleep(25);
                }
            }
        }

        internal static void WatchClientExit(int pid, string root, Action<string> log)
        {
            using (var client = OpenProcess(QueryAndSynchronize, false, pid))
            {
                if (client.IsInvalid) { log("CLIENT REPORT process unavailable pid=" + pid); return; }
                var path = new StringBuilder(32768);
                uint length = (uint)path.Capacity;
                if (!QueryFullProcessImageName(client, 0, path, ref length) ||
                    !IsInstalledClient(path.ToString(), Path.Combine(root, "DNF60_ACT12", "ACT12"))) return;
                uint code;
                if (WaitForSingleObject(client, 0xffffffff) != Exited || !GetExitCodeProcess(client, out code))
                { log("CLIENT REPORT exit code unavailable pid=" + pid); return; }
                WriteExitReport(pid, code, DateTime.Now, root, log);
            }
        }

        private static void WriteExitReport(int pid, uint code, DateTime observedTime, string root, Action<string> log)
        {
            try
            {
                string executable = Path.Combine(root, "DNF60_ACT12", "ACT12", "DNF.exe");
                var events = new List<object>();
                string eventError = null;
                if (code != 0)
                {
                    // Windows can publish the crash event just after signaling
                    // process exit. This wait runs in the separate session
                    // monitor, after the game has already exited.
                    for (int attempt = 0; attempt < 7 && events.Count == 0; ++attempt)
                    {
                        try
                        {
                            using (var application = new EventLog("Application"))
                                for (int i = application.Entries.Count - 1,
                                    minimum = Math.Max(0, application.Entries.Count - 256); i >= minimum; --i)
                                {
                                    var entry = application.Entries[i];
                                    if (entry.TimeGenerated < observedTime.AddMinutes(-1)) break;
                                    if ((entry.InstanceId & 0xffff) != 1000) continue;
                                    string message = entry.Message;
                                    if (message.IndexOf(executable, StringComparison.OrdinalIgnoreCase) < 0) continue;
                                    events.Add(new { time = entry.TimeGenerated.ToString("o"),
                                        source = entry.Source, eventId = 1000, message = message });
                                }
                            eventError = null;
                        }
                        catch (Exception error) { eventError = error.GetType().Name; break; }
                        if (events.Count == 0 && attempt < 6) Thread.Sleep(500);
                    }
                }
                var report = new { time = observedTime.ToString("o"), pid = pid,
                    state = code == 0 ? "exit-code-zero" : "nonzero-exit", exitCode = "0x" + code.ToString("X8"),
                    applicationErrors = events, applicationErrorReadFailure = eventError };
                string folder = Directory.CreateDirectory(Path.Combine(root, "logs")).FullName;
                File.WriteAllText(Path.Combine(folder, "client-exit.json"),
                    new JavaScriptSerializer().Serialize(report), new UTF8Encoding(false));
                log("CLIENT REPORT pid=" + pid + " exitCode=0x" + code.ToString("X8") +
                    " applicationErrors=" + events.Count);
            }
            catch (Exception error) { log("CLIENT REPORT unavailable: " + error.GetType().Name); }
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
