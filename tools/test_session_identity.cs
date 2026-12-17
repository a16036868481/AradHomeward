// Build with setup/ClientExitMonitor.cs and System.Web.Extensions.dll under
// .NET Framework. Pass a second build of this test (x86, named DNF.exe) to
// the x64 build. Both programs operate only on disposable test processes.
using System;
using System.Diagnostics;
using System.IO;
using Dnf60Lifecycle;

internal static class SessionIdentityTest
{
    static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--child")
            return Console.ReadLine() == "done" ? 0 : 1;
        if (args.Length != 1 || !Environment.Is64BitProcess)
            throw new ArgumentException("Expected an x64 test host and one x86 test program.");
        string image = Path.GetFullPath(args[0]);
        if (Path.GetFileName(image) != "DNF.exe") throw new ArgumentException("Expected DNF.exe.");
        string folder = Path.GetDirectoryName(image);
        for (int iteration = 0; iteration < 32; ++iteration)
        {
            var info = new ProcessStartInfo(image, "--child") {
                RedirectStandardInput = true, CreateNoWindow = true, UseShellExecute = false,
                WindowStyle = ProcessWindowStyle.Hidden
            };
            using (var child = Process.Start(info))
            {
                try
                {
                    // Do not wait for initialization. This is the failing case.
                    string path = ClientExitMonitor.RunningImage(child);
                    if (!ClientExitMonitor.IsInstalledClient(path, folder) ||
                        ClientExitMonitor.IsInstalledClient(path, Path.Combine(folder, "other")))
                        throw new InvalidOperationException("Incorrect process identity.");
                }
                finally
                {
                    child.StandardInput.WriteLine("done");
                    child.StandardInput.Close();
                    if (!child.WaitForExit(5000) || child.ExitCode != 0)
                        throw new InvalidOperationException("Test child did not exit cleanly.");
                }
                bool rejected = false;
                try { ClientExitMonitor.RunningImage(child); }
                catch (InvalidOperationException) { rejected = true; }
                if (!rejected) throw new Exception("An exited process was accepted.");
            }
        }
        Console.WriteLine("32 starts, different directories and exited handles passed.");
        return 0;
    }
}
