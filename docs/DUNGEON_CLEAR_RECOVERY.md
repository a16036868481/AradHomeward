# Dungeon clear acknowledgement recovery

## Updates through preview.75

The allowlist also covers First Spine (25, rooms 3818–3820). Four additional
rooms in Odesa (60, rooms 11110 and 11123) and Grozny (61, rooms 11207 and
11219) require the exact configured boss cell, one boss, unique instance IDs
and a matching list of initial templates. For these four rooms every initial
instance must have a server death notice. A missing monster or expired timer
cannot complete a room. A normal success, a scene change or a disconnect
invalidates the attempt. The bridge can only request a native check once.

Run `python tools/test_stalls.py` for transition and settlement regressions.
Set `ARAD_PREVIEW74_ZIP` to the matching preview.74 cumulative update and run
`python tools/test_stall_data.py` for archive checks in memory.

## GBL clear acknowledgement recovery

The compatibility bridge recovers one missing native boss acknowledgement in
GBL Laboratory (dungeon 111, boss map 13025, boss template 61108). It waits for
the server's committed boss-death notification and sends the normal boss-check
command once, using the authenticated player's actor and current sequence.
The native server still validates the command and owns settlement and rewards.

A normal acknowledgement, an existing clear notice, another room/run, a
disconnect, a malformed room packet, or another boss/dungeon prevents recovery.
An empty health bar or a client death request alone cannot trigger it.

The x86 runtime also guards a reproduced null-child read at client address
`009BDAA7`. Installation requires the exact surrounding instruction signatures.
An absent child uses the client's existing absent-parent branch; valid children
retain the original copy. It does not suppress arbitrary access violations.
`sceneContextGuardReady` in the per-client language diagnostic records whether
the guard installed.

## Verification

Run the bridge tests against the intended source directory and its dependencies:

```powershell
python tools/test_dungeon_clear_recovery.py /path/to/source/trainer
python tools/test_session_lifecycle.py /path/to/source/trainer
python tools/test_dungeon_permissions.py
python tools/test_lan_room.py
```

Build and execute `tools/test_scene_safety.cpp` with the x86 MSVC compiler. It
exercises the actual guard with absent, valid and zero-valued child fixtures,
stack/flags preservation, and changed-signature rejection.

In a separate disposable installation, verify both ordinary boss kills and a
deliberately omitted boss-check packet. Check the native clear notification,
result request, experience, card reward and repeated-claim behavior. A synthetic
protocol test does not replace real combat or another Windows-version test.

The current candidate passed both cases in a disposable Windows 11 installation.
In the real-client run, three ordinary AI companions killed the boss, native
settlement awarded experience and a free-card item/gold, and the result timeout
returned the character to town. Only the passive human observer's HP/regeneration
was raised to keep it alive; no fixture killed the boss. The native reward log
and consistent save snapshots verified the reward delta. The intermediate score
page was not captured. This is not real-host Windows 7/10 validation.

The Python 3.8 regression run also exposed eager room-lock initialization.
`RoomHost` now creates its change lock on the bridge's running event loop,
instead of binding it to a loop before the bridge thread starts. The regression
constructs a host before its loop, then contends on the same lock from that
host's loop. Guest fixtures also create their loop-bound objects in an isolated
async test context. Both bundled runtimes pass the full 170-test suite.

## 中文说明

此修复仅补偿 GBL教研究所中“服务端已经确认领主死亡，但缺少最后确认包”的分支。
确认、结算和奖励仍由原生服务端处理；换房、断线、正常确认或已有结算后不会重复补发。

客户端空对象保护针对已复现的 APC 房间崩溃，按原程序指令特征匹配后安装。
它不代表已解决所有闪退，也不代表召唤物卡门或所有假人职业技能已经修复。
当前候选已在独立的 Windows 11 测试副本中核对三名假人实际击杀领主、通关经验、
免费翻牌的道具和金币到账，以及结算超时后正常回城；领主没有由测试指令击杀。
被动观察用角色只提高了血量和恢复量。奖励由原生日志和一致性存档快照核对，
中间结算页面没有截图；这不等于已经完成 Windows 7/10 真机测试。

兼容运行库回归还发现房间操作锁创建过早，现已改为在实际桥接线程的事件循环中创建。
新增测试覆盖“先创建房间对象、再启动循环、并发竞争操作锁”，两套随包运行库的
170 项完整回归均通过；这项结果同样不代表已在独立 Win7/Win10 电脑复测。

## Remaining reports / 仍待排查

The intermittent carried-summon door stall and Launcher-companion heavy skills
remain unresolved. Separate reports show missing scene/UI backgrounds on an
affected Windows 10 computer and humanoid enemies stuck in a different room.
Those are separate investigations; this release does not claim them repaired.
No experimental native-APC switch is enabled by this update.

召唤物过门卡住和枪炮师假人的重火器技能仍未完成修复。另有 Win10 电脑出现
场景/界面底图变黑，以及另一处房间人形怪停滞的反馈，继续单独排查。
本次没有开启实验性原生 APC 战斗路径，也没有把这些问题标记为已修复。
