# Arad Homeward

[English](README.md) · [简体中文](README.zh-CN.md)

A portable Windows ACT12 / level-60 local game package with a name-only account launcher, a native desktop trainer, and five display languages. Custom launcher, trainer and localization work by **eirros**.

**[Windows download](https://github.com/a16036868481/AradHomeward/releases/tag/v2.6.0-preview.109)** · **[Illustrated user guide](docs/USAGE.en.md)** · **[中文图文说明](docs/USAGE.zh-CN.md)**

**v2.6.0-preview.109** Enable **Hold to repeat** under **Settings → Controls** and save. In a dungeon, hold **X** to repeat and release to stop. Repeats start sooner and stay closer to the selected rate at lower frame rates.

For a new installation, extract the matching [preview.69 base package](https://github.com/a16036868481/AradHomeward/releases/tag/v2.6.0-preview.69) before applying this update.

**v2.6.0-preview.108** Keep the new scene’s drawing settings when display recovery is interrupted, preventing black backgrounds and incorrect colors.

**v2.6.0-preview.107** Preserve geometry and texture layers during display recovery to prevent missing backgrounds and flicker. Reuse scaling buffers.

**v2.6.0-preview.106** Keep the new room visible when display recovery overlaps another frame or closing the chat window.

**v2.6.0-preview.105** Keep the current background and viewport during display recovery and correct pixel alignment at fractional and ultrawide sizes.

**v2.6.0-preview.104** Recover the next frame after an interrupted game or chat draw to reduce stalls, flicker and black backgrounds.

**v2.6.0-preview.103** Protect recent progress during import, avoid overwriting exports with outstanding journals and limit backup lock retries.

**v2.6.0-preview.102** Protect guest progress after a host backup restore and preserve shared pet data on reconnect. Update both the host and guests.

**v2.6.0-preview.101** Recover from display loss during frame cleanup and discard incomplete textures before the next frame.

**v2.6.0-preview.100** Guard against crashes on room changes and recover each display device separately to reduce flicker and black backgrounds after failed resets.

**v2.6.0-preview.99** Retry busy account warehouse reads and allow another tab selection after 1.5 seconds if the response is missing.

**v2.6.0-preview.98** Restore game and chat rendering after repeated driver rejections that could leave the background black or flickering.

**v2.6.0-preview.97** Protect gear, materials, pets and shared storage when an incomplete LAN save arrives. Update both the host and guest.

**v2.6.0-preview.96** Restore the correct game and chat surfaces after a device interruption mid-frame to prevent black or missing frames.

**v2.6.0-preview.95** Pause both panes when the display device is lost and restore scaling when it recovers, reducing the risk of flicker, black backgrounds and crashes.

**v2.6.0-preview.94** Improve game and chat rendering recovery, fix edge colors, and preserve the final guest save transfer during room shutdown.

**v2.6.0-preview.93** Pause game and chat rendering after a failed display reset to reduce the risk of crashes, flicker and black backgrounds during recovery.

**v2.6.0-preview.92** Reduce account warehouse stalls, merge compatible older stacks and protect inventory refreshes from malformed item data.

**v2.6.0-preview.91** Release inactive chat buffers, isolate presentation failures during resizes and reserve address space for room changes.

**v2.6.0-preview.90** Fixed LAN heartbeat stalls, late rewards during room closure and stale writes after reconnecting. Added checks for inventory, pet and shared storage transfers. Update both host and guest.

**v2.6.0-preview.89** Fixed stale room and tower commands, manual mail collection after a timeout and incorrect inventory rollbacks. Character changes invalidate pending edits. Includes earlier rendering and encounter fixes.

**v2.6.0-preview.88** Fixed blocked doors after a retry, stale inventory waits and disconnects during busy save reads. Updated 51 monster behavior scripts and the ordinary Nugol emergence action. Includes the preview.87 rendering changes.

**v2.6.0-preview.87** Updated Windows 10 scaling and fixed overlapping graphics resets and invalid scene reads to reduce crashes, flicker and black backgrounds. Offscreen tests passed on Windows 11. Long gameplay sessions on Windows 10 remain unverified.

**v2.6.0-preview.86** Fixed missing images, empty clips and out-of-range frames in skill, monster and map assets. Added 283 missing sheets and extended 1,488 equipment and effect layers. Some replacement art looks different. Resource checks passed. Live combat remains unverified.

**v2.6.0-preview.85** The Simplified Chinese shop now explains where to find the nine outfits and why the bundled title needs an equipment slot. Adjusted how ranged thieves find and approach targets in five rooms, including Hameln. Combat behavior still needs a live retest.

**v2.6.0-preview.84** Fixed a crash during the Drake fight in Dark Elf Cemetery. Restored missing motion slots and parameters for related monsters and summons. In Windows 11 testing a Soul Bender fought for over five minutes in the same room where the previous client crashed. In a separate party test with three AI teammates, Drake spawned two waves of ten skulls and the party cleared the room and returned to town.

**v2.6.0-preview.83** Southern Dale combat fixes for extended knockdown poses and attacks restarting on hit. Tested second-room layouts 12001, 12011 and 12010 with one player and three AI teammates on King difficulty. Each room cleared and the party advanced. The third run reached the reward screen and returned to town.

**v2.6.0-preview.82** Repairs 330 stale client script checksums. A crash reproduced in the Lord’s Palace on preview.81 no longer occurred in the same room. Tested both entrances, four rooms in Odesa and two in Green City Grozny on Windows 11. Also fixes a startup race in the session monitor.

**v2.6.0-preview.81** Addresses crash risks in Odesa room 3 and three rooms in the Lord’s Palace. Corrects enemy placement, flight and jump actions, and damaged effect and background frames. Some visuals use alternate layers. Gameplay confirmation is still needed.

**v2.6.0-preview.80** Fixes startup failures with `LOGIN-DATABASE` and `readonly database` after interrupted saves or when Windows marks save files read-only. Recovery preserves the files and checks a copy first.

For a one-time repair on preview.68–79, download the [standalone tool](https://github.com/a16036868481/AradHomeward/releases/download/v2.6.0-preview.109/AradHomeward-v2.6.0-preview.109-save-repair.zip). Close the game, trainer and services. Extract `RepairSave.cmd` and the `trainer` folder together beside `AradHomeward.exe` in the existing installation. Run `RepairSave.cmd`. After `Save check passed`, start the game. Keep `saves` and all its database logs together.

**v2.6.0-preview.79** Fixes invalid enemy actions, landing and knockdown frames, and summon cleanup. Adds recovery paths for airborne loops. Includes earlier fixes for Odesa, Grozny and Southern Dale. Both update variants passed automated checks. Live play remains unverified.

**v2.6.0-preview.78** Corrects enemy attack selection, spawn clearance and dash recovery after reports of closed gates in Odesa and crashes in Grozny. Keeps saves, drops and gate rules intact. Automated checks passed. Live play still needs confirmation.

**v2.6.0-preview.77** Southern Dale bosses now descend sooner after leaping or dashing. Evasion destinations avoid fixed obstacles. Drops and clear conditions are unchanged.

**v2.6.0-preview.76** Odesa turrets now fire a single straight shot to reduce the risk of a crash after entering a room. Hit area and damage may change. Spawn counts and door conditions stay the same.

**v2.6.0-preview.75** Fixes invalid monster actions and timers, including Skasa's phase transition. If a Tower of the Dead menu stops responding, click again after 15 seconds. Existing saves carry over.

**v2.6.0-preview.74** Odesa turrets and bunkers keep their normal appearance at low HP to avoid invalid actions when hit. Spawn counts and door conditions are unchanged. This is a data update. The launcher and trainer file versions remain 2.6.0.73.

**v2.6.0-preview.73** When you play with AI teammates only, your client keeps ordinary enemies active across rooms. This release guards two invalid object reads during room changes and retries one missing clear check after the server confirms the First Spine boss has died.

**v2.6.0-preview.72** Return to character selection before using the trainer to abandon active quests or delete whole stacks of unlocked backpack items. Review the list before confirming. The trainer automatically backs up your save. [Batch cleanup guide](docs/GM-BROWSING.md#batch-cleanup)

**v2.6.0-preview.71** In **Gameplay → Quest management**, select all unfinished quests on the current page or clear selections across pages. Your chosen rewards carry over when you turn the page. Review and confirm up to 100 quests per batch. [Quest guide](docs/GM-BROWSING.md)

**v2.6.0-preview.70** Reduces stalls during loot collection, quest updates and town changes. Use **Take+Del** in the inbox to collect attachments across pages and remove the successfully claimed letters. Kagon now offers class-specific growth boxes from level 5. [Validation](VALIDATION.json)

**Cumulative update** · Standard Windows x64 supports preview.68–108. The Windows 7 SP1 x64 test update supports preview.69–108. Use the ZIP matching your installed edition.

Close the game and its services. Extract the matching update ZIP over your installation and start `AradHomeward.exe`. Your existing `saves` folder contains your progress.

![Single-player and multiplayer mode selection](docs/images/launcher-modes-en-US.png)

## Start playing

1. Fully extract the release ZIP to a writable folder, for example `D:\Games\AradHomeward`. Do not run it inside the archive.
2. Run **AradHomeward.exe**, choose your language and select **Single-player**.
3. On first use, enter an account **name** and click **Save account**.
4. Select the saved account, click **Play solo**, then create or choose a character.
5. The game and **Arad Trainer** open together. Background services remain hidden. Choose **End Game** inside the game to close the related tools and services and save a backup.

The standard package requires **Windows 10 (1607 or later) or Windows 11, 64-bit**. Python and the trainer's dependencies are included. No cloud account, database installation or separate Python installation is needed.

## Included features

- Saved local accounts selected by name; a fresh download starts with no personal accounts or characters.
- **Multiplayer** has **Host a room** and **Join a room**. Guests can bring a local character into a room and continue with synced progress in single-player. [LAN room guide](docs/LAN.md)
- Native Windows trainer: gold, Cera, level, SP, class, inventory, quests, mail, gameplay and channels.
- Item icons, name/ID search, multiple selection, quantities, reinforcement, amplification and hover details.
- Launcher, supported game text/interface resources and trainer language selection: Simplified Chinese, Traditional Chinese, English, Japanese and Korean.
- Save import and export in the launcher, startup diagnostics, relay-port checks and automatic backups after game exit.
- A unique loopback login certificate generated locally on first run. No user's login secret or private certificate is distributed.

![Native item manager example](docs/images/trainer-items-en-US.png)

## Current release status

**v2.6.0-preview.62** AI dungeon companions keep more space near narrow doors and resume following when the leader has only a short trail. Companions across all seven base classes prioritize supported skills for their advancement. [Validation / 验证记录](VALIDATION.json)

**v2.6.0-preview.53** centers the five bottom toolbar icons and keeps their positions fixed on hover and press. Characters on the same account can share a vault, including bound equipment. Guests can use the desktop trainer to grant items to their own character in a room. [Validation](VALIDATION.json)

The desktop trainer includes effect descriptions and presets for 11 activities. Choose drop and clear XP multipliers, party XP bonuses or the chance of double rewards from a paid clear card. Events with a fixed effect use enable and disable controls.

Level edits recalculate character progression, including maximum HP and MP. The build also improves GM workbench stability, town access after disabling GM commands and image clarity at scaled window sizes.

The launcher selects a writable cache for the 64-bit login service to handle extraction failures (`0x8000809F` and `0x800080A0`) and retries in the game folder if needed.

Open **Manage saves** on the first launcher screen to export or import accounts, characters, inventory, quests, mail and LAN guest progress. Import backs up the current save before replacing it. Large GM grants are split at the mail attachment limit, so a single grant can deliver 10,000 Clear Cube Fragments.

The launcher uses a bundled x64 compatibility login service if Windows lacks `QueueUserAPC2`. The Windows 7 SP1 x64 test package uses the x64 .NET 6 login service. Both paths passed a Windows 11 test with the API reported unavailable. Testing on Windows 7 and the affected Windows 10 build is pending. [Validation](VALIDATION.json)

To adjust town movement speed, enter a whole number from 0 to 100 under **Trainer → Overview → Town movement speed**, then select **Save**. At 0%, town movement stops. At 100%, it returns to normal.

Open **System menu → Settings** from the game's bottom bar. The original panel includes **Window size** up to 2880 × 2160. Under **Controls**, switch hold-to-repeat on or off, or open **Gamepad** to set controller bindings. Select **Save** to apply your changes.

The first-use game mixer remains one quarter of the current Windows output volume. After a LAN disconnect, **Rejoin room** opens with the previous invitation and player name.

Language changes apply to the **next game launch**. Some original game text and voices remain. [Release changes](CHANGELOG.md) · [Troubleshooting](docs/USAGE.en.md#troubleshooting)

The pictures are native interface renders with **Explorer / Adventurer demo data**, not a bundled playable save.

## Files and source

| File or folder | Purpose |
| --- | --- |
| `AradHomeward.exe` | Choose a game mode and start the game |
| `AradTrainer.exe` | Open the trainer separately |
| `StopAll.exe` | Emergency/manual shutdown when needed |
| `CheckStartup.exe` | Collect local startup diagnostics |
| `DNF60_ACT12/` | Game, resources, local server and saves |
| `docs/` | Offline English and Chinese illustrated guides |

This repository contains the custom C#, Python and C++ source. Download the release for the complete playable data. See [build notes](docs/BUILD.md) and [release changes](CHANGELOG.md).

## Rights and notices

Custom contributions: Copyright © 2026 **eirros**. All rights reserved, with personal local use of the official release permitted as described in [LICENSE.txt](LICENSE.txt). This public repository is **not an MIT-licensed project**. Original game assets and third-party components retain their respective ownership and licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
