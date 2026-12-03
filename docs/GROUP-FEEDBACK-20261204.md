# Town, party and merchant fixes / 城镇、组队与商人修复

## Player-visible changes / 玩家可见改动

- A genuine first dungeon clear records at least Normal access for each party member. Joining an experienced leader's King run no longer leaves a new guest's town gate locked. Existing higher unlocks and B/S requirements remain in place.
- Prophecy-book quest rooms are built for human and AI parties as well as solo play. The existing difficulty and quest conditions still apply.
- GM → Service settings → Companions and gameplay → Merchant locations provides six visibility categories and searches by goods, item ID, merchant or map. Double-click a row for stock and prices. Visibility changes apply to this PC and persist in `saves/merchant-view.json`.
- Showing a hidden merchant replays the native identity, cached state, individual-area and store notifications. It does not send a replacement area roster; fresh real-player definitions clear old merchant classifications when actor IDs are reused.
- Rebuilding merchant stock refreshes existing actor categories and invalidates old observed titles when the goods page changes.
- Stall page titles are matched to verified native stock groups; a title is not guessed from a generated NPC name. Unknown stock remains searchable by its actual goods and location.
- Public auction browsing collapses repeated, unbid system-supplier stock before counting and paging. Human listings, active bids, differing prices and enhancements remain individual. Native purchase/settlement handlers are unchanged.
- Town merchant definitions, movement/state updates, removals and store notices are isolated from active dungeons. Merchant restore caches reset on dungeon entry, preventing an old actor ID from being restored after stalls rebuild.
- Save migration and full/update packages now include the three auxiliary mentor rule files beside the saved PVF. Public packages continue to exclude active saves, personal preferences and private keys.

中文：组队首次通关会为每名队员记录基础通行权限，修复新角色跟随老角色打王者级后仍无法进入下一城镇的问题。预言书任务怪房间不再因多人或假人队伍被跳过。

GM 的“服务设置 → 假人与玩法 → 商人位置查询”可以按分类显示/隐藏常驻商人，并按商品、编号、商人或地图查找位置，双击查看库存和价格。显示偏好保存在本机 `saves/merchant-view.json`。每张地图仍按填写的确切人数生成摊位，遵循此前“不要按比例”的设置要求。

商人隐藏后可原位恢复，不会用单个商人的信息覆盖整个区域列表；摊位重建后会刷新分类并清除失效的旧标题，角色编号复用时不会把真人继续当作商人隐藏。

拍卖行同种同价同强化的未出价系统供货合并显示，先去重再分页；真人挂单及已有出价拍品逐条保留。没有删除库存、邮件或玩家拍品。进入副本时隔离城镇摊主的离场、移动及摊位通知，避免它们误作用于副本内编号相同的实体。

## Verification / 验证范围

Both bundled Python 3.14 and 3.8 runtimes run the release regression suite. Native protocol tests use authenticated disposable local profiles and the packaged native service through the real bridge.

- Two human players: King clear preserves the leader's difficulty 3 and grants a fresh guest difficulty 1; both receive the quest ring.
- 33 quest spawn/item-delivery cases cover four prophecy-book quests, difficulties 1–3, solo, human party and AI party combinations. The three remaining White Night + AI route cases are not claimed as passed: the minimal wire fixture cannot complete an unrelated APC combat state transition.
- All four prophecy-book quests are also returned to town, completed through normal native quest commands, and checked for consumed books, completion records, item rewards and calculated gold.
- Traverse 33 town maps at 0, 4 and 20 stalls per map. Native connections stay open; exact counts are read back. This does not establish that every player's loading freeze has been reproduced.
- Live visibility changes show 4 → 0 → 1 → 4 merchants while preserving all 15 ordinary actors in the test area.
- Close and reopen native town stalls while a real native dungeon session remains active; no managed merchant removal/store notification reaches that session, and returning to town succeeds.
- The native Windows Forms merchant tab is exercised against the real local API and its rendered controls reviewed: four tabs remain, six category controls load, and 132 active stalls load on first entry.

The affected Windows 10 computer and a separate Windows 7 computer were unavailable. The Windows 7 archive remains a compatibility test package. Town stall closure coincided with the supplied client's exit, but that correlation does not prove that every foreground exit has the same cause.

The supplied Chinese auction-name screenshot is not yet reproduced end to end. Native item-key search is verified and duplicate supplier rows are fixed; these checks do not prove that every localized text-input path has been repaired.

中文：已检查原生组队结算、33 个任务怪出现及书本道具到账场景、四条任务正常交付及奖励、33 张地图三档摊位人数、实时商人显示切换，以及副本中重建城镇摊位后的通知隔离与回城。UI 使用原生控件测试连接真实本机接口，并检查渲染结果。

未在反馈玩家的 Win10 电脑或独立 Win7 电脑复测，不将本次改动表述为“所有闪退已解决”。中文拍卖名称输入的截图问题仍需实际界面复现；已通过的编号搜索和分页去重测试不替代这项核验。
