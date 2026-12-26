-- hpOS v1.2 — Named window rules (Hyprland 0.57+ Lua)
hl.window_rule({
    name           = "suppress-maximize-events",
    match          = { class = ".*" },
    suppress_event = "maximize",
})

hl.window_rule({
    name   = "hpos-settings-float",
    match  = { class = "org\\.hpos\\.Settings" },
    float  = true,
    center = true,
    size   = "940 580",
})

hl.window_rule({
    name   = "hpos-monitor-float",
    match  = { class = "org\\.hpos\\.Monitor" },
    float  = true,
    center = true,
    size   = "860 540",
})

hl.window_rule({
    name   = "hpos-launchpad-float",
    match  = { class = "org\\.hpos\\.Launchpad" },
    float  = true,
    center = true,
    size   = "860 520",
})

hl.window_rule({
    name  = "hpos-notifications-float",
    match = { class = "org\\.hpos\\.Notifications" },
    float = true,
})

hl.window_rule({
    name   = "hpos-quicklook-float",
    match  = { class = "org\\.hpos\\.QuickLook" },
    float  = true,
    center = true,
    size   = "760 500",
})

hl.window_rule({
    name   = "hpos-welcome-float",
    match  = { class = "org\\.hpos\\.Welcome" },
    float  = true,
    center = true,
    size   = "780 500",
})

hl.window_rule({
    name   = "hpos-installer-float",
    match  = { class = "org\\.hpos\\.Installer" },
    float  = true,
    center = true,
    size   = "760 560",
})

hl.window_rule({
    name  = "hpos-control-center-float",
    match = { class = "org\\.hpos\\.ControlCenter" },
    float = true,
})

hl.window_rule({
    name   = "hpos-spotlight-float",
    match  = { class = "org\\.hpos\\.Spotlight" },
    float  = true,
    center = true,
})

hl.window_rule({
    name  = "hpos-menu-float",
    match = { class = "org\\.hpos\\.Menu" },
    float = true,
})

hl.window_rule({
    name   = "portal-gtk-float",
    match  = { class = "xdg-desktop-portal-gtk" },
    float  = true,
    center = true,
})

hl.window_rule({
    name  = "pip-float",
    match = { title = "Picture-in-Picture" },
    float = true,
    pin   = true,
    size  = "420 236",
})

hl.window_rule({
    name  = "pip-float-es",
    match = { title = "Imagen en imagen" },
    float = true,
    pin   = true,
    size  = "420 236",
})

hl.window_rule({
    name     = "fix-xwayland-drags",
    match    = {
        class      = "^$",
        title      = "^$",
        xwayland   = true,
        float      = true,
        fullscreen = false,
        pin        = false,
    },
    no_focus = true,
})
