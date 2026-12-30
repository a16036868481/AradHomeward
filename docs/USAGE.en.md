# Illustrated user guide

[Home](../README.md) · [中文图文说明](USAGE.zh-CN.md)

## 1. Download and extract

Extract the whole `AradHomeward-v2.6.0-preview.58-win-x64.zip` to a new writable local folder, such as `D:\Games\AradHomeward`. Open `AradHomeward.exe` directly in that folder.

Keep the extracted files and folders together. The standard package requires Windows 10 (1607 or later) or Windows 11 x64.

To verify integrity in PowerShell, run `Get-FileHash .\AradHomeward-v2.6.0-preview.58-win-x64.zip -Algorithm SHA256` and compare the result with `SHA256SUMS.txt`.

## 2. Choose a mode and create a local account

Double-click **AradHomeward.exe** and choose **Single-player** or **Multiplayer**.

![Choose single-player or multiplayer](images/launcher-modes-en-US.png)

When you first choose **Single-player**, enter an account name and select **Save account**. The name identifies your local saves.

![New account screen](images/launcher-new-en-US.png)

The local server creates the internal credentials automatically. Keep the extraction folder to preserve your saves.

## 3. Choose a language and start playing

In the game, open **System menu → Settings** from the bottom bar. Choose **Window size** and select **Save**. The 13 presets keep the game at 4:3, from 640 × 480 to 2880 × 2160. Larger sizes include 1344 × 1008, 1440 × 1080, 1600 × 1200, 1760 × 1320, 1920 × 1440, 2048 × 1536, 2560 × 1920 and 2880 × 2160. **Fit to screen** uses the available space automatically. The chat pane scales with the game, and oversized presets shrink to fit both windows on the desktop. Maximized mode uses the available desktop area and full-screen mode uses the whole monitor. Switching back to windowed mode restores the selected preset.

In **Settings**, check **Hide side chat window** and select **Save** to move chat into the game. Press Enter to type. Clear the checkbox and save to restore the previous chat position. When the side pane is visible, use the small arrow in its upper-right corner to change its position. The game remembers both settings on this computer.

For rapid **X** presses, select **Controls**, turn **Hold to repeat** on, set **Repeat rate** to **12 / s**, and choose **Save**. In a dungeon, hold **X** to repeat at the selected rate. Release the key to stop sending presses and let the current action finish. Normal attack speed and skill cooldowns still apply.

Repeat starts off. Choose 4, 8 (default) or 12 presses per second. Select **Repeat key** and press a letter or number to replace **X**. The hint shows your selected key. Switching repeat off keeps your key and rate. Opening settings or switching away from the game pauses repeat. Release and press the key again to resume.

Under **Controls → Gamepad** you can configure Xbox, PlayStation, Switch Pro and common third-party controllers connected through USB, a 2.4 GHz receiver or Bluetooth after Windows recognizes the device. XInput, DirectInput and supported HID controllers are detected automatically. Click a binding and press the keyboard key you want to assign. Press **Delete** to clear a binding. By default the left stick or D-pad moves, **X** attacks, **A** jumps and **Y** uses a skill. Hold **LB/LT**, **RB/RT** or a modifier from each side while pressing a face button for more shortcuts. Select **Save** to apply your changes. Disconnecting, leaving the game window or disabling controller input releases the keys. Return the stick and buttons to neutral after reconnecting. For room play, install the controls update on both PCs.

Choose a saved account and select **Play solo**. The launcher remembers your selection. Use **New account** to create another local account.

![Account selection and language](images/launcher-select-en-US.png)

The language menu offers **简体中文 / 繁體中文 / English / 日本語 / 한국어**. It controls the launcher, supported game resources and trainer. Exit the game before changing language, then start it again. Player names and text that you type are not translated.

This is a translation preview: some original text, bitmap text and voices remain; automatic translations can be inaccurate. The launcher displays coverage and fallback information. It does not claim support for every world language.

## 4. Play on the local network

![Host or join a room in multiplayer mode](images/launcher-multiplayer-en-US.png)

1. On the host PC, choose **Multiplayer**, then **Host a room**. Create or select a local account and choose **Host a room**. Once the room opens, select **Copy invitation**.
2. On the guest PC, choose **Multiplayer**, then **Join a room**. Paste the invitation, choose a local character under **Character save** and select **Connect and play**.
3. Both players choose the same channel to party up. Progress for a local character syncs back to its player's PC.

Both PCs use the same build and share a LAN or a virtual LAN such as Radmin VPN. The room panel shows the guest count. Copy its invitation and send it to your friends. The game chooses the network path automatically. [LAN room guide](LAN.md)

## 5. Play and use the trainer

Create or choose a character in the game. The native trainer opens with the game. You can make supported online edits in town or in Seria's room. Choose your character at the top right of the trainer.

The game service runs in the background. Use the desktop trainer to manage channels, gameplay settings and service status.

Open the safe in Seria's room and choose **Account**. Select **Put In** and click an item in your inventory. On another character from the same account, open the shared safe, select **Take Out**, and click the item you want. Untradable equipment keeps its binding and upgrades. The shared safe uses the highest personal safe tier unlocked on the account, from 8 to 120 slots. Choose **Personal** to return to the current character's own safe.

Under **Overview → Town movement speed**, enter a whole number from 0 to 100 and select **Save** or press **Enter**. Return to the game to use the new speed. At 0%, town movement stops. At 100%, your character moves at the usual speed for their current equipment.

On first use of an output device, the game sets its default mixer volume to one quarter of that device's current Windows volume. For example, 40% in Windows sets the game to 10%. Adjustments in Windows Volume Mixer are used on later starts.

![Items page with example icons](images/trainer-items-en-US.png)

| Page | Use |
| --- | --- |
| Overview | Character status, town movement speed and shortcuts |
| Character | Gold, Cera, level, SP, class and attributes |
| Items | Search, multi-select, quantities, reinforcement, amplification, inventory and avatars |
| Gameplay | Mail, quests, contracts, rewards and events |
| Service settings | Channels, rules and local service status |
| Backups and history | Save snapshots and previous operations |

For items, search by selected-language name, original name or ID. Check the desired items, open **Review list and grant**, set quantities and equipment options, review the target character, then confirm the grant. Reinforcement/amplification levels range from **0–31**; amplification stat values range from **0–65535**. Availability and offline requirements are shown by each operation.

Hover over the icon or name for details. Double-click the item name or press **Alt + Enter** for full details. Items delivered directly to inventory do not leave an empty attachment mail; unclaimed attachments remain in the mailbox.

Character sections save separately. A class change reconfigures skills. Full attribute edits and inventory deletion require the character to be offline. Read the prompt shown for an operation before applying it.

Open **Gameplay → Event management** to choose an event and see its effect. For example, a 2× drop multiplier changes an affected base chance of 10% to 20%. Paid clear cards use a percentage chance to award double items and gold. Select **Save and enable event** to apply your choice.

## 6. Exit and keep saves

Player data is stored in the top-level **saves** folder. `saves/dnf_a12.sqlite` contains accounts, characters, items, quests, mail and the account vault. Automatic backups are in `saves/backups/`. Close the game and wait for its services to stop before copying the entire folder to back up or move your progress.

The new full ZIP excludes `saves` and the legacy active database, so it can be extracted over an existing installation after shutdown. The first launch backs up and migrates the legacy save while retaining its original file. If an earlier update already replaced it with the shipped empty database, the launcher tries verified automatic backups. Overwritten progress cannot be recovered without a surviving backup.

Choose **End Game inside the game**. The session manager closes the related trainer and background services and creates a save backup. Normally there is no need to run `StopAll.exe`; it is a fallback for an interrupted session. Allow shutdown to finish before copying or replacing files.

On the launcher's first screen, open **Manage saves → Export save** and choose where to save the `.sqlite` file. It includes accounts, characters, inventory, account storage, quests, mail, hosted guests' progress and the LAN guest identity established on this PC. Keep the exported file private.

To move or restore your progress, exit the game and local services. In the destination launcher, choose **Manage saves → Import save**. You can also pick `dnf_a12.sqlite` from an older automatic backup. Check the account and character counts before confirming. Import replaces that installation's save and first copies the current save to `saves/backups/accounts/`. Return to **Single-player** to select the imported account. The destination uses its own local login certificate.

To keep the movement speed when upgrading into a new folder, copy `setup/gameplay.ini` to the corresponding location. If you have already saved a speed in the trainer, also copy `setup/town-speed.txt`.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Missing files, no window, or instant exit | Extract the entire ZIP again to a short writable path and check the archive hash. Keep all folders together. |
| The mode selection window does not appear | Run `AradHomeward.exe` from the extraction folder. For troubleshooting use `CheckStartup.exe` and collect `logs/startup-check.json` and `logs/startup-state.json` if present. |
| Game service fails to start | Run **CheckStartup.exe** and inspect its report and `DNF60_ACT12/ACT12_Server/server_log.txt`. The relay preflight can select a free local port when 5555 is unavailable. |
| Login runtime extraction fails (`0x8000809F` or `0x800080A0`) | The launcher uses a per-user cache and can retry in the extracted game directory. If both fail, check disk space and write access. If the backend file fails verification, download the complete package again and extract it to a new folder. |
| A different program uses 8080 or 9999 | The launcher selects a free local management or login port. Check `loginPortOwners` in `logs/startup-check.json` for the programs listening on the defaults and `logs/login-startup.json` for the selected ports or startup error code. |
| Login identity is incomplete or mismatched | Restore the complete installation from its backup. Do not copy certificates from another unrelated installation or disable certificate validation. |
| Some text is still in the original language | Exit, choose the language again and relaunch. Report the language, screen and an image; some original resources remain in this preview. |
| Trainer has no selected character | Enter the character in the game, wait for services to be ready, then use **Switch character**. |

Logs and diagnostics can contain account or character data. Review them before posting a public issue. A clean release contains no existing player's saves, private certificates, historical logs or backups.

On systems without `QueueUserAPC2`, the launcher and startup check use the bundled 64-bit compatibility login service. The `loginRuntime` check reports the selected backend and its bitness. Windows 7 SP1 requires a [separate compatibility build](BUILD.md#windows-desktop-components).

All interface images here are **component renders with demo data**. Local component validation is recorded in [VALIDATION.json](../VALIDATION.json); gameplay on your specific PC must be verified on that machine.
