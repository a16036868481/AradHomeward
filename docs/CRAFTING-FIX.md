# 设计图制作修复 / Recipe crafting repair

“奥西里斯神的意志 设计图”（607）需要斗志、信念、守护碎片各一个，产出奥西里斯神的意志（26162）。三块碎片实际属于称号装备，旧制作校验只接受可堆叠材料，所以材料齐全仍会返回失败。

制作现在允许配方指定的装备材料，仍由原生制作事务统一扣除设计图/材料并生成成品。已锁定、已过期以及仓库中的物品不会作为背包制作材料消耗。申请解锁仍按已有设置立即生效。

已检查 2,675 张普通设计图的数据，其中 92 张使用装备材料的图纸逐一通过原生制作。共 103 个原生场景检查成品、材料与金币数量，涵盖一次/批量制作、重复请求、缺材料、锁定、过期、仓库材料及普通图纸背包满时回滚。实际中文游戏中打开设计图、点击“制作”、看到合成成功弹窗，并核对背包中生成的称号。

两套随包 Python 运行库各 138 项自动测试通过。测试宿主为 Windows 11，不代表已在玩家的 Windows 10 或独立 Windows 7 电脑上完成实测。完整包及更新包不包含活动存档、个人设置或私有登录证书。

The previous native recipe validation rejected every non-stackable ingredient, including the three equipment titles required by Osiris's Will. Equipment ingredients specified by the PVF recipe are now accepted while retaining the native atomic inventory/gold transaction. Active locks, expiry and inventory location remain enforced.

All 92 equipment-ingredient recipes in the 2,675 ordinary recipe definitions pass native crafting. Another set of cases verifies quantities, retries, missing/locked/expired ingredients and full-bag rollback, for 103 native cases in total. The actual Chinese game Make button, result dialog and resulting saved item were also checked. Both bundled Python runtimes pass 138 regression checks on the Windows 11 test host.

The earlier Chinese auction text-input report remains separately unverified; this crafting release does not claim to repair it. See [the previous feedback scope](GROUP-FEEDBACK-20261204.md).
