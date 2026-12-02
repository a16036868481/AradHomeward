# Legacy revival coins and inventory cleanup

The internal currency entry **1** is different from the usable revival-coin
consumable **42**. A physical item 1 in a backpack has no normal use action and
can be rejected when moved. The trainer now offers the usable item and converts
explicit legacy item-1 grants to item 42. Virtual PvP currency item 2 is excluded
from item grants; victory points remain editable as character attributes.

Before an offline installation starts its native services, a backed-up SQLite
transaction replaces physical item 1 with item 42 in bags, personal warehouses,
unclaimed normal-item mail and the account warehouse. Quantities are preserved.
Character currency balances, other items, locks, mail gold and claimed/deleted
letters are preserved. A legacy equipment-quality seed is cleared so the new
stack uses its actual quantity. Running clients/services defer this repair.
Invalid quantities abort the transaction and retain the original records.

GM inventory cleanup now lists only the native service's supported regions:
items, avatars, personal warehouse, equipped items and pets. Invalid region
selectors 4/5/6 have been removed. This does not change the in-game account
warehouse. Deleting inventory items still requires leaving the character, so
the native server cannot overwrite an offline edit with its live inventory.
Management failures now display the backend's `message` rather than discarding
it and showing only HTTP 400.

中文：旧版遗留在背包等容器里的异常复活币，会先备份，再替换成可正常使用的
复活币道具，数量保留。不会清空存档，也不会修改已有的复活币和胜点余额。
游戏或后台服务运行期间不直接改写这些记录。GM 清理页去掉无效区域，并显示
“请先退出角色”等实际原因；游戏内的账号仓库保持原功能。
