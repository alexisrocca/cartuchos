<div align="center">
  <img src="data/icons/hicolor/scalable/apps/io.github.alexisrocca.Cartuchos.svg" width="128" height="128">

  # Cartuchos

  **Your games, local or in the cloud.**

  A fork of [Cartridges](https://codeberg.org/kramo/cartridges) by kramo, with its code fixed and
  reorganized, a console-style interface, and games from your own server and GeForce NOW in the same
  library.

  [Download](https://github.com/alexisrocca/cartuchos/releases/latest) ·
  [What's new](#whats-new-compared-to-cartridges) ·
  [Building](#building)

  <img src="data/screenshots/1.png" alt="The Cartuchos carousel">
</div>

## Features

- **One library, three providers.** Every game shows where it plays:
  - **This PC**: everything Cartridges imports — Steam, Lutris, Heroic, Bottles, itch, Legendary,
    RetroArch, Flatpak and desktop entries — with no login, plus games you add by hand.
  - **Local Cloud**: games streamed from your own server through
    [Wolf](https://github.com/games-on-whales/wolf) and Hestia, a Moonlight client.
  - **GeForce NOW** (NVIDIA's cloud): your cloud library, and **Play** opens the game directly.
- **A console look.** A carousel of 3D cartridges over the blurred art of the selected game, a
  shelf to jump between games and a grid with every cartridge. Dark throughout.
- **Find games fast.** One library button filters by provider and by source, with how many
  games each has. Search by name or developer (or just start typing), sort, and hide games.
- **Keyboard and gamepad.** Arrows or the stick move through the carousel, Enter or A plays,
  Escape or B goes back, and F11 toggles fullscreen.
- **Cover art** from SteamGridDB, game lookups on IGDB, ProtonDB, PCGamingWiki, Lutris and
  HowLongToBeat, and a GNOME search provider.

| | |
|:---:|:---:|
| <img src="data/screenshots/2.png" alt="Filtering by provider"> | <img src="data/screenshots/3.png" alt="Game details and stream settings"> |
| Filter by provider and source | Details and per-game stream settings |
| <img src="data/screenshots/4.png" alt="Grid of cartridges"> | <img src="data/screenshots/5.png" alt="Opening a Local Cloud game"> |
| Every cartridge in a grid | Opening a Local Cloud game |

## What's new compared to Cartridges

**Fixed and reorganized code**
- The single window class that did everything is now split up. A data-only game model and a
  store that reports changes feed separate services for covers, launching, importing and the
  library queries. The interface lives in its own `ui` package and receives those services
  from the application instead of reaching for globals.
- Covers are written atomically and old WebP covers are migrated. An import never removes games
  when a source can't be read. Relative dates follow calendar days, and many smaller bugs are
  fixed.
- Linting (ruff) and a test suite (pytest) run in CI on every push.

**Interface and experience**
- The console-style home described above, with a provider badge on every cartridge, and a
  header that groups everything into a few controls.
- Games are edited in place: the side panel holds the cover, name, developer, command, Local Cloud
  and streaming settings, applied as you go, with no dialogs.
- Launch screens that say what is happening, consistent dark styling, and full keyboard and
  gamepad navigation.

**Local Cloud and GeForce NOW**
- **Local Cloud.** *+ → Import from Local Cloud* reads your server's catalog over SSH (games, art and
  launch settings) and keeps it in sync. Each game can have its own resolution, codec, FPS (or
  "match the display"), bitrate, V-Sync, frame pacing, window mode and audio.
- **The Local Cloud add-on is optional.** Turning the server on and off is not the launcher's job:
  an optional session service (`io.github.alexisrocca.HomeLab` on D-Bus, part of the
  [local-cloud](https://github.com/alexisrocca/local-cloud) setup) knows whether the server is up,
  wakes it and says where Wolf is. When it's installed, the header shows the server's state,
  and launching a game turns the server on first (or, if you prefer, Cartuchos turns it on as
  it opens). Without it, Cartuchos streams to the server you set in **Preferences → Providers**.
- **GeForce NOW.** On Linux, importing reads the library that NVIDIA's app keeps on disk: every
  game in the store version you own, with its cover. Install `com.nvidia.geforcenow`, sign in and
  open your library there once. GeForce NOW ignores requests while it is open, so Cartuchos asks
  before restarting it, because that ends a game you're playing in the cloud.

## Installation

**Linux:** download `Cartuchos-x86_64.flatpak` from the
[latest release](https://github.com/alexisrocca/cartuchos/releases/latest) and run

```sh
flatpak install --user Cartuchos-x86_64.flatpak
```

Install the GNOME 51 runtime from Flathub if prompted. On first launch, Cartuchos copies your
Cartridges library, and also the library of the old *Cartuchos Home Lab* app if it finds one. It
leaves both untouched.

**Windows:** run `Cartuchos Windows.exe` from the same release. That build is in English only,
like Cartridges for Windows, and shares its library folder.

## Building

```sh
flatpak run org.flatpak.Builder --user --install --force-clean build \
  build-aux/flatpak/io.github.alexisrocca.Cartuchos.json
```

For development, `meson setup build -Dprofile=development && meson install -C build` builds a
copy with its own app ID. Run the checks with `ruff check .` and `python3 -m pytest`.

## Credits

Cartuchos is built on [Cartridges](https://codeberg.org/kramo/cartridges) by
[kramo](https://kramo.page) and its contributors — please support the original project. Like
Cartridges, it is licensed under the [GPL-3.0-or-later](LICENSE) and follows the
[GNOME Code of Conduct](https://conduct.gnome.org/). The screenshots use cover art from Steam
for illustration.
