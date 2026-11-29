# 局域网房间

两台电脑使用同一版本。同一地点可以用 Wi-Fi 或网线接入同一局域网。异地时，先用 Radmin VPN 或其他能让两台电脑通过 IPv4 互访的虚拟局域网软件加入同一个网络。

1. 房主进入「多人模式 → 创建房间」，新建或选中本地账号，再点「创建房间」。
2. 房间开放后点「复制邀请」，发给朋友。同一条邀请可以用于普通局域网和虚拟局域网。
3. 朋友进入「多人模式 → 加入房间」，粘贴完整邀请、填写玩家名称，再点「连接房间并进入游戏」。游戏会自动选择可用连接。进入频道列表后，双方选择同一个频道。

房主可从修改器的「概览」重新打开房间窗口。房主电脑保存来宾角色和进度。每次重新开放房间会生成新邀请。关闭房间或退出房主游戏会断开来宾。

掉线后，「重新加入房间」会保留上次的邀请和玩家名。房主已重新开房时，粘贴新邀请，再用原玩家名继续。

## 升级并保留存档

房主和来宾都把新版完整解压到各自的新文件夹。退出游戏并等待本机服务关闭，在旧目录用 **存档管理 → 导出存档**，再到新目录选择 **存档管理 → 导入存档**。房主的存档包含来宾角色和进度。来宾自己的导出文件包含用于找回进度的玩家身份。导入后，用原玩家名和房主的新邀请加入。

旧版没有存档管理时，房主可从 `backups/` 选一份退出备份中的 `dnf_a12.sqlite` 导入。来宾可从自己的旧目录将 `setup/private/lan-player.key` 复制到全新安装的对应位置。

# LAN rooms

Use the same game version on both PCs. On the same site, connect to the same Wi-Fi or wired LAN. To play remotely, first join the same virtual LAN through Radmin VPN or another tool that gives both PCs direct IPv4 connectivity.

1. The host opens **Multiplayer → Host a room**, creates or selects an account, then chooses **Host a room**.
2. When the room opens, choose **Copy invitation** and share it. The same invitation works on a shared local or virtual LAN.
3. Guests open **Multiplayer → Join a room**, paste the full invitation, enter a player name and choose **Connect and play**. The game selects an available connection automatically. Choose the same channel in the game.

The host can reopen the room window from the trainer's **Overview** page. The host PC saves guest progress. Reopening the room creates a fresh invitation. Closing the room or exiting the host game disconnects guests.

After a disconnect, **Rejoin room** remembers the last invitation and player name. If the host reopened the room, paste the new invitation and keep the same player name.

## Upgrade and keep saves

Both players extract the new version to a new folder. Exit the game and let its local services close. Use **Manage saves → Export save** in the old installation, then **Manage saves → Import save** in the new one. The host's save carries guest characters and progress. A guest's own export carries the player identity used to load that progress. After importing, reuse the same player name with the host's new invitation.

For releases without **Manage saves**, the host can import `dnf_a12.sqlite` from an exit backup under `backups/`. The guest can copy `setup/private/lan-player.key` from their old folder to the corresponding path in a fresh installation.
