-- Rewind for Hyprland's Lua config (Ryoku, Hyprland 0.55+).
-- Load it from ~/.config/hypr/user.lua (Ryoku never overwrites that file):
--     dofile(os.getenv("HOME") .. "/rewind/hyprland/rewind.lua")
-- Assumes the project is in ~/rewind with its .venv.
local home = os.getenv("HOME")
local rewind = "env PYTHONPATH='" .. home .. "/rewind' '" .. home .. "/rewind/.venv/bin/python' -m rewind"

hl.on("hyprland.start", function()
    hl.exec_cmd(rewind .. " start --no-browser")
end)

-- Super+` is Ryoku's voice key, so Rewind uses Super+Shift+` and Super+Alt+`.
hl.bind("SUPER + SHIFT + grave", hl.dsp.exec_cmd(rewind .. " open"))
hl.bind("SUPER + ALT + grave", hl.dsp.exec_cmd(rewind .. " pause"))

-- The `chromium --app` window. Its class comes from the address (127.0.0.1),
-- which is more reliable at open time than the page title. Check yours with
-- `hyprctl clients`. A default-browser tab is not matched.
hl.window_rule({
    name    = "rewind",
    match   = { class = "^(chrome|chromium|brave|msedge)-127\\.0\\.0\\.1__.*$" },
    float   = true,
    size    = { "monitor_w * 0.85", "monitor_h * 0.85" },
    center  = true,
    opacity = "1.0 override 1.0 override", -- keep screenshots readable
})
