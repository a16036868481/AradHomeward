# Client display recovery and local exit trace

The supplied preview.55 logs show client exit code `0x00000001` at 12:02:21
and 17:37:45 on 2026-12-02. Client exit preceded server shutdown and the save
backup. These sessions used persistent server mode. There was no matching
Windows application-error event in the existing exit report. The exact failing
instruction cannot be determined from these two logs alone.

The display compatibility layer now skips a reentrant frame while its Direct3D
device is inside Reset or final Release. Both calls can synchronously dispatch
window messages. The original Reset HRESULT and Release reference count remain
unchanged. This addresses a reproduced unsafe rendering path; it does not prove
that every Windows 10 exit has the same cause.

The client additionally writes `logs/client-native-<pid>.json` when an imported
ExitProcess or self-TerminateProcess call occurs. It records the exit code,
recent window/display-transition events, and module-relative call positions.
No exit is blocked or converted into success. This trace contains no memory
dump, account names, chat text, save contents or credentials, and is never sent
to GitHub or another service. Calls made by an external process or through a
different module's imports may not be recorded; `client-exit.json` remains the
independent process-exit report.

Event kinds: 1 = window message, 2/3 = Reset begin/end, 4 = failed native Present,
5/6 = Release begin/end. For kinds 3 and 4, `a` contains the unsigned HRESULT.
Windows may be unable to unwind optimized x86 frames; the direct exit caller
is retained even when additional frames are unavailable.

中文：这次修复显示设备恢复过程中的重复绘图风险，并补充退出前的本地诊断。
两份日志确认了客户端先退出、后台随后收尾，但不能单靠退出码确定具体崩溃点。
如果仍发生退出，请同时保留 `client-native-*.json`、`client-exit.json`、当天的
`control-*.log` 和 `server_log.txt`。日志只保存在本机，不自动上传。
