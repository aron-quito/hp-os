// hpOS — Firefox Tuned Profile for HP Laptop 15-dw1xxx
// Intel Core i3-10110U + Intel UHD 8086:9B41 + 4 GB RAM + 1366x768 @ 60 Hz

// 1. Hardware video acceleration (VA-API iHD) & WebRender
user_pref("gfx.webrender.all", true);
user_pref("media.ffmpeg.vaapi.enabled", true);
user_pref("media.hardware-video-decoding.force-enabled", true);
user_pref("media.rdd-ffmpeg.enabled", true);

// CRITICAL for Comet Lake-U (i3-10110U): NO hardware AV1 decode!
// Disabling AV1 forces H.264/VP9 hardware decode and saves ~3-5 W on YouTube.
user_pref("media.av1.enabled", false);

// 2. macOS-like dynamic memory efficiency on 4 GB DDR4 + zram
user_pref("browser.tabs.unloadOnLowMemory", true);
user_pref("browser.sessionstore.interval", 60000);
user_pref("browser.cache.disk.enable", false);
user_pref("browser.cache.memory.enable", true);
user_pref("browser.cache.memory.capacity", 131072);
user_pref("dom.ipc.processCount", 4);

// 3. Minimal wakeups & clean Safari-like privacy defaults
user_pref("toolkit.telemetry.enabled", false);
user_pref("toolkit.telemetry.unified", false);
user_pref("datareporting.healthreport.uploadEnabled", false);
user_pref("extensions.pocket.enabled", false);
user_pref("browser.newtabpage.activity-stream.feeds.telemetry", false);
user_pref("browser.newtabpage.activity-stream.feeds.section.topstories", false);
user_pref("beacon.enabled", false);
user_pref("dom.battery.enabled", false);

// 4. Crisp 60 Hz scrolling & custom Safari-inspired userChrome.css
user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);
user_pref("apz.overscroll.enabled", true);
user_pref("general.smoothScroll.msdPhysics.enabled", true);
