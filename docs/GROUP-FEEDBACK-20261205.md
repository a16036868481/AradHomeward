# Skill styles, account warehouse and feedback review / 技能、账号仓库与反馈复核

## Changes / 本次修复

- **技能类型扩充券（821）/ 技能类型礼包（838）**：在城镇背包中右键使用，立即解锁角色的第二套技能。打开原生“技能栏(K)”可看到“方案一 / 方案二”按钮。原有技能、SP 和快捷栏保留；礼包仍额外发放一枚遗忘河水滴。已解锁、道具锁定/过期、副本内使用或礼包奖励没有空位时，操作失败，不会先扣券或只发一部分奖励。
- **账号仓库**：使用原生“放入 / 取出”操作，第一格已有物品后可以继续存入其他格子。存入时寻找空位或兼容堆叠，不覆盖其他物品；角色归属、数量、绑定/锁定和宠物实例数据继续保留。
- **GM 难度选择**：GM 账号通关后仍显示王者级；普通账号继续按通关记录和评分解锁，没有改成所有账号自动解锁。
- **暗精灵墓地守门人**：补回兼容对象中的两条对话字段，避免把怪物编号当作文本编号。四种目标怪的击杀条件没有跳过。
- **GM 商人显示页**：连续修改分类并保存，不再因控件恢复焦点而反复载入、卡住界面。手动查询和刷新仍可用。

Physical Skill Style Plus vouchers now use the native atomic unlock transaction and refresh both skill-style buttons immediately. Existing SP, learned skills and hotbars are preserved. The package still grants its original reset item. Repeated use, locked/expired items, dungeon use and a full reward inventory fail without partial rewards or voucher loss.

Account-vault deposits find a safe free slot or compatible stack while retaining ownership, quantity and unique-instance rules. Warehouse reorders keep their destination snapshot check. GM accounts retain their King difficulty display after a clear; ordinary progression rules remain unchanged. The cemetery compatibility gatekeeper's dialogue fields and the merchant page's repeated-save focus loop are repaired.

## Review results / 两项容易误解的反馈

**“难找的宝物”（180）**的目标是浅栖之地的随机洞穴房间，不是每次生成的地图都会包含目标房间。实测两次生成另一侧洞穴，第三次找到目标房间；清掉目标房间后，普通任务进度触发、回城交任务及交感之石奖励均成功。保留原有随机探索规则。

**拍卖系统供货只显示同款一件**是合并重复行后的显示方式。库存没有被删除；连续买断三次使用了三张不同挂单，并各收到一件附件。真人挂单、已有竞价和不同价格/强化的拍品仍分别显示。

Quest 180 searches for a room selected by the original random layout. The tested target-room clear, normal town turn-in and reward delivery succeeded. Identical NPC auction stock is shown as one row; three consecutive purchases succeeded against distinct listings and each produced its mail attachment.

## Verification boundaries / 验证范围

- 两套随包 Python 3.14 / 3.8 运行库各 158 项自动回归通过。
- 实际中文游戏：右键扩充券、显示并切换第二套技能；200% 窗口下第一格非空时连续存入第二至第四格，并取出第三格。
- 实际原生 GM 窗口：连续三次分类保存及手动查询商人，132 行可继续交互。
- 已认证原生连接：非 GM 扩充券和礼包、重复请求、锁定/过期、副本内使用、背包满回滚、重新登录保留；GM/非 GM 组队结算；仓库 120 格往返；墓地四种条件怪及 Boss 房间路线。
- 完整包和更新包继续排除活动存档、个人设置、私钥、测试账号和群聊证据。根目录 saves 为玩家数据目录。
- **召唤物偶发过图卡门尚未稳定复现，本次不宣称已经修复。** 反馈时请注明召唤物、地图、是否带假人及操作顺序。
- 测试宿主为 Windows 11；没有在反馈玩家的 Win10 电脑、独立 Win7 电脑或两台实体电脑上完成本轮复测。之前的中文拍卖名称输入问题仍单独待实际界面验证。

Both bundled Python runtimes pass 158 regression checks on the Windows 11 host. Actual Chinese game and Forms UI checks are listed above; protocol fixtures do not replace every real-client path. The intermittent summon-at-door report remains unconfirmed. No affected Windows 10 computer, separate Windows 7 host or physical two-PC LAN test is claimed. Active saves, private identity material and group-chat evidence are excluded from release files.
