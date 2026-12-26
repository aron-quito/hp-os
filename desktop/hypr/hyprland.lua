-- hpOS v1.2 — Native Hyprland 0.57+ Lua Configuration for HP Laptop 15-dw1xxx
-- Intel Core i3-10110U + Intel UHD (8086:9B41) + 1366x768 @ 60 Hz + ELAN0709 I2C

------------------
---- MONITORS ----
------------------
local ok_mon = pcall(hl.monitor, {
    output   = "",
    mode     = "1366x768@60",
    position = "0x0",
    scale    = 1,
})
if not ok_mon then
    hl.monitor({
        output   = "",
        mode     = "preferred",
        position = "auto",
        scale    = 1,
    })
end

-------------------------------
---- ENVIRONMENT VARIABLES ----
-------------------------------
hl.env("PATH", "/usr/local/bin:/usr/bin:/bin")
hl.env("LIBVA_DRIVER_NAME", "iHD")
hl.env("VDPAU_DRIVER", "va_gl")
hl.env("MOZ_ENABLE_WAYLAND", "1")
hl.env("MOZ_USE_XINPUT2", "1")
hl.env("ELECTRON_OZONE_PLATFORM_HINT", "auto")
hl.env("QT_QPA_PLATFORM", "wayland;xcb")
hl.env("GDK_BACKEND", "wayland,x11,*")
hl.env("GTK_THEME", "adw-gtk3-dark")
hl.env("XDG_CURRENT_DESKTOP", "Hyprland")
hl.env("XDG_SESSION_DESKTOP", "Hyprland")
hl.env("XDG_SESSION_TYPE", "wayland")
hl.env("XCURSOR_SIZE", "22")
hl.env("HYPRCURSOR_SIZE", "22")

-----------------------
---- LOOK AND FEEL ----
-----------------------
hl.config({
    general = {
        gaps_in  = 5,
        gaps_out = 8,
        border_size = 1,
        col = {
            active_border   = "rgba(ffffff4d)",
            inactive_border = "rgba(ffffff18)",
        },
        resize_on_border = false,
        allow_tearing    = false,
        layout           = "dwindle",
    },
    decoration = {
        rounding         = 12,
        rounding_power   = 2,
        active_opacity   = 1.0,
        inactive_opacity = 1.0,
        shadow = {
            enabled      = true,
            range        = 16,
            render_power = 3,
            color        = 0x66000000,
        },
        blur = {
            enabled  = true,
            size     = 7,
            passes   = 2,
            vibrancy = 0.12,
        },
    },
    dwindle = {
        preserve_split = true,
    },
    misc = {
        force_default_wallpaper = 0,
        disable_hyprland_logo   = true,
    },
    animations = {
        enabled = true,
    },
})

-- Optional power-saving toggles wrapped safely (avoid keys removed in Hyprland 0.57+ like misc.vfr)
pcall(hl.config, { misc = { disable_splash_rendering = true } })
pcall(hl.config, { render = { direct_scanout = 1 } })

-- Load modular hpOS Lua files safely
pcall(require, "hpos_input")
pcall(require, "hpos_animations")
pcall(require, "hpos_rules")

-------------------
---- AUTOSTART ----
-------------------
hl.on("hyprland.start", function()
    hl.exec_cmd("dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP LIBVA_DRIVER_NAME PATH")
    hl.exec_cmd('sh -c "$HOME/.config/hpos/start-shell.sh"')
end)

---------------------
---- KEYBINDINGS ----
---------------------
local mainMod = "SUPER"

-- Core macOS-inspired hpOS shortcuts (Super acts as Cmd; Ctrl preserved for terminals)
hl.bind(mainMod .. " + space",  hl.dsp.exec_cmd("/usr/local/bin/hpos-spotlight --toggle"))
hl.bind(mainMod .. " + D",      hl.dsp.exec_cmd("/usr/local/bin/hpos-spotlight --toggle"))
hl.bind(mainMod .. " + A",      hl.dsp.exec_cmd("/usr/local/bin/hpos-launchpad"))
hl.bind(mainMod .. " + Escape", hl.dsp.exec_cmd("/usr/local/bin/hpos-monitor"))
hl.bind(mainMod .. " + Return", hl.dsp.exec_cmd("/usr/bin/foot"))
hl.bind(mainMod .. " + E",      hl.dsp.exec_cmd("/usr/bin/thunar"))
hl.bind(mainMod .. " + B",      hl.dsp.exec_cmd("/usr/bin/firefox"))
hl.bind(mainMod .. " + comma",  hl.dsp.exec_cmd("/usr/local/bin/hpos-settings"))
hl.bind(mainMod .. " + I",      hl.dsp.exec_cmd("/usr/local/bin/hpos-installer"))
hl.bind(mainMod .. " + F1",     hl.dsp.exec_cmd("/usr/local/bin/hpos-welcome"))
hl.bind(mainMod .. " + Q",      hl.dsp.window.close())
hl.bind(mainMod .. " + W",      hl.dsp.window.close())
hl.bind(mainMod .. " + Tab",         hl.dsp.exec_cmd("hyprctl dispatch cyclenext"))
hl.bind(mainMod .. " + SHIFT + Tab", hl.dsp.exec_cmd("hyprctl dispatch cyclenext prev"))
hl.bind(mainMod .. " + H",           hl.dsp.exec_cmd("hyprctl dispatch movetoworkspacesilent special:minimized"))
hl.bind(mainMod .. " + SHIFT + H",   hl.dsp.exec_cmd("hyprctl dispatch togglespecialworkspace minimized"))
hl.bind(mainMod .. " + T",      hl.dsp.window.float({ action = "toggle" }))
hl.bind(mainMod .. " + F",      hl.dsp.exec_cmd("hyprctl dispatch fullscreen 0"))
hl.bind(mainMod .. " + L",      hl.dsp.exec_cmd("/usr/bin/hyprlock"))

-- macOS-style screenshots
hl.bind(mainMod .. " + SHIFT + 3", hl.dsp.exec_cmd([[sh -c 'grim "$HOME/Pictures/hpOS-$(date +%Y%m%d-%H%M%S).png" && notify-send -a hpOS "Captura guardada"']]))
hl.bind(mainMod .. " + SHIFT + 4", hl.dsp.exec_cmd([[sh -c 'grim -g "$(slurp)" - | wl-copy && notify-send -a hpOS "Selección copiada"']]))

-- Focus navigation
hl.bind(mainMod .. " + left",  hl.dsp.focus({ direction = "left" }))
hl.bind(mainMod .. " + right", hl.dsp.focus({ direction = "right" }))
hl.bind(mainMod .. " + up",    hl.dsp.focus({ direction = "up" }))
hl.bind(mainMod .. " + down",  hl.dsp.focus({ direction = "down" }))

-- Workspaces 1..6
for i = 1, 6 do
    hl.bind(mainMod .. " + " .. i,         hl.dsp.focus({ workspace = i }))
    hl.bind(mainMod .. " + SHIFT + " .. i, hl.dsp.window.move({ workspace = i }))
end

-- Scroll workspaces with Super + wheel
hl.bind(mainMod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mainMod .. " + mouse_up",   hl.dsp.focus({ workspace = "e-1" }))

-- Move/resize windows with Super + LMB/RMB
hl.bind(mainMod .. " + mouse:272", hl.dsp.window.drag(),   { mouse = true })
hl.bind(mainMod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- HP 15-dw1xxx hardware media, audio & brightness keys (with lightweight OSD)
hl.bind("XF86AudioRaiseVolume",  hl.dsp.exec_cmd("/usr/local/bin/hpos-osd --volume-up"),       { locked = true, repeating = true })
hl.bind("XF86AudioLowerVolume",  hl.dsp.exec_cmd("/usr/local/bin/hpos-osd --volume-down"),     { locked = true, repeating = true })
hl.bind("XF86AudioMute",         hl.dsp.exec_cmd("/usr/local/bin/hpos-osd --volume-mute"),     { locked = true, repeating = true })
hl.bind("XF86AudioMicMute",      hl.dsp.exec_cmd("wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle"), { locked = true, repeating = true })
hl.bind("XF86MonBrightnessUp",   hl.dsp.exec_cmd("/usr/local/bin/hpos-osd --brightness-up"),   { locked = true, repeating = true })
hl.bind("XF86MonBrightnessDown", hl.dsp.exec_cmd("/usr/local/bin/hpos-osd --brightness-down"), { locked = true, repeating = true })
hl.bind("XF86AudioPlay",         hl.dsp.exec_cmd("playerctl play-pause"),                             { locked = true })
hl.bind("XF86AudioPause",        hl.dsp.exec_cmd("playerctl play-pause"),                             { locked = true })
hl.bind("XF86AudioNext",         hl.dsp.exec_cmd("playerctl next"),                                   { locked = true })
hl.bind("XF86AudioPrev",         hl.dsp.exec_cmd("playerctl previous"),                               { locked = true })
