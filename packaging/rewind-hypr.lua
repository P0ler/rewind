-- Rewind for Hyprland's Lua config (Ryoku). Installed by packaging/install.sh.
-- The recorder runs as a systemd user service; this hands it the compositor's
-- environment and adds the keys. Do not also load hyprland/rewind.lua.
local rewind = [==['@BIN@']==]
local session = [==['@OPEN@' --session]==]

hl.on("hyprland.start", function()
    hl.exec_cmd(session)
end)

-- Super+` is Ryoku's voice key, so Rewind uses Super+Shift+` and Super+Alt+`.
hl.bind("SUPER + SHIFT + grave", hl.dsp.exec_cmd(rewind .. " open"))
hl.bind("SUPER + ALT + grave", hl.dsp.exec_cmd(rewind .. " pause"))

-- The `chromium --app` window.
hl.window_rule({
    name    = "rewind",
    match   = { class = "^(chrome|chromium|brave|msedge)-127\\.0\\.0\\.1__.*$" },
    float   = true,
    size    = { "monitor_w * 0.85", "monitor_h * 0.85" },
    center  = true,
    opacity = "1.0 override 1.0 override", -- keep screenshots readable
})
