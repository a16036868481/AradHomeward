// Local, save-preserving updater for the supported ACT12 client.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

internal static class ClientRecoveryUpdate
{
    private const string ClientHash = "401165ae2de3148262121b749b8125f7fea4bca3613bdff3d73dec85fa36d46b";
    private const string Native = "DNF60_ACT12/ACT12/a12_live_score.dll";
    private const string Locale = "localization/manifest.json";
    private const string Pins = "setup/package-sha256.json";
    private static readonly UTF8Encoding Utf8 = new UTF8Encoding(false);
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 16777216 };
    private static readonly string Root = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory).TrimEnd('\\');

    private sealed class Change
    {
        internal string Name, Target, Temporary, Backup;
        internal byte[] Data;
    }

    private static string Hash(byte[] data)
    {
        using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").ToLowerInvariant();
    }
    private static string FileHash(string path)
    {
        using (var sha = SHA256.Create())
        using (var stream = File.OpenRead(path))
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }
    private static string At(string relative)
    {
        string path = Path.GetFullPath(Path.Combine(Root, relative.Replace('/', '\\')));
        if (!path.StartsWith(Root + "\\", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("更新路径超出游戏目录。");
        return path;
    }
    private static Dictionary<string, object> ReadJson(string relative)
    {
        return (Dictionary<string, object>)Json.DeserializeObject(File.ReadAllText(At(relative), Encoding.UTF8));
    }
    private static byte[] Payload()
    {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("ClientRecoveryNative"))
        using (var memory = new MemoryStream())
        {
            if (stream == null) throw new InvalidOperationException("更新文件缺失。");
            stream.CopyTo(memory);
            byte[] data = memory.ToArray();
            if (!String.Equals(Hash(data), ClientRecoveryPayload.Sha256, StringComparison.Ordinal))
                throw new InvalidOperationException("更新文件校验失败。");
            return data;
        }
    }
    private static List<Change> Prepare()
    {
        if (!File.Exists(At("DNF60_ACT12/ACT12/DNF.exe")) ||
            !String.Equals(FileHash(At("DNF60_ACT12/ACT12/DNF.exe")), ClientHash, StringComparison.Ordinal))
            throw new InvalidOperationException("请把 ApplyClientFix.exe 放到受支持版本的游戏根目录，与 AradHomeward.exe 放在一起。");
        byte[] native = Payload();
        var locale = ReadJson(Locale);
        var hashes = (Dictionary<string, object>)locale["runtimeHashes"];
        if (!hashes.ContainsKey(Native)) throw new InvalidOperationException("此版本的运行文件清单不受支持。");
        hashes[Native] = Hash(native);
        byte[] localeBytes = Utf8.GetBytes(Json.Serialize(locale) + "\n");
        var pins = ReadJson(Pins);
        var rows = new List<object>((object[])pins["files"]);
        bool nativeFound = false, localeFound = false;
        foreach (var value in rows)
        {
            var row = (Dictionary<string, object>)value;
            string name = Convert.ToString(row["path"]).Replace('\\', '/');
            if (name == Native) { row["sha256"] = Hash(native); nativeFound = true; }
            if (name == Locale) { row["sha256"] = Hash(localeBytes); localeFound = true; }
        }
        if (!nativeFound) throw new InvalidOperationException("此版本的完整性清单不受支持。");
        // Older packages did not pin the language manifest. Add that pin
        // while retaining every unrelated entry and selected language.
        if (!localeFound) rows.Add(new Dictionary<string, object> { { "path", Locale }, { "sha256", Hash(localeBytes) } });
        pins["files"] = rows.ToArray();
        var changes = new List<Change>();
        changes.Add(new Change { Name = Native, Target = At(Native), Data = native });
        changes.Add(new Change { Name = Locale, Target = At(Locale), Data = localeBytes });
        changes.Add(new Change { Name = Pins, Target = At(Pins), Data = Utf8.GetBytes(Json.Serialize(pins) + "\n") });
        foreach (var change in changes)
            if (!File.Exists(change.Target)) throw new InvalidOperationException("游戏文件不完整：" + change.Name);
        return changes;
    }
    private static void EnsureStopped()
    {
        foreach (string name in new[] { "DNF", "AradHomeward", "AradTrainer", "a12_server", "a12_registration_server", "python", "pythonw" })
            foreach (var process in Process.GetProcessesByName(name))
                using (process)
                    try
                    {
                        if (process.MainModule.FileName.StartsWith(Root + "\\", StringComparison.OrdinalIgnoreCase))
                            throw new InvalidOperationException("请先正常退出游戏与 GM，等待后台服务保存并关闭，再应用修复。");
                    }
                    catch (System.ComponentModel.Win32Exception)
                    {
                        if (name == "DNF") throw new InvalidOperationException("无法确认游戏已退出，请关闭游戏后重试。");
                    }
    }
    private static string Apply(List<Change> changes)
    {
        string id = DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N").Substring(0, 8);
        string backup = At("backups/client-recovery-" + id);
        Directory.CreateDirectory(backup);
        var committed = new List<Change>();
        try
        {
            foreach (var change in changes)
            {
                change.Backup = Path.Combine(backup, change.Name.Replace('/', '\\'));
                Directory.CreateDirectory(Path.GetDirectoryName(change.Backup));
                File.Copy(change.Target, change.Backup, false);
                change.Temporary = change.Target + ".clientfix-" + id + ".tmp";
                using (var stream = new FileStream(change.Temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    stream.Write(change.Data, 0, change.Data.Length);
                    stream.Flush(true);
                }
                if (!String.Equals(FileHash(change.Temporary), Hash(change.Data), StringComparison.Ordinal))
                    throw new IOException("暂存更新文件校验失败。");
            }
            foreach (var change in changes)
            {
                File.Replace(change.Temporary, change.Target, null);
                committed.Add(change);
            }
            foreach (var change in changes)
                if (!String.Equals(FileHash(change.Target), Hash(change.Data), StringComparison.Ordinal))
                    throw new IOException("应用后的文件校验失败。");
            return backup;
        }
        catch (Exception failure)
        {
            var restoreFailures = new List<string>();
            for (int i = committed.Count - 1; i >= 0; --i)
            {
                var change = committed[i];
                try
                {
                    File.Copy(change.Backup, change.Temporary, true);
                    File.Replace(change.Temporary, change.Target, null);
                }
                catch (Exception) { restoreFailures.Add(change.Name); }
            }
            if (restoreFailures.Count != 0)
                throw new IOException("更新失败，部分文件需要从备份恢复：" + String.Join(", ", restoreFailures.ToArray()) + "。备份：" + backup, failure);
            throw;
        }
        finally
        {
            foreach (var change in changes)
                try { if (!String.IsNullOrEmpty(change.Temporary)) File.Delete(change.Temporary); } catch { }
        }
    }
    private static void Report(bool ok, string backup, string error)
    {
        try
        {
            Directory.CreateDirectory(At("logs"));
            File.WriteAllText(At("logs/client-recovery-update.json"), Json.Serialize(new {
                ok = ok, time = DateTime.Now.ToString("o"), nativeSha256 = ClientRecoveryPayload.Sha256,
                backup = backup, error = error, savesModified = false,
                launcherAndGmModified = false, uploaded = false
            }), Utf8);
        }
        catch { }
    }
    [STAThread]
    private static int Main(string[] args)
    {
        bool silent = args.Length == 1 && (args[0] == "--apply" || args[0] == "--check");
        try
        {
            var changes = Prepare();
            if (args.Length == 1 && args[0] == "--check") return 0;
            EnsureStopped();
            if (!silent && MessageBox.Show("将修复当前目录的客户端显示恢复问题，并启用本地退出诊断。\n\n" +
                "存档、账号和 GM 启动方式会保留，原文件会先备份。\n\n游戏目录：" + Root + "\n\n现在应用修复？",
                "Client Recovery Update", MessageBoxButtons.OKCancel, MessageBoxIcon.Information) != DialogResult.OK) return 0;
            EnsureStopped();
            string backup = Apply(changes);
            Report(true, backup, null);
            if (!silent) MessageBox.Show("修复已应用，可以从 AradHomeward.exe 启动游戏。\n\n若仍退出，请保留 logs 中的 client-native-*.json 与 client-exit.json。\n\n备份：" + backup,
                "Client Recovery Update", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 0;
        }
        catch (Exception error)
        {
            if (!(args.Length == 1 && args[0] == "--check")) Report(false, null, error.Message);
            if (!silent) MessageBox.Show(error.Message, "Client Recovery Update", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
