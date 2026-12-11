# GM task and item browsing

The desktop GM task page separates regular and repeatable quests. Choose a group,
status, required level range and sort order, then use Query. Pages contain 50, 100
or 200 tasks. **Select this page** checks unfinished quests in list order until
the batch reaches 100. Picks and reward choices carry over when you change
pages. The counter includes selections outside the current page. **Clear
selection** unchecks all pages. To apply changes, choose **Complete selected
quests** and confirm.

The item catalogue and the item picker used by mail both support minimum and
maximum levels, category and equipment slot filters. Choose a sort order or click
the ID, name, type, level or rarity column header to sort the complete matching
catalogue, including later pages. Clicking the same header reverses its order.
Changing a filter or sort order preserves items already selected for the cart.

These changes only affect browsing. Quest eligibility, conditions, material
requirements, reward item IDs and reward-choice indexes remain authoritative on
the native service. Browsing never completes a quest or grants an item.

## 中文说明

- 任务管理：常规任务与重复任务分开查看，可按状态、要求等级、名称或编号筛选和排序。
- 每页可显示 50、100 或 200 个任务。「全选本页」按列表顺序勾选未完成的任务，单批最多 100 项。翻页保留勾选和所选奖励，计数会标出本页之外的已选项。
- 「清空选择」取消所有页的勾选。只有点击「完成所选任务」并确认后才会提交。
- 物品发放和邮件物品选择器：增加最低/最高等级、类别、装备部位筛选，以及编号、名称、类型、等级、稀有度排序。
- 点击相应表头可正序/倒序切换，排序作用于所有符合筛选条件的物品，不只当前页。
- 查询和翻页不改动角色。任务的完成条件、材料、奖励及可选奖励仍按原服务端数据执行。

The manual GM variant retains its `GmTools.exe` entry and does not open the GM
window automatically. Closing its window leaves the game running. Active player
saves are kept in the root `saves` directory and are excluded from update archives.

手动 GM 版本仍从根目录 `GmTools.exe` 打开工具，启动游戏时不自动弹出，关闭 GM 窗口不关闭游戏。
更新前关闭游戏及服务，覆盖文件时保留根目录 `saves`。
