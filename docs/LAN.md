# 局域网房间

两台电脑使用同一版本。同一地点可以用 Wi-Fi 或网线接入同一局域网。异地时，先用 Radmin VPN 或其他能让两台电脑通过 IPv4 互访的虚拟局域网软件加入同一个网络。

1. 房主进入「多人模式 → 创建房间」，新建或选中本地账号，再点「创建房间」。
2. 房间开放后点「复制邀请」，发给朋友。同一条邀请可以用于普通局域网和虚拟局域网。
3. 朋友进入「多人模式 → 加入房间」，粘贴完整邀请，从「角色存档」选自己的本地角色，再点「连接房间并进入游戏」。双方进入同一个频道，即可组队。

本地角色的等级、金币、装备、背包和角色仓库、宠物、技能及任务会带进房间。进度在游玩期间和退出时同步回本机，回到单人模式可用原角色继续。账号点券、邮件、拍卖和公会关系属于各自的存档。请在离开房间前领取想带走的邮件附件。

要继续以前在房主电脑上创建的来宾角色，选「使用房主保存的来宾角色」，再输入原来的玩家名称。房主可从修改器的「概览」重新打开房间窗口。每次重新开放房间都会生成新邀请。

进房间后，来宾的 GM 工具会打开「房间物品发放」。在城镇或赛丽亚房间选中要发放的道具，在清单里填写数量和强化等级，再发给自己当前的角色。成功领取的物品直接进背包。背包放不下的附件可以在该房间的邮箱领取。带本地角色加入时，发放完成后会尝试立即把进度同步回本机。

掉线后，「重新加入房间」会保留上次选择。尚未同步的进度仍可用同一个角色回到原房主的房间取回。房主重开时，粘贴新邀请即可。

## 升级并保留存档

房主和来宾都把新版完整解压到各自的新文件夹。退出游戏并等待本机服务关闭，在旧目录用 **存档管理 → 导出存档**，再到新目录选择 **存档管理 → 导入存档**。来宾的导出文件包含已同步的本地角色进度和来宾身份。继续房主保存的来宾角色时，用原玩家名和房主的新邀请加入。

旧版没有存档管理时，房主可从 `backups/` 选一份退出备份中的 `dnf_a12.sqlite` 导入。来宾可从自己的旧目录将 `setup/private/lan-player.key` 复制到全新安装的对应位置。

# LAN rooms

Use the same game version on both PCs. On the same site, connect to the same Wi-Fi or wired LAN. To play remotely, first join the same virtual LAN through Radmin VPN or another tool that gives both PCs direct IPv4 connectivity.

1. The host opens **Multiplayer → Host a room**, creates or selects an account, then chooses **Host a room**.
2. When the room opens, choose **Copy invitation** and share it. The same invitation works on a shared local or virtual LAN.
3. Guests open **Multiplayer → Join a room**, paste the full invitation and choose a local role under **Character save**. Select **Connect and play**. Enter the same channel to form a party.

Your level, gold, equipment, inventory, character vault, pets, skills and quests travel with the character. Progress syncs back to your PC during play and when you leave, so you can continue in single-player. Account cash, mail, auctions and guild membership belong to their respective saves. Claim any mail attachments you want to take home before leaving.

To continue a guest character you previously created in that room, choose **Use a guest character saved by the host** and enter your original player name. The host can reopen the room window from the trainer's **Overview** page. Each reopening creates a fresh invitation.

After joining, the guest's trainer opens **Room item grants**. In town or Seria’s room, choose items, review quantities and upgrades, then grant them to your current character. Received items go into your inventory. Attachments that do not fit can be collected from the mailbox in that room. When you bring a local character, the game attempts to sync your progress back home immediately after each delivery.

After a disconnect, **Rejoin room** remembers your choice. Rejoin the same host with the same character to recover progress that was still syncing. Paste the new invitation if the host reopened the room.

## Upgrade and keep saves

Both players extract the new version to a new folder. Exit the game and let its local services close. Use **Manage saves → Export save** in the old installation, then **Manage saves → Import save** in the new one. A guest's export includes their synced local characters and guest identity. To resume a guest character saved by the host, reuse the original player name with the new invitation.

For releases without **Manage saves**, the host can import `dnf_a12.sqlite` from an exit backup under `backups/`. The guest can copy `setup/private/lan-player.key` from their old folder to the corresponding path in a fresh installation.
