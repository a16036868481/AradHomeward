# Arad Homeward

[English](README.md) · [简体中文](README.zh-CN.md)

A portable Windows ACT12 / level-60 local game package with a name-only account launcher, a native desktop trainer, and five display languages. Custom launcher, trainer and localization work by **eirros**.

**[Windows download](https://github.com/a16036868481/AradHomeward/releases/tag/v2.6.0-preview.58)** · **[Illustrated user guide](docs/USAGE.en.md)** · **[中文图文说明](docs/USAGE.zh-CN.md)**

**v2.6.0-preview.58** Repairs 92 equipment-ingredient recipes, including Osiris's Will, with verified input/output quantities. Also includes the party quest, merchant visibility/location and NPC auction-supply fixes. [Validation](VALIDATION.json) · [制作修复 / Recipe fix](docs/CRAFTING-FIX.md)

`AradHomeward-v2.6.0-preview.58-win-x64.zip` is the full Windows 10 and 11 package with the game, local server, native editor and LAN rooms. The same release includes a separate Windows 7 SP1 x64 compatibility test package.

Close the game and its services before extracting the new full ZIP over an existing installation. Active saves are excluded from the ZIP. The first launch backs up and migrates legacy saves into the top-level `saves` folder. Open `AradHomeward.exe` in the top-level folder.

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

**v2.6.0-preview.58** repairs party first-clear access, prophecy-book quest rooms and town stall traffic leaking into dungeons. Adds merchant visibility/location search and deduplicates NPC auction supply before paging. Retains revival-coin, inventory and save-layout fixes. [Validation](VALIDATION.json) · [Changes and test scope](docs/GROUP-FEEDBACK-20261204.md)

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
