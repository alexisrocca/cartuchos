# Cartuchos

Cartridges 2.13.1 with the look of Cartuchos Home Lab and no game server:
games run on this computer, exactly as in Cartridges. Install the bundle from
GitHub Releases with `flatpak install --user Cartuchos-x86_64.flatpak`
(install the GNOME 49 runtime from Flathub if prompted). On Windows, run the
`Cartuchos Windows.exe` installer; that build is in English only, like
Cartridges for Windows, and shares its library folder.

The library is a carousel of 3D cartridges over the blurred cover of the
selected game, with a shelf to jump between games and an **All** tab with
every cartridge in a grid. Everything Cartridges does is still there:

- **+** adds a game by hand or imports from Steam, Lutris, Heroic, Bottles,
  itch, Legendary, RetroArch, Flatpak and desktop entries.
- The source picker next to the name filters by where games came from.
- The search button (or just typing, or Ctrl+F) searches by name and
  developer.
- The main menu sorts the library and shows hidden games (Ctrl+H).
- **Details** shows the selected game's source and dates, and edits, hides,
  removes or looks it up on IGDB, SteamGridDB, ProtonDB, Lutris or
  HowLongToBeat. Editing offers a cover search on SteamGridDB.
- Left and right move through the carousel, Enter plays, Escape goes back.
  F11 toggles fullscreen; **Preferences** can open the app in fullscreen.

## GeForce NOW

On Linux, **Import** also brings in the GeForce NOW library: every game of
your account, in the store version you own, with its cover (Steam's for games
on Steam, NVIDIA's banner for the rest). **Play** opens that game directly in
the cloud, without going through the GeForce NOW menus.

- Install NVIDIA's GeForce NOW app (`com.nvidia.geforcenow`), sign in and open
  your library in it once: Cartuchos reads the list that app keeps on disk.
  Import again after adding games there.
- GeForce NOW ignores a game request while it is open, so Cartuchos offers to
  restart it first. That closes a game you are playing in the cloud.
- The source can be turned off in **Preferences → Import**.

On first launch Cartuchos copies the library of the original Cartridges
(Flatpak or native) if it finds one, and leaves the original untouched.

To build locally, use the GNOME 49 SDK and
`flatpak-builder --user --repo=repo build-cartuchos build-aux/flatpak/io.github.alexisrocca.Cartuchos.json`.
Create the downloadable bundle with
`flatpak build-bundle repo Cartuchos-x86_64.flatpak io.github.alexisrocca.Cartuchos master`.

The Home Lab edition, which streams games from a Wolf server through Hestia,
lives in the `home-lab` branch.
