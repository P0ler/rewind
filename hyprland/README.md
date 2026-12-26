# Rewind on Hyprland (Ryoku and other Arch setups)

Not yet tested on a real Linux machine.

    sudo pacman -S --needed python grim libnotify
    git clone https://github.com/P0ler/rewind ~/rewind
    cd ~/rewind && python -m venv .venv
    .venv/bin/pip install -r requirements.txt

If a library fails to install on a very new Python, create the venv with
Python 3.12 instead (for example `uv venv -p 3.12 .venv`).

**Keys:** add `source = ~/rewind/hyprland/rewind.conf` to your Hyprland config.
Super+` opens the timeline, Super+Shift+` pauses. If your setup configures
Hyprland in Lua, or you use niri, add the same three commands in its own syntax.

**Wallpaper colours:** add to `~/.config/matugen/config.toml`, then change wallpaper:

    [templates.rewind]
    input_path = "~/rewind/hyprland/matugen-theme.css"
    output_path = "~/.rewind/theme.css"

Your distro may manage that file itself, so check it survives updates.
