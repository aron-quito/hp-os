-- hpOS v1.2 — ELAN0709 I2C Precision Touchpad & 1:1 Wayland Gestures (Hyprland 0.57+ Lua)
local ok = pcall(hl.config, {
    input = {
        kb_layout    = "es,us",
        follow_mouse = 1,
        sensitivity  = 0.15,
        touchpad = {
            natural_scroll       = true,
            ["tap-to-click"]     = true,
            drag_lock            = false,
            disable_while_typing = true,
            scroll_factor        = 0.60,
        },
    },
})

if not ok then
    pcall(hl.config, {
        input = {
            kb_layout    = "es,us",
            follow_mouse = 1,
            sensitivity  = 0.15,
            touchpad = {
                natural_scroll = true,
                tap_to_click   = true,
            },
        },
    })
end

pcall(hl.gesture, {
    fingers   = 3,
    direction = "horizontal",
    action    = "workspace",
})

pcall(hl.gesture, {
    fingers   = 4,
    direction = "horizontal",
    action    = "workspace",
})
