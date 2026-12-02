# Skill list mouse wheel

The fix applies to the scrollable **Learn skills / Skill tree** window. Closing a
skill confirmation dialog used to clear the native window manager's wheel focus.
The next wheel event over the open skill list now restores that focus using the
native focus method. The original wheel event, scroll range and skill-learning
callbacks are preserved.

The handler only considers the actual open skill window when neither another
window nor a confirmation dialog owns input. Closed windows, the separate chat
pane and other applications do not receive this recovery. Screen coordinates are
converted to the existing game canvas at the selected window scale.

## 中文说明

修复对象是带上下滚动条的「学习技能／技能树」列表。取消或完成技能学习提示后，
鼠标在列表上直接滚动即可，不再需要先点击滚动条。

技能学习、等级限制、SP 消耗、确认和取消仍按游戏原有逻辑处理。
关闭窗口后不会再恢复这个隐藏列表的滚轮焦点；确认框打开时也不会误滚动后台列表。

This is a local manual-GM update. It does not change the `GmTools.exe` entry,
automatic GM startup policy, or the root `saves` storage.
