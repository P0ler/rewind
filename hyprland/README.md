# Rewind on Hyprland (Ryoku and other Arch setups)

Not yet tested on a real Linux machine.

## Install

Some libraries do not support Arch's current Python, so use `uv` to make a
Python 3.12 environment (it downloads Python 3.12 if needed).

    sudo pacman -S --needed git uv grim libnotify chromium
    git clone https://github.com/P0ler/rewind ~/rewind
    cd ~/rewind
    uv venv -p 3.12 .venv
    uv pip install -p .venv -r requirements.txt

## Keys, autostart and window rule

**Ryoku** (Hyprland configured in Lua): add this line to `~/.config/hypr/user.lua`,
which Ryoku loads last and does not overwrite on update. Then log out and in.

    dofile(os.getenv("HOME") .. "/rewind/hyprland/rewind.lua")

| Key | Action |
| --- | --- |
| Super+Shift+` | open the timeline |
| Super+Alt+` | pause or resume |

Plain Super+` is Ryoku's voice key, so Rewind leaves it alone. If you changed
your Ryoku keybinds, check these two are still free.

**Old-style `hyprland.conf`** (Hyprland 0.53 to 0.56 only, since 0.57 reads Lua
configs only): add `source = ~/rewind/hyprland/rewind.conf` instead.
**niri:** add the same commands in its syntax.

## Wallpaper colours

**Ryoku:** the files in `~/.config/matugen/` are Ryoku's own, so leave them. Add
the block below to `~/.config/ryoku/palette-bridge/matugen.toml`:

    [templates.rewind]
    input_path = "~/rewind/hyprland/matugen-theme.css"
    output_path = "~/.rewind/theme.css"

If that file does not exist yet, create its folder and put these two lines
above the block (skip them if the file already has a `[config]` section):

    [config]
    reload_apps = false

Then change wallpaper. App theming must be on in Ryoku's appearance settings.
Ryoku's own palette tools also write this file, so check the block is still there
if the colours stop following.

**Other setups:** add the `[templates.rewind]` block to
`~/.config/matugen/config.toml`, then run matugen on your wallpaper.
