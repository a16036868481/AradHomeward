# Changes

## v2.6.0-preview.109 · 2026-12-30

- In **Settings → Controls**, turn on **Hold to repeat**, select 4, 8 or 12 presses per second and save. The hint shows which key to hold in a dungeon. The default key is X.
- Remove the initial repeat delay and keep timing consistent across frames. Missed inputs during a stall are discarded. After switching away, release the key and press it again to resume.
- Simulated 10-second holds at 30, 60, 120 and 144 FPS produced 40, 80 and 120 presses for the three rates. Tested the settings interface offscreen on Windows 11. Live combat and physical Windows 7 testing remain unverified.

在「游戏设置 → 操作」开启「按住连发」，选择每秒 4、8 或 12 次并保存。副本内按住默认的 X 键即可连发，松开即停。取消起步等待，减少帧率对连发速度的影响。切回游戏后松开再按即可继续。原有开关、按键和频率设置均保留。

## v2.6.0-preview.108 · 2026-12-29

- Preserve the new room's vertex format, color writes, texture stages and shaders when the display recovers during game or chat scaling. This fixes a case where a valid draw produced a black background or incorrect colors.
- Preserve newer client edits when a second interruption occurs during recovery.
- Verified with offscreen Direct3D 8 on Windows 11 and injected display failures. Native Windows 10 and extended gameplay remain unverified.

修复显示中断后恢复旧绘制格式、颜色设置或着色器导致的黑背景和颜色异常。恢复中再次中断时保留游戏的新设置。游戏、聊天窗口和存档的使用方式不变。

## v2.6.0-preview.107 · 2026-12-29

- Keep the game's new geometry, indices and texture layers when scaling resumes after a display interruption. This addresses a cause of missing backgrounds, flicker and incorrect overlays.
- Reuse scaling buffers, account for them in the memory budget and release them with the game or chat pane.
- Verified on Windows 11 with offscreen Direct3D 8 rendering and injected failures. Native Windows 10 and long gameplay sessions remain unverified.

修复显示中断恢复时可能丢失新画面图层、导致背景变黑或闪烁的问题。复用缩放缓冲，在窗口关闭和设备重置时释放。保留原有显示设置、玩法与存档。

## v2.6.0-preview.106 · 2026-12-29

- Keep the next room's background and drawing area when the display drops out during scaling. Restore blending, depth and shader settings for the game and chat window.
- Handle another interruption while changing surfaces. A closing pane can now release its buffers in order, and a later frame can change textures even on the same surface.
- Verified with real offscreen Direct3D 8 rendering and simulated failures on Windows 11. Native Windows 10 and extended gameplay remain unverified.

修复换图时显示中断可能导致背景错乱、黑屏或遮挡异常的问题。恢复期间再次切换画面或关闭聊天窗口时，保留新画面并按顺序释放资源。保留原有画面设置、玩法与存档。

## v2.6.0-preview.105 · 2026-12-29

- Prevent stale backgrounds or a stalled frame when the display device recovers after the game has already selected new textures or a smaller drawing surface.
- Correct sampling at fractional window sizes and on extra-wide displays. Both game and chat panels keep the original display controls.
- Checked both rendering paths offscreen on Windows 11. Windows 10 hardware and extended gameplay remain unverified. No changes to saves, the server or gameplay.

修复显示设备恢复时旧背景覆盖新画面，以及切换绘制区域后画面可能卡住的问题。改善游戏和聊天窗口在非整数缩放与超宽分辨率下的像素错位。保留原有显示选项、存档与玩法。

## v2.6.0-preview.104 · 2026-12-29

- Recover when drawing the scaled game or chat window is interrupted before the driver closes the scene. This could prevent the next game frame from starting.
- Wait for a cooperative device before completing an interrupted draw. Leave scenes opened by the game alone and discard pending work on reset.
- Verified with real offscreen D3D8 rendering and simulated failures on Windows 11. Windows 10 hardware and extended gameplay remain unverified. Server, saves and gameplay are unchanged.

修复游戏或聊天窗口缩放绘制中断后，下一帧可能无法开始的问题。设备恢复后只收尾缩放组件自己开始的绘制。切换分辨率重置设备时清除旧状态。保留原有显示设置、存档和玩法。

## v2.6.0-preview.103 · 2026-12-29

- When importing a save, stop if a writer committed progress during the safety backup. Keep other writers out during the final restore.
- Bound lock retries for automatic backups. If an import times out, releasing the database does not resume the old request.
- Refuse to overwrite an export with a pending SQLite journal. Recheck for journals during preview, export and import.
- Verified using isolated saves on Windows 11. The database format, launcher interface, game binaries and display runtime are unchanged.

存档管理会在安全备份期间发现新进度时停止导入。长时间占用后不会自动继续覆盖。导出前也会检查目标文件是否还有未合并的数据库日志。保留原存档格式和操作界面。

## v2.6.0-preview.102 · 2026-12-29

- Start a fresh visit after the host confirms a normal exit. Restoring an older host backup can no longer replay that completed visit over the guest's local save. Keep interrupted visits recoverable.
- Reject delayed save confirmations from a previous connection. Preserve the existing warehouse if a room snapshot omits pet experience, name or charging status.
- Tested with isolated databases and loopback TLS on Windows 11. The game client and server executables are unchanged. Update both the host and guests.

修复来宾正常保存退出后，房主恢复旧备份可能导致来宾进度回退的问题。掉线后仍可重连找回未同步进度。旧连接不能再覆盖新连接的保存确认。联机传来的宠物信息不完整时保留原账号仓库。请房主和来宾一起更新。

## v2.6.0-preview.101 · 2026-12-29

- If the display device drops out while releasing a saved frame, retire the original handle when the device recovers. Avoid replaying old bindings over a new frame or submitting the game and chat prematurely.
- Keep partially initialized textures out of the edge filter and reuse a successfully created shader across interrupted setup.
- Verified using offscreen D3D8 rendering and simulated failures on Windows 11. Windows 10 and Windows 7 hardware and extended gameplay remain unverified. Save formats and gameplay are unchanged.

修复显示设备在清理画面时再次失效，导致资源未释放或过早绘制的问题。高清边缘处理只使用初始化完成的纹理。存档和玩法保持不变。

## v2.6.0-preview.100 · 2026-12-29

- Skip an invalid room update or draw when the old scene has already disappeared. Valid frames keep their original dispatch.
- Remember failed resets and temporary display loss for each device until it recovers. Defer simultaneous releases until rendering finishes.
- Tested with synthetic invalid receivers, overlapping display failures and offscreen D3D8 rendering on Windows 11. Windows 10 hardware and live dungeon play remain unverified.
- No server, gameplay or save format changes.

## v2.6.0-preview.99 · 2026-12-29

Retry warehouse reads during brief database contention and combine deferred account inventory refreshes. If a tab switch remains unconfirmed for 1.5 seconds, select Retry or switch back. Transfers and sorting stay disabled until a confirmed inventory arrives. Includes the preview.98 display fixes.

修复数据库忙时切换账号仓库可能一直没有响应的问题。短暂占用会自动重试，连续刷新会合并。等待 1.5 秒后可点原标签上的“重试”，也可切回另一仓库。收到对应列表后才能移动或整理物品。保留 preview.98 的画面恢复修复，存档格式不变。

## v2.6.0-preview.98 · 2026-12-29

Restore the game render target, depth, state and viewport after repeated driver rejections. Hold both game and chat output until the original bindings are restored, then use native presentation until the client resets the device. Includes preview.97 LAN save protection.

修复窗口缩放时驱动连续拒绝恢复画面，导致游戏继续绘制到临时缓冲区、背景变黑或闪烁的一种情况。恢复期间主画面和聊天栏同步等待，恢复后用原生方式显示，直到游戏重置显示设备。保留 preview.97 联机存档保护，存档格式不变。

## v2.6.0-preview.97 · 2026-12-28

Protect both ends of a LAN room transfer from incomplete character snapshots. Reject missing columns, pet records, progress tables and shared storage before confirming a save. Keep intentional empty sections and allow the complete snapshot to be sent again. Both peers should use this update.

修复联机存档缺少字段时，装备强化、材料数量或宠物状态可能被重置的问题。房主接收角色和来宾保存进度时都会检查完整性，避免把背包与旧仓库、旧任务或技能数据混在一起。正常清空仍可保存。请房主与来宾一起更新。保留 preview.96 的显示修复，存档格式不变。

## v2.6.0-preview.96 · 2026-12-28

If display recovery interrupts a scaling pass, the next game frame can be painted into the wrong surface. Preserve the original render target, depth, texture bindings and viewport until the device is ready. Release them before a reset or shutdown. Both rendering policies passed offscreen tests on Windows 11. Native Windows 10, Windows 7 and extended gameplay remain unverified.

修复缩放中途显示设备失效后，下一帧可能画到错误位置而导致黑屏的问题。设备恢复后先还原游戏原有的绘制目标、深度缓冲、纹理和显示区域。直接重置或退出时及时释放资源。保留 preview.95 的显示修复，不改变存档格式。

两种渲染配置均通过 Windows 11 离屏测试，尚未在 Windows 10 或 Windows 7 实机上验证，也未进行长时间实玩。

## v2.6.0-preview.95 · 2026-12-28

The game and chat panes now stop presenting together when the display device becomes unavailable, including native resolution and fullscreen. Scaled drawing resumes after a successful device check or reset. Failed resets still require a successful reset. Both rendering policies passed offscreen tests on Windows 11. Native Windows 10, Windows 7 and extended gameplay remain unverified.

显示设备失效时，游戏和聊天栏会一起暂停绘制，覆盖原始分辨率、缩放和全屏。短暂失效后，确认设备可用即可恢复缩放。若重置失败，则继续等待重置成功。保留 preview.94 的画面和局域网存档修复。

两种渲染配置均通过 Windows 11 离屏测试，尚未在 Windows 10 或 Windows 7 实机上验证，也未进行长时间实玩。

## v2.6.0-preview.94 · 2026-12-28

- Retry interrupted restoration of the game and chat render targets, texture bindings and viewport. Stop retrying when the device becomes unavailable. Refresh edge shader constants before drawing each enhanced pane.
- Keep the guest's final save transfer available while the host closes a room and a local checkpoint is still being written. The existing close deadline still applies.
- Tested both rendering policies offscreen on Windows 11. Long gameplay sessions and Windows 10/7 hardware remain unverified. Save formats are unchanged.

- 修复画面缩放后偶发的绘制状态恢复失败，降低闪屏、背景变黑和异常退出风险。修正高清模式下聊天栏边缘颜色异常。
- 修复房主关房时，来宾仍在写存档导致最后一次保存确认丢失的问题，保留关房超时限制。
- 两种渲染方式均在 Windows 11 上完成离屏测试，未在 Windows 10 或 Windows 7 实机上验证长时间游戏。存档格式不变。

## v2.6.0-preview.93 · 2026-12-28

- If Direct3D 8 cannot reset the display, stop submitting both game and chat frames until a reset succeeds. This includes fullscreen, native size and fallback rendering. Defer final device release until an active reset or frame finishes.
- Reduces a possible cause of crashes, flicker and black backgrounds during display recovery. Keeps preview.92 warehouse fixes and the save format.
- Tested offscreen on Windows 11. One early test process exited unexpectedly. Repeats and extended diagnostics passed. Physical Windows 10 and long gameplay sessions remain unverified.

显示设备重置失败后，游戏和聊天栏会暂停提交画面，重置成功后恢复。全屏、原始分辨率和缩放回退都适用。若在重置或绘制期间关闭窗口，等当前调用结束再释放设备。

此项修复针对画面恢复时可能引起闪退、闪屏和背景变黑的一条路径。保留 preview.92 的仓库修复和原存档格式。

Windows 11 离屏测试早期有一次测试程序异常退出，随后复测和加压测试通过。尚未在 Windows 10 实机上验证长时间游戏。

## v2.6.0-preview.92 · 2026-12-28

- Load account warehouse item rules outside the game socket loop and before acquiring the database write lock. Keep a compact placement index and use the installed archive when it differs.
- Match mixed-case item paths. Merge compatible older stacks when moving items, while respecting explicit empty slots and protecting locked or distinct items.
- Reject malformed item and pet fields before replacing shared storage. Recheck the active character and warehouse after loading the rules. No save migration. Includes preview.91 display recovery. Added post-reset pixel checks for both panes at 12 sizes. Offscreen tests ran on Windows 11. Windows 10 hardware and live gameplay remain unverified.

首次使用账号仓库时，在后台读取物品规则，避免长时间占用连接和数据库写锁。已为随包数据生成精简索引，自定义数据仍按实际文件读取。

修正 574 条因路径大小写而遗漏的物品规则。移动时可合并旧存档中属性一致的材料，保留手动指定的空格和物品锁定状态。切换角色、进入副本或关闭仓库后，旧操作不再继续写入。

导入前检查物品和宠物字段，避免异常数据造成背包刷新失败。沿用原存档格式，包含 preview.91 的显示恢复修复。新增 12 种尺寸下主画面与聊天栏重置后的像素校验。在 Windows 11 上完成离屏测试，尚未验证 Windows 10 实机和长时间实战。

## v2.6.0-preview.91 · 2026-12-28

- Release idle chat buffers even if the chat window stops drawing. Drop windowed scaling targets on entering fullscreen. Skip stale presents on a hidden chat window.
- Keep the retry delay across rapid resizes. If one pane repeatedly fails and the device is healthy, use native scaling for that pane until it is reopened or the device is reset. Device loss, failed state restoration and low memory still trigger device-wide protection.
- Check the 32-bit client's remaining address space before allocating new display buffers. Retains preview.90 LAN fixes and the existing save format. Both rendering policies ran offscreen on Windows 11. Windows 10 driver behavior and long gameplay sessions remain unverified.

隐藏聊天栏时，即使聊天栏停止刷新，也会释放闲置的绘图缓冲区。切换到全屏时清理窗口模式的缩放资源，避免向隐藏的聊天栏继续提交画面。

连续调整窗口大小时保留重试间隔。设备正常、单个窗口连续绘制失败时，仅该窗口暂时使用原生缩放。重新打开窗口或重置设备后可以恢复。设备丢失、状态恢复失败和内存不足时仍会保护整个设备。

新建画面缓冲区前检查 32 位客户端的剩余地址空间，为换图留出余量。保留 preview.90 的联机修复和存档格式。两条渲染路径均在 Windows 11 上完成后台测试，尚未在 Windows 10 实机和长时间实战中验证。

## v2.6.0-preview.90 · 2026-12-28

- Keep LAN heartbeats running while a guest saves progress. Skip overlapping automatic saves. On room closure, wait for the game connection to drain and check that the host has recorded the last save. If a reward arrives during the final transfer, request one fresh copy.
- Retire stale writers on reconnect without losing access to uncollected room progress. Check for local changes even when the host reports an unchanged final snapshot. Reject incomplete inventory, pet links and invalid shared storage ranges before replacing data.
- Includes earlier rendering, dungeon and inventory fixes. No save database migration. Upgrade both sides for confirmation of the final write. Tested over loopback on Windows 11. Physical Windows 10 and Windows 7 systems and live gameplay remain unverified.

局域网来宾同步存档时继续发送心跳，避免磁盘写入较慢导致房主误判掉线。关房时等待游戏连接收尾，核对房主已记录的存档。如果最后一次同步期间又收到奖励，自动再同步一次。

重连后保留房间内尚未取回的进度，阻止旧连接覆盖新存档。房主进度未变时也会检查本地存档冲突。收到缺失背包、宠物关联异常或仓库格子范围错误的数据时，保留原存档。

建议房主和来宾一起更新。保留此前的画面、副本和背包修复，存档数据库无需迁移。已在 Windows 11 后台回环联机测试，尚未在 Windows 10 或 Windows 7 实机及长时间实战中验证。

## v2.6.0-preview.89 · 2026-12-28

- Discard queued tower selections, door requests and death reports after a room change. Ignore incomplete life and monster death notices when deciding whether to block a door or request a boss check.
- Match automatic mail replies with their letter. Keep manual claims responsive after a timeout. Limit how long optional writes can hold the connection lock and isolate town updates by session.
- Cancel stale GM edits on character changes. Verify each selected item again before writing and before rolling back. Keep any replacement item or newer count intact. Clear stale merchant data when an actor ID changes hands.
- Cumulative update with the previous rendering and encounter fixes. The save format is unchanged. Tested on Windows 11 in the background. Physical Windows 10 systems and live combat still need field verification.

切换房间后丢弃上一场景排队中的死亡之塔结算、过门和死亡请求。角色或怪物状态消息不完整时，不据此拦截过门或补发领主检查。

修复自动领取超时后手动收信可能卡住的问题。修改器写入、仓库操作和摊位刷新遇到阻塞时缩短等待。假人编号被复用时清理上一摊位的信息。

切换角色后取消旧的在线修改，写入和回滚前都核对背包内容。换入新物品或数量已变化时，不再写回旧数值。保留此前显示和副本修复，存档格式不变。已在 Windows 11 后台验证，尚未在 Windows 10 实机刷图。

## v2.6.0-preview.88 · 2026-12-28

- Reset stale death state on a new dungeon attempt. Discard obsolete door commands after a death or a room change. Require unambiguous monster IDs before replaying a missing boss acknowledgement.
- Verify active party objects during transitions. Retry a busy companion lookup once. Keep reading the game connection when warehouse or pet refresh data is temporarily unavailable and clear stale inventory waits on character changes.
- Repair incomplete conditionals and pattern boundaries in 51 monster scripts. Restore the burrowing worm's exit action without changing King Nugol.
- Relay, resource and isolated x86 tests passed on Windows 11. Windows 10 hardware and live combat still need field verification.

修复死亡后直接重开副本可能无法过门的问题。角色死亡或已换房时丢弃过期的过门请求。领主与其他怪物编号冲突时停止补发结算确认，保留服务器原有结算判定。

换房时核对当前队员对象，减少读取失效对象导致的闪退。存档忙时短暂重试假人识别。仓库或宠物刷新失败时继续接收游戏消息，切换角色后不再等待上一角色的背包回包。

修正 51 份怪物脚本的分支和结束标记，修复普通戮蛊钻地后可能无法出土的问题。保留虫王原有动作。已在 Windows 11 后台验证，尚未在 Windows 10 实机和实际副本中复测。

## v2.6.0-preview.87 · 2026-12-28

- Windows 10 uses point sampling for integer scales and pixel coverage for fractional scales in both panes. Repeated failures or low memory return control to native presentation until a successful device reset. This can soften the image.
- Preserve device loss errors, prevent overlapping reset and presentation, and protect the scene update when a room is unloaded. Windows 11 and Windows 7 keep their usual edge filter when available.
- Hidden GPU readback and fault tests passed on Windows 11. Windows 10 drivers and live gameplay still need field verification.

Windows 10 的游戏画面和聊天栏使用更简单的缩放方式。整数倍保留像素边界，非整数倍按像素覆盖范围取样。显存或地址空间不足、连续绘制失败时暂时使用客户端原生显示，画面可能略软。设备成功重置后重新启用缩放。

修复绘制期间重复重置、设备丢失状态未传回及切换房间时读取失效场景对象的问题，减少闪屏、背景变黑和闪退风险。保留 preview.86 的资源修复。已在 Windows 11 完成后台测试，仍需 Windows 10 实机长时间游戏验证。

## v2.6.0-preview.86 · 2026-12-28

- 修复格斗家、圣职者部分技能的特效资源目录，补齐怪物、地图物件和技能引用的 283 组缺失图像。其中 15 组从包中恢复，91 组沿用现有素材，177 组使用新绘制的替代图像，部分外观会有变化。
- 纠正 32 段空动画、越界帧和错误的物件引用，修复 14 份动作脚本。为 1,488 组装备及特效图层补齐动作，保留原有帧。
- 已检查 852 个图像包的 6,024,690 帧。此版本完成了后台资源校验，尚未在游戏内逐场景实战验证。包含 preview.85 及之前的累计修复，服务端脚本、存档和小晶体处理保持不变。

## v2.6.0-preview.85 · 2026-12-28

- 简体中文商城补充“月下之赐教”礼包的空间要求。每套预留 9 格装扮、1 格装备给称号，并为消耗品留出空间。购买后请到“装扮 → 我的装扮衣柜”查看时装。
- 针对迷乱之村哈穆林和堕落的盗贼中投刀盗贼可能停在远处的反馈，扩大索敌范围，调整接近目标的方式。涉及 5 个房间、27 个刷新点，实际战斗表现仍待复测。
- 保留原有的道具发放、商城价格、背包容量、怪物攻击和掉落。包含 preview.84 及之前的累计修复。

## v2.6.0-preview.84 · 2026-12-27

- 修复暗精灵墓地领主邪龙切换吐息、召唤动作时可能发生的客户端闪退。保留每批 10 只鬼火头的设置。
- 对照 400 组怪物配置，修正包括邪龙在内的 30 份客户端配置，补齐缺失或错位的动作和技能参数。保留怪物基础属性、掉落、地图和玩家存档。
- Windows 11 标准版实测，鬼泣在领主房持续战斗超过 5 分钟。另一次带 3 名假人，邪龙两批共召出 20 只鬼火头，随后正常通关、领取免费翻牌奖励并回城。测试服直接进入原领主房，发布包不改变副本路线。其他同类怪物通过资源检查，未逐个实战。

## v2.6.0-preview.83 · 2026-12-17

- 南部溪谷的暴戾搜捕团男信徒和拳师倒地时，中间两个姿势各自停留的时间从 10 秒缩短到 0.1 秒。男信徒的武器动画同步调整，取消倒地时额外的水平冲力。
- 保留男信徒的连招起手和追击，修正追击命中后反复重启同一招的问题。炎猫妖松口时保留目标释放、定位和攻击范围重置，停止命中后重复松口。没有改动刷怪、数值、开门条件、掉落和存档。
- Windows 11 标准版使用 1 名测试角色和 3 名假人，进南部溪谷王者级三次。第二房的 12001、12011、12010 三种布局均清完 11 只怪并正常换房。前两轮在领主战中阵亡，第三轮换队友并提高测试角色属性后击败全部 3 名领主，完成结算、翻牌和回城。旧版实测能看到长时间悬停，未复现永久卡死。

## v2.6.0-preview.82 · 2026-12-17

- 修复客户端脚本索引与内容校验不一致的问题。涉及 63 个地图、223 个怪物相关脚本和 44 个场景物件条目。保留 preview.81 的脚本内容、怪物位置和奖励，服务端文件不变。
- 修正等长修改脚本时的校验更新逻辑，增加逐条检查。旧版打包程序保留单独的历史构建入口。
- 修复启动阶段读取客户端路径时可能导致会话监控进程异常退出的问题，避免窗口、手柄设置和退出记录失效。
- 在 Windows 11 上用 preview.81 复现城主宫殿 2420 房间加载闪退。更新后两个入口都能进。两次进入热血八番街，第二次清完第三房并进入第四房。两次进入绿都格罗兹尼均有怪物，第二次清完首房并在第二房战斗。测试使用单人角色，未覆盖所有路线、组队和其他系统。

## v2.6.0-preview.81 · 2026-12-17

- 针对热血八番街第三间和城主宫殿三个房间的进图闪退反馈，检查了两种八番街第三间布局，并修正同类地图的怪物出生点。涉及八番街、城主宫殿和龙人之塔共 61 个布局、225 处坐标。保留怪物数量、顺序、固定炮台、领主、掉落和开门条件。
- 补齐两种飞龙的动作和攻击数据，补全 7 份怪物 AI 的条件分支。调整八番街跳跃攻击的减速和落地时机，降低单帧漏执行的影响。
- 修正兼容头像和可破坏物件的资源引用。修复 7 个图像包中 13 张受损贴图，涉及格斗家、圣职者部分特效和迷妄之塔背景。无法还原的部分改用包内完好画面，效果可能略有不同。
- 在相关房间增加本地 room-check 记录，便于区分进房、加载和战斗阶段。原反馈没有崩溃日志，实际触发点和实机效果仍待验证。

## v2.6.0-preview.80 · 2026-12-15

- 登录前检查发现存档需要回滚或 Windows 只读属性时，先在 `saves/backups` 留存数据库和对应日志的原始副本并校验，再由 SQLite 处理原存档。保留已提交的进度。
- 健康存档继续走只读检查。文件被占用、备份空间不足或无法写入时给出单独提示。检测到存档主文件缺失但仍有日志时暂停初始化，避免误建空存档。
- 提供独立修复工具，旧版无需重建账号或重新安装。不要手动删除 `-journal`、`-wal` 或 `-shm` 文件。
- 在 Windows 11 上通过 106 项自动化测试，并分别使用标准版和兼容版的随包运行库复测旧版报错、独立修复、自动恢复和重复启动。未使用玩家存档，未在 Windows 7 实机上测试。

## v2.6.0-preview.79 · 2026-12-15

- 补齐八番街的镜之西切夫在无可指挥目标时的备用动作，修正树根操纵者的动作范围、召唤单位的攻击选择及若干攻击结束时的移动状态。
- 修正怪物倒地、落地与起身时越过动画末帧的问题。限制狄瑞吉的幻影和哥布林王高格的空中回跳循环。希特拉克的旋转动作在原有攻击结束后若仍未落地，会尝试下降并切回收招。
- 修正自爆、召唤、机关筛选、特效销毁和银勺团拐杖低血量换动作时的异常。优先重连已有素材，缺少对应素材时使用同类动作或省略缺失的附加层。保留地图布局、掉落表、通关条件与存档。
- 两种更新包各通过 93 项自动化检查。核对 1,484 张地图，继续追踪全部 838 个怪物编号及其引用。尚未逐图实战，动作与特效表现可能变化。
- Fixes invalid enemy actions, landing and knockdown frames, and summon cleanup. Adds recovery paths for airborne loops. Includes earlier fixes for Odesa, Grozny and Southern Dale. Both update variants passed automated checks. Live play remains unverified.

## v2.6.0-preview.78 · 2026-12-15

- 热血八番街两种沙袋房各有两只怪物的出生点移离上方墙壁。投掷兵按实际攻击动作、投掷物和冷却时间出招。麦吉的登场动作只播放一次，调整反击及滑铲间隔。
- 绿都第二间的风系稻草人分别使用冲刺和近距离退避，动作结束时停止移动。清除普通稻草人移动时的空动作，修正投树怪和附身桌子的远程攻击选择。
- 保留刷怪数量、掉落、开门判定和存档。相关怪物在其他房间也沿用修正后的动作。四种房间的本地日志新增 `room-check`，可核对进入、加载和初始怪物剩余数。
- 本次针对卡门和闪退风险做预防性修复，尚未用反馈者的存档完成游戏内验证。未改动 Windows 安全设置和崩溃报告程序。
- Corrects enemy attack selection, spawn clearance and dash recovery after reports of closed gates in Odesa and crashes in Grozny. Keeps saves, drops and gate rules intact. Automated checks passed. Live play still needs confirmation. A local `room-check` entry records loading and remaining initial enemies for the four affected room layouts.

## v2.6.0-preview.77 · 2026-12-14

- 南部溪谷的博克斯在地面蓄力，跳砸改为短跳并主动下落。使用同一动作的普通怪物也会同步调整。
- 欧克瑟冲刺后会自行转入下落攻击。即使丢失目标，也能触发下落。半血后的左右闪避改在避开墙壁和固定障碍的区域内随机落地。
- 保留原来的三名领主、掉落和通关条件。本次针对可能导致领主滞空或打不到的动作做预防性修复。已通过脚本模拟和资源检查，尚未在游戏内复现并验证。
- Southern Dale now uses a grounded wind-up and a shorter slam. Dash recovery can start without a target. Evasion destinations avoid blocked tiles and static obstacles. The encounter, drops and victory rules are unchanged. This preventive fix was tested with script simulations, without live gameplay verification.

## v2.6.0-preview.76 · 2026-12-13

- 为降低进入热血八番街炮塔房后闪退的风险，炮塔的普通和破损攻击都改用同副本已有的单发直线攻击，移除这两个动作中的连锁特效和附加烟雾。命中范围和伤害可能变化。
- 涉及 9 个房间、34 座炮塔。保留受击修复、怪物数量、掉落和开门条件。未改其他怪物共用的特效。尚未在游戏内复现并验证闪退。
- Odesa turrets now use one short-lived effect in both attack actions. The hit area and damage may differ. This preventive change leaves room layouts, drops and door rules intact. See VALIDATION.json for checks and limits.

## v2.6.0-preview.75 · 2026-12-13

- 修复死亡之塔等待菜单时接收和发送互相阻塞的问题。若缺少就绪通知，等待 15 秒后可再次手动选择。换层、回城和切换角色时清除旧选择。
- 修正冰龙斯卡萨的阶段计时、祭司动作和计时、炮台死亡、瞬移与跳跃等脚本中的错误。对缺少部分动作的怪物复用现有动作，保留原有刷怪和掉落配置。
- 热血八番街和绿都格罗兹尼共四个领主房，在房间、怪物名单和全部死亡通知吻合后，可补发一次通关检查。奖励和开门仍由服务端判定。
- 识别多人回城通知中的本人状态。缩短假人组队信息查询遇到数据库占用时的等待，查询失败时保留原队伍信息。
- Fixed a tower settlement stall, stale selections, party return state and invalid monster scripts. Four additional boss rooms can retry a missing clear check once after all initial deaths are confirmed. See VALIDATION.json for test coverage and limits.

## v2.6.0-preview.74 · 2026-12-13

- 热血八番街的兼容版炮塔现使用现有的攻击和受击动作。地堡受伤时不再调用越界的动作编号。
- 两类固定怪物在低血量时保留原外观，防止破损动作打断受击或死亡。9 个房间的 38 个固定怪物位置、数量、掉落及通关条件均保留。
- 已核对客户端与服务端脚本和更新包清单，尚未在游戏中复测玩家报告的场景。
- Fixed missing Odesa turret action paths and an invalid bunker event. Both types retain their normal appearance at low HP. Data checks cover all nine rooms. Live gameplay confirmation is pending.

## v2.6.0-preview.73 · 2026-12-12

- 一名玩家带 1 至 3 名假人组队时，将分给假人的普通怪物交由本机处理。队伍名单不完整或有其他真人时保留原有分配，其他玩家的召唤物保持原归属。
- 针对第一脊椎连续换房时复现的两处崩溃，遇到无效的低地址对象时跳过当帧对应调用，下一帧重新检查。
- 第一脊椎普通和任务领主房中，服务端确认领主死亡后仍未收到通关确认时，最多补发一次检查。离开房间或收到正常回执后撤销检查，奖励仍由原服务端结算。
- Guarded two room-transition crashes, kept ordinary enemies active in parties with one human and AI companions, and added a single fallback check for confirmed First Spine boss deaths.

## v2.6.0-preview.72 · 2026-12-12

- 修改器可批量放弃进行中的任务，清除所选进度，保留已完成记录和已发奖励。原有批量完成任务功能保留。
- 「背包清理」支持跨页勾选、全选本页和清空选择。「背包与装备」也可以删除勾选的普通背包物品。每格按整组删除，锁定物品、仓库、穿戴、宠物和装扮不参与批量删除。
- 角色离线后核对清单再确认。删除前自动备份，所选内容变化或写入失败时整批撤回。
- Abandon active quests or delete unlocked backpack stacks in batches while the character is offline. Both actions show a review list, back up the save and reject the entire batch if a selection changes.

## v2.6.0-preview.71 · 2026-12-11

- 修改器「游戏玩法 → 任务管理」增加「全选本页」和「清空选择」。已完成的任务自动跳过，翻页保留勾选与所选奖励，并显示本页之外已选的数量。
- 每批最多 100 项，选满后提示分批选择。确认前可以逐条取消，提交后刷新列表会清掉上一批勾选。
- The trainer can select unfinished quests on the current page, keep reward choices across pages and clear all picks. Each batch requires confirmation and is capped at 100 quests.

## v2.6.0-preview.70 · 2026-12-11

- 减少端口扫描、活动读取和摊位刷新引起的等待，改善拾取、接交任务和切换城镇时的响应。
- 在「已收邮件」右下角点「全领并删」可跨页领取附件。只清理由这次操作成功领取的邮件，保留纯文字信、已保存邮件和领取失败的邮件。
- 开启「卡坤武器兑换」后，角色 5 级起可领取一次本职业成长礼盒。武器兑换仍从 25 级开放。旧档已领取的记录和进行中的任务会随角色迁移。
- 接取「学习远古精灵语」后，在第二脊椎冒险级或更高难度击杀 GBL 主教即获一份远古精灵的文献，单刷和组队均适用。
- Reduced gameplay stalls during background checks. The inbox can collect attachments across pages and delete successfully claimed letters. Kagon offers a class-specific growth box at level 5 and exchanges coupons at level 25. The eligible bishop now grants the required document on the first kill for the active language quest.

## v2.6.0-preview.69 · 2026-12-10

- 修复副本换房时，客户端访问已失效的界面数据而闪退的问题。
- 修复带假人刷图时，掉落只有一名玩家参与分配却仍需等待掷骰的问题。多人参与时按原规则分配。
- Fixed a client crash caused by invalid UI context during a dungeon room transition. Uncontested dungeon drops skip the dice animation.

## v2.6.0-preview.68 · 2026-12-09

- 炽星魔盒新增雷米的援助和亚米、哈艮地、玛巴斯三种宠物蛋。每次开启消耗 4 把魔锤。
- Added Remy's Touch and the Amy, Haagenti, and Marbas pet eggs to the standard Amazing Box. Each box uses four hammers.

## v2.6.0-preview.67 · 2026-12-09

- 拍卖上架时优先填入最近一笔实际成交价。没有成交记录时，使用道具参考价或当前假人拍卖报价，价格仍可手动修改。
- 普通无人出价的挂单，一口价在参考整单价的 80% 到 120%（含两端）时可被系统收购。系统收购成交不影响下一笔参考价。
- 埃菲尔的救急药调整为 13,333 金币，埃菲尔的魔力药调整为 11,667 金币。
- Improved auction price suggestions, expanded buybacks to 80–120% of the reference lot price, and updated the two Elffe potion prices.

## v2.6.0-preview.66 · 2026-12-08

- 用编号和名称核对了 1,939 条参考单价，并调整假人摊位和拍卖行供货价格。摊位按显示单价和实购数量扣款。
- 符合条件的普通玩家挂单可由系统按一口价收购。挂单须无人出价，且整单一口价不超过参考总价的 80%。成交邮件扣除手续费并退回押金。
- Updated NPC stall and auction prices and added automatic purchases of eligible player listings within 80% of the reference lot price.

## v2.6.0-preview.65 · 2026-12-08

- 默认升级 SP 从升到 2 级时的 30 点开始，以后每级多 1 点，至 60 级累计 3,481 点。任务和技能书的 SP 照常，覆盖升级保留角色已累计的 SP。
- 修复拍卖行把部分汉字误判为数字的问题。搜索「自然亲」可以找到整套自然亲和装备。
- 修复组假人换房时，玩家召唤物被分配给假人驱动而卡在入口的问题。已在洛兰用一名召唤师和三名假人实测机甲赫德尔换房后继续行动和攻击。
- Adjusted level-up SP, fixed Unicode partial-name searches in the auction house, and kept player-owned summons active across room transitions with AI teammates.

## v2.6.0-preview.64 · 2026-12-07

- 修复死亡之塔结算时，服务器尚在处理奖励就点选「回城」「再次挑战」或「选择其他地图」，按钮可能没有反应的问题。
- 在 Windows 11 验证三项操作都能在等待服务器就绪后生效。
- Fixed Death Tower settlement actions that could be dropped while the server was processing rewards. Verified return to town, retry, and choosing another dungeon on Windows 11.

## v2.6.0-preview.63 · 2026-12-07

- 副本开门后，只计算真人队友是否到达入口。一名玩家带三个假人时，玩家到门就可以带全队换房。
- 在 Windows 11 的洛兰实测两次四人队伍换房，其中一次三名假人都在门外。
- Dungeon doors count human party members after opening. A single player can take all three AI companions into the next room.
- Verified two room transitions in Lorien on Windows 11, including one with all three companions outside the doorway.

## v2.6.0-preview.62 · 2026-12-06

- 副本房间清怪后，按队伍位置错开假人的跟随点。移动轨迹不足时，现有寻路会用近期轨迹或队长当前位置重新计算跟随点。
- 七个基础职业的假人优先选择当前转职已学会且可施放的职业技能，继续遵守原有目标、冷却和 MP 规则。

## v2.6.0-preview.61 · 2026-12-06

- 在 GM 工具的「游戏玩法 → 活动管理」添加「卡坤武器兑换」。活动默认关闭，可设置起止时间。
- 活动期间，25 级及以上角色可找西海岸的卡坤领取一次成长礼盒。两种旧兑换券都能按一张兑换一件本职业成长武器。
- 通过原生任务交付扣券和发奖。已核对过期、缺券、错误奖励选项和重复交付，并验证覆盖安装保留旧存档。
- 合入本地窗口缩放与聊天窗稳定性修复，并保留角色实际获得的副本难度。
- Windows 11 已验证 GM 开关和客户端任务显示。独立 Win7／Win10 实机及卡坤对话中的完整交付仍待验证。

## v2.6.0-preview.60 · 2026-12-06

- 修复 GBL教研究所中服务端已确认领主死亡、但缺少最后结算确认的分支；只在目标领主的原生死亡通知后补发一次正常确认，结算和奖励继续由原生服务端校验。
- 组队实战验证三名假人正常击杀领主、一次结算、经验和免费翻牌道具/金币写入存档，结算后正常回城；重复请求不重复发奖。
- 保护已复现的 APC 房间客户端空对象读取。按原程序指令特征安装，保留原有缺省分支，不屏蔽任意异常。
- 兼容运行库的房间锁改为在实际桥接循环中创建，避免锁绑定到启动前的其他事件循环；新增并发竞争回归。
- 两套随包 Python 运行库各 170 项回归通过。宿主为 Windows 11；没有宣称已完成受影响 Win10 电脑或独立 Win7 电脑实测。
- 召唤物卡门、枪炮师假人重火器技能，以及新反馈的 Win10 画面底图变黑和特定房间人形怪停滞，仍单独排查，本版不宣称这些问题已修复。

## v2.6.0-preview.59 · 2026-12-05

- 修复实体“技能类型扩充券”（821）及“技能类型礼包”（838）：解锁和扣券在同一次原生事务中完成，保留原 SP、技能和快捷栏，立即显示两套技能按钮；重复使用和失败操作不会浪费道具。
- 修复账号仓库第一格已有物品时无法继续存入；存入采用安全的空位或兼容堆叠查找，仓库内换位仍校验目标状态。
- 修复 GM 账号首次通关后难度选择被降回冒险级的显示；普通账号继续按原规则解锁。
- 修复暗精灵墓地兼容守门人缺少对话字段、显示 CStringManager 错误的问题，保留四种目标怪的击杀条件。
- 修复“商人显示”连续保存时焦点重入造成的界面卡住。
- 复核“难找的宝物”随机洞穴任务和拍卖系统库存，普通交任务、奖励及连续购买通过；没有删除任务或库存。
- 两套随包 Python 运行库各 158 项回归测试通过。召唤物偶发卡门、受影响 Win10 主机和独立 Win7 主机仍不标记为已验证修复。

## v2.6.0-preview.58 · 2026-12-04

- 修复奥西里斯神的意志等使用称号/装备作为材料的设计图，保留原生材料扣除、成品发放与事务回滚。
- 制作材料跳过已锁定、过期及非背包中的物品；103 个原生制作/回滚场景及游戏内制作按钮实测通过。


- Repair per-member first-clear permissions when a new guest clears King with a veteran leader. Preserve higher unlocks and existing rank requirements.
- Generate active prophecy-book quest rooms for human and AI parties; retain the original quest and difficulty conditions.
- Add six persistent merchant visibility categories, native stock-title matching and a goods/location directory to the existing GM settings tabs.
- Deduplicate unbid NPC auction supply before count/paging; preserve human listings, active bids and differing price/enhancement variants.
- Keep town merchant actor/store traffic out of active dungeons and discard stale town restore caches on dungeon entry.
- Package and migrate the three auxiliary mentor rule files with the saved PVF. Full/update archives continue to preserve player saves and preferences.
- 修复新来宾跟随老玩家首次通关王者后仍未解锁下一城镇，以及多人/假人队伍跳过预言书任务怪房间的问题。
- GM 原设置页增加商人分类显示、摊位编号/商品/地图搜索与位置库存查询，显示偏好保存在 saves。
- 系统拍卖供货先去重再分页，保留真人挂单、已有出价拍品和不同价格/强化的条目。
- 隔离城镇商人的离场、移动、状态及摊位通知，避免与副本实体编号混用；进入副本清空旧城镇显示缓存。
- 补齐存档迁移后的三份师徒辅助规则文件。完整包及更新包不覆盖活动存档或个人设置。
- Validation: 138 regression tests on each bundled Python runtime; native party settlement, 33 quest-spawn cases, four normal quest turn-ins/rewards, 33 maps at three stall counts, live visibility and live dungeon/stall-rebuild checks. See [test scope and outstanding verification](docs/GROUP-FEEDBACK-20261204.md). Separate affected Windows 10/7 hosts and the localized auction-name input path remain unverified.

## v2.6.0-preview.57 · 2026-12-03

- Back up and convert legacy physical revival-coin item 1 into the usable consumable 42 while offline. Preserve quantities, locks, mail gold, other items and existing currency balances; repeat runs do not duplicate coins.
- Normalize legacy GM grants to the usable coin and exclude the internal PvP-currency placeholder from item grants. Character currency editing remains available.
- Limit GM cleanup filters to supported native inventory regions and preserve the native service's detailed error message. Deleting inventory items still requires leaving the character.
- Include recent skill-list wheel focus recovery, quest grouping and item filters, and guarded display-device transitions with local client-exit diagnostics. These do not establish that every Windows 10 crash has been fixed.
- 异常复活币在服务关闭时先备份，再按原数量转换为可用道具。保留锁定、邮件金币、其他物品与已有货币余额，重复运行不重复发币。
- GM 发放旧编号时自动使用正常复活币，不再提供内部胜点占位道具；角色属性里的货币编辑仍可使用。
- 背包清理去掉无效区域并显示实际错误原因，删除仍要求先退出角色，避免在线缓存覆盖修改。
- 累计包含技能列表滚轮焦点恢复、任务分组和物品筛选，以及显示设备切换保护和本地退出诊断。未将其视为所有 Win10 闪退均已解决。
- Verification includes actual use of a converted coin, GM inventory queries, backed-up migration and rollback, both bundled Python variants and archive save exclusions. The affected player's save and separate Windows 7/10 hosts were unavailable.
- 已实测转换后的复活币使用到账、GM 背包查询、备份迁移与失败回滚，并检查两套 Python 和压缩包的存档排除。未取得该玩家原存档，也未在独立 Win7/Win10 电脑复测。

## v2.6.0-preview.56 · 2026-12-02

- Store player progress in the top-level `saves` folder. Full packages exclude active saves and personal settings. First launch backs up and migrates legacy saves, retains the original database and can recover from verified automatic backups.
- Replace the native server's timed test mode with its persistent service mode. Two supplied player sessions stopped exactly 3,600 seconds after startup; the client then disconnected. The launcher now records abnormal client exits separately.
- Fix movement-only controller input by passing actions to the game's native keyboard state. Add SDL mappings and generic HID detection for XInput, DirectInput and supported Switch/PlayStation controllers, including disconnect and focus-loss key release.
- Apply chat layout changes outside rendering, complete requested item unlocks immediately, remove the unusable gold bag from grants and stalls, and use an exact per-map material-stall limit. Retain the shared account vault and room save synchronization.
- 存档统一到根目录 `saves`。完整包不包含活动存档和个人设置；首次启动先备份再迁移旧存档，保留原文件，并可从校验通过的自动备份恢复。
- 本机服务改为持续运行，修复玩家日志中启动恰好一小时后停服、随后游戏断开的情况。客户端异常退出会单独记录。
- 修复手柄只能移动的问题：动作进入游戏原生键盘状态，扩展 XInput、DirectInput 和受支持的 Switch、PlayStation/HID 映射，断开或失焦时释放按键。
- 聊天布局调整移到正常更新流程；道具确认解锁后立即生效；移除无作用金币袋的发放与摆摊；每张地图的材料摊数量按填写值生效。保留账号仓库和联机存档同步。
- Validation used Windows 11, virtual controllers, real local services and an isolated fresh installation. An affected Windows 10 PC, a Windows 7 PC, physical controller mode combinations and two physical LAN PCs were not retested. See `VALIDATION.json`; other Windows 10 crash causes remain unconfirmed.
- 验证使用 Windows 11、虚拟手柄、真实本机服务及独立全新安装。未在受影响 Win10、Win7、实体手柄各模式或两台实体联机电脑上复测；其他 Win10 闪退原因尚未确认，详见 `VALIDATION.json`。

## v2.6.0-preview.55 · 2026-12-01

- Replace the chat position buttons in Settings with a native-style checkbox to hide the side chat window. In-game chat remains available while the side window is hidden. The game saves the checkbox state and remembers the previous position.
- 游戏设置里的聊天位置按钮改为「隐藏侧边聊天窗」复选框。收起侧窗后仍可在游戏内聊天。游戏会保存勾选状态和原来的聊天位置。

## v2.6.0-preview.54 · 2026-12-01

- Choose in-game, left or right chat in the original game settings. The external chat pane follows the game window when it resizes. The selected layout is restored after restarting and entering a character.
- 游戏设置新增「聊天窗口」，可选游戏内、左侧或右侧。侧边聊天窗跟随游戏窗口缩放，重新启动并进入角色后恢复已保存的位置。

## v2.6.0-preview.53 — 2026-12-01

- Center the five bottom toolbar icons in all three button states.
- Bring local characters into LAN rooms and sync their progress back. Add room item grants for the guest's own active character.
- Add a shared account vault for bound equipment and other inventory items. Capacity follows the highest character vault tier on the account.
- Fix summon placement when changing dungeon rooms, apply the per-map material-stall cap, and allow player damage against duel bots to start at 1%.
- 底栏五个图标居中，普通、悬停和按下时位置一致。
- 本地角色可带进局域网房间并同步进度。来宾可用 GM 工具给自己的在线角色发放物品。
- 增加账号仓库，可存取绑定装备等道具。容量跟随账号内最高的个人仓库档位。
- 修复召唤物随角色进入副本下一房间时的位置，修正每张地图的材料摊上限，玩家对决斗假人的伤害倍率可从 1% 起调。

## v2.6.0-preview.52 — 2026-11-30

- Confirm game process exit before shutting down services and backing up saves. Record the process ID and exit code in the control log.
- Release chat and game rendering resources on the rendering path when windows are hidden, minimized or destroyed. Resume scaled rendering after recovery.
- 启动器在确认游戏进程退出后再关闭服务和备份。控制日志记录进程 ID 和退出码。
- 聊天框和游戏窗口隐藏、最小化或关闭时，在渲染流程中释放资源。窗口恢复后继续渲染放大的画面。

## v2.6.0-preview.51 — 2026-11-30

- Improve outlines and text at enlarged game and chat sizes with a single GPU pass. Retain the compatibility scaler for devices that cannot run the new shader.
- Check 16 pairs of game and chat sizes, mouse coordinate mapping, and viewport restoration. Verify 960 × 720 windowed and 1685 × 1440 fullscreen in the client.
- 游戏画面与聊天框放大时使用单遍 GPU 边缘重建，改善角色轮廓、图标和字形。显卡无法运行新着色器时自动使用兼容缩放。
- 核对 16 组游戏画面和聊天框尺寸、鼠标坐标及视口恢复。实机验证 960 × 720 窗口和 1685 × 1440 全屏。

## v2.6.0-preview.50 — 2026-11-30

- Choose effects for 11 events in the desktop trainer. Drop and clear XP use multipliers, party XP uses a bonus percentage and paid clear cards use a chance of double rewards. Existing settings show their effective values.
- Fix GM workbench crashes and refresh character progression after a level edit. Restore town access for characters whose access depended on GM commands.
- Improve game and chat clarity at scaled window sizes. Run services in the background and manage them through the desktop trainer.
- GM 工具的 11 项活动可直接选择效果。掉落和通关经验选倍率，组队经验选额外百分比，金币翻牌选双倍奖励概率。已有配置按实际效果回显。
- 修复 GM 工作台闪退，修改等级后重算角色成长属性。修复关闭 GM 权限后无法从赛丽亚房间进入城镇的问题。
- 改善窗口放大后游戏与聊天框的清晰度。服务在后台运行，管理功能集中到桌面 GM 工具。

## v2.6.0-preview.49 — 2026-11-29

- Fix garbled names and descriptions for 50 graded cube materials in the Simplified Chinese client, including Grade 3 Clear Cube Fragments (item 2002). Existing stacks display the corrected tooltips after restarting the game.
- 修复简中客户端 50 种分级晶块的名称和说明乱码，包括 3 级无色小晶块（编号 2002）。重新启动游戏后，背包里已有的晶块也会显示正确的提示。

## v2.6.0-preview.48 — 2026-11-29

- Fix login runtime extraction failures `0x8000809F` and `0x800080A0` by using a per-user cache and retrying in the game folder when needed. Both login backends remain 64-bit.
- Add **Manage saves** to the launcher. Export accounts and progress, including LAN guest saves, as a SQLite file. Import checks the file and backs up the current save before replacing it.
- Split large GM item grants into attachments that fit the mail limit. An order for 10,000 Clear Cube Fragments arrives as 9,999 plus 1, and unclaimed attachments stay in the mailbox when the material inventory is full.
- 修复登录运行库解包报错 `0x8000809F` 和 `0x800080A0`。64 位登录服务使用独立缓存，必要时切换到游戏目录内的备用缓存。
- 启动器新增「存档管理」。可导出账号、角色及联机来宾进度。导入前验证文件并备份当前存档。
- GM 工具按邮件附件上限拆分大批量发放。发放 10,000 个无色小晶块会分为 9,999 和 1，材料栏满时未领取的附件留在邮箱。

## v2.6.0-preview.47 — 2026-11-29

- Restore inventory opening for 178 fixed gift packages and 136 reward boxes, including supported packages already claimed from mail.
- Preserve configured avatar attributes, reward durations and quantities. Keep the package if the full set of rewards cannot fit in the inventory.
- Exclude shop-only packages and packages with unavailable rewards from GM grants.

## v2.6.0-preview.46 — 2026-11-29

- GM forced sign-out removes the selected town companion or stall owner. A signed-out stall owner stays offline during automatic restocking.
- Fix item search in the bulk-grant list and GM item picker with the bundled Python 3.8 runtime. Searching for the Ancient Spirit elixir returns item 7440.
- GM 强制下线只移除选中的城镇假人或摆摊假人。已下线的摊主在自动补货时保持下线。
- 修复 Python 3.8 下批量发放列表和 GM 道具选择器的查询错误。搜索远古精灵的秘药会返回编号 7440。

## v2.6.0-preview.45 — 2026-11-29

- Scale the game and chat panes together using point sampling and DPI-aware output. Correct the bottom menu, Lorien hotbar backgrounds and overlapping dungeon minimaps.
- Restore the local character's normal visibility when skipping the first town quest guide.
- Consolidate duplicate trainer grants, use Ancient Spirit elixir 7440 and repair unclaimed trainer mail with the expired elixir. Apply the configured town and entrance populations and regional material stall limit.
- 游戏画面和聊天框同步缩放，采用像素点采样并适配 DPI。修复底栏菜单、洛兰快捷栏黑底及副本小地图重叠。
- 跳过首次城镇任务引导时恢复本地角色的正常显示。
- 合并修改器中的重复发放项，使用远古精灵的秘药 7440，并修复修改器已发出但尚未领取的旧版秘药邮件。城镇、入口假人数量和地区材料摊位上限按配置生效。

## v2.6.0-preview.44 — 2026-11-28

- Fixed room changes overlapping the revival countdown. Single-player and LAN sessions reject delayed room requests after death and allow room changes again when the player's revival is confirmed.
- 修复角色倒地后，迟到的换房请求与复活倒计时冲突的问题。单人和局域网模式在确认本人复活后恢复换房。

## v2.6.0-preview.43 — 2026-11-28

- Start a bundled x64 login service when Windows lacks the API required by the standard CET-compatible apphost. Startup diagnostics report which service runs and its bitness.
- The separate Windows 7 SP1 x64 compatibility test package uses an x64 .NET 6 login service. The fallback launch, local sign-in and backups were tested on Windows 11 with the unavailable API simulated.
- 系统缺少相关接口时，启动器自动使用 64 位兼容登录服务。启动检查会显示选用的登录程序和位数。
- 独立的 Windows 7 SP1 64 位兼容测试包使用 .NET 6 x64 登录服务。已在 Win11 模拟接口缺失时验证启动、账号登录及备份。

## v2.6.0-preview.42 — 2026-11-27

- Using the Unlimited Owl in town opens the character's warehouse from the inventory or quick bar. It uses the native five-minute cooldown and can be reused.
- 修复城镇中从背包或快捷栏使用无限猫头鹰时无法打开金库的问题。使用后按原有的 5 分钟冷却计时，道具可重复使用。

## v2.6.0-preview.41 — 2026-11-27

- In the native trainer, open **Overview → Town movement speed** and enter a whole percentage from 0 to 100. Save to apply it in town. Existing speed preferences carry forward.
- Fixed interruptions in the town walking animation when moving at a reduced speed.
- 城镇移动速度移到 GM 工具的「概览」。可输入 0–100 的整数，保存后在城镇生效，旧速度设置会自动沿用。
- 修复减速后按住方向键行走时动画反复停顿的问题。

## v2.6.0-preview.40 — 2026-11-27

- Under **Settings → Controls**, set town movement to 25%, 50%, 75% or 100% of your character's usual pace with their current equipment.
- **Hold to repeat** has its own switch. It starts off, defaults to **X**, and remembers the selected key and rate when you switch it off. Choose 4, 8 or 12 inputs per second and select **Save** to apply the settings.
- 游戏内「游戏设置 → 操作」可直接调整城镇步速，支持当前装备原速的 25%、50%、75% 和 100%。
- 「按住连发」可独立开启或关闭。新配置默认关闭，默认按键为 X。可选每秒 4、8 或 12 次，关闭后会记住频率与按键。

## v2.6.0-preview.39 — 2026-11-27

- The original in-game Settings panel now offers 13 fixed 4:3 window sizes plus Fit to screen. Eight new presets range from 1344 × 1008 to 2880 × 2160. The game remembers the chosen size and fits both the game and the side chat into the available desktop space.
- The launcher can start local login and management services when another program occupies their default ports. Startup diagnostics record which ports were selected and identify certificate, database and service startup errors.
- 游戏原版设置新增 8 档大窗口，最高 2880 × 2160。保存后重启会记住所选尺寸，右侧聊天框随主画面缩放。
- 登录服务能在默认端口被占用时切换到可用端口。遇到启动问题，可在游戏目录下的 `logs/login-startup.json` 查看本次启动记录。

## v2.6.0-preview.38 — 2026-11-25

- Hosting a room uses available local and virtual IPv4 networks automatically.
- Share one invitation with all guests. Joining tries shared network paths and verifies the room identity before signing in.
- Follow the [LAN room guide](docs/LAN.md) to bring your saves forward.

## v2.6.0-preview.37 — 2026-11-25

- Fixed a returning LAN guest being refused after the host edited their character. The trainer keeps guest accounts at ordinary player permissions.
- On rejoin, the host backs up the save and repairs affected guest permissions in place. The original guest account, character and progress are preserved.
- Existing hosts can migrate their save while guests continue using the original installation and player name. See the [LAN room guide](docs/LAN.md).

## v2.6.0-preview.36 — 2026-11-24

- Added window presets from 640 × 480 to 1280 × 960 and a fit-to-screen setting. The package defaults to 960 × 720.
- Kept the game's aspect ratio and aligned mouse input with the scaled viewport.
- Added XInput controller bindings for movement, combat and shoulder-button skill shortcuts. The game releases mapped keys on focus loss, disconnection or exit.
- Added a settings dialog in all five launcher languages with saved window and controller preferences.

## v2.6.0-preview.35 — 2026-11-23

- Reduced the first-use game mixer volume to one quarter of the current Windows output volume.

## v2.6.0-preview.34 — 2026-11-23

- On first use of an output device, the default game mixer volume starts at half the device's current Windows volume. The game also keeps manual mixer adjustments.

## v2.6.0-preview.33 — 2026-11-23

- Added a mode selection screen to both launcher variants, with labels in all five supported languages.
- Single-player opens the local account list or name-only account creation. Multiplayer offers hosting with a local account and joining by invitation and player name.
- Added a cancel button to the join dialog and updated the bilingual illustrated guide for both modes.

## v2.6.0-preview.32 — 2026-11-23

- Kept learned skills, both plans and skill shortcuts when saving the current class. Editing either plan's remaining SP refreshes the game immediately, including when a plan has no learned skills.
- Restored skill-contract costs along with learned skills when a class change fails, and localized the skill plan buttons.
- Added LAN connection checks that tolerate brief delays and release stale guest slots. A new UDP source port can replace an idle entry when all slots are in use.
- Rejoining after a disconnect uses the previous invitation and player name and loads the guest's saved character progress.

## v2.6.0-preview.31 — 2026-11-22

- Restored seven legacy pet evolutions. Turning in an eligible quest evolves the equipped pet, preserves its identity and progression, and consumes the required materials in the same transaction.
- Renamed the launcher actions in all five languages. The buttons now identify solo play, hosting a LAN game and joining a LAN game.

## v2.6.0-preview.30 — 2026-11-22

- Restored Seria's automatic introductory quest after finishing the tutorial or using Return to town. Repaired four blocked quest steps in the Birken, Cartel and Riku routes.
- Checked prerequisites, objectives, drops and completion records across 2,179 indexed quests.

## v2.6.0-preview.29 — 2026-11-22

- Game audio uses the current Windows output volume and mute. On first use of a device, an untouched game mixer slider starts at 35%. User mixer settings take precedence on subsequent starts.
- The Windows ZIP extracts directly into the destination folder. The four English-named programs share that folder with the game data and runtime.

## v2.6.0-preview.28 — 2026-11-22

- The full Windows ZIP includes the startup repair and opens the compatibility account window by default. Each installation manages its own account window.
- A successful startup check displays the game entry. The detailed report is saved locally for troubleshooting.

## Startup repair for v2.6.0-preview.27 — 2026-11-22

- Each installation manages its account window separately. The compatibility window can open while an older launcher still holds the global account-window lock.
- Repeated starts bring the existing compatibility window forward. The repair ZIP selects that window directly and refreshes startup and language integrity checks.
- A Windows test reproduced the previous startup failure with a controlled launcher exit and the old mutex held. With the repair applied, the account window opened, diagnostics passed and the game reached character selection.

## v2.6.0-preview.27 — 2026-11-22

- Start a private LAN room from the saved-account screen. The room window shows the address, connected guests, and a copy-invitation button. Guests join by invitation and player name.
- Guest progress is saved on the host PC and can be resumed from the same guest installation. Room closure disconnects guests. Exiting the host game closes the room and saves a backup.
- Recover from an early original-launcher error by opening the compatibility account window. Startup diagnostics verify the archived runtime using the bundled file manifest.
- The complete Windows ZIP includes the launcher, LAN room features, current trainer, and bilingual illustrated instructions.

Local Windows tests verified room creation and closure, guest sign-in to character selection, and guest account reconnection. Party play on two physical PCs remains unverified. Part of the legacy text and voice content remains in the original language.

## v2.6.0-preview.26 — 2026-11-19

- Online edits use native dungeon loading and town-return events to determine when editing is available. Tested gold, Cera, level, skill points, fatigue, class changes, bulk grants, and inventory edits in Seria's room.
- All 31,474 catalogue entries display an icon. The 15 entries whose frames are absent from the installed client use an icon from the same item family or avatar set.
- Localized the PIN and guild menu labels, class advancement and awakening panels, and replay buttons. Added 227 text repairs across the Traditional Chinese, English, Japanese, and Korean packs.
- The editor's character status adjusts to the translated label width. Local accounts use name-only sign-in.

Some original game screens and dialogue still contain source-language text. The launcher shows text coverage for the selected language.

## v2.6.0-preview.25 — 2026-11-19

- Exit snapshots are generated and verified as standalone SQLite databases. Missing saves are reported as errors.
- Disconnects close both relay directions, and a late trainer reply cannot acknowledge the next edit.
- The game uses an offline welcome page in all five display languages. Public chat lines are handled independently, with adjustments to town activity pacing.
- The English character creation screen shows descriptions for all seven classes. Character name confirmation and several tutorial controls use clearer English.
- An isolated playtest covered login, channel switching, starter quest acceptance, trainer actions, scheduled rewards, and save recovery.

Online trainer actions in Seria's room can still be blocked with a request to return to town. The catalogue has 15 sendable entries without a defined icon. Some original bitmap text remains.

## v2.6.0-preview.23 — 2026-10-24

- Public portable build with English-named entries: AradHomeward, AradTrainer, StopAll and CheckStartup.
- Empty initial accounts and characters; no personal saves, logs, backups or credentials.
- Per-installation loopback TLS identity generated on first run; existing identities are verified without silent replacement.
- Name-only account creation and remembered account selection in the original launcher, with a compatibility window option.
- Native trainer with character, item, gameplay, channel and backup management; automatic shutdown after exiting the game.
- Five display languages for the launcher, trainer and covered game resources. Includes the latest character-creation, dungeon tooltip, NPC popup, combat, map/loading/title/tutorial and selection interface corrections.
- Bilingual illustrated guides, bundled runtime, startup diagnostics, relay-port preflight and local component validation.

This remains a translation preview. Some original text, bitmap text and voices remain; automatic translations can be inaccurate. Target-PC gameplay is not established by component validation.
