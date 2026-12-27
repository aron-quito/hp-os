# Contexto Completo del Proyecto — hpOS

Documento de referencia y traspaso (*handoff*) con todo el contexto técnico, decisiones de arquitectura, perfil real de hardware, historial de depuración (`v1.0` → `v1.2`), estado actual y guía para continuar el desarrollo desde una **MacBook Air** junto a la **HP Laptop 15-dw1xxx**.

- **Repositorio GitHub:** https://github.com/aron-quito/hp-os (`main`)
- **Versión de código actual:** **hpOS v3.0 (Sequoia GNOME Edition)** (especificación formal en [`docs/REQUIREMENTS.md`](REQUIREMENTS.md))
- **Último commit ISO verificado:** `b5f3091` (**hpOS v2.0.1**, `run 52026681418`)
- **Última actualización de este documento:** 2026-12-26

---

## 1. Visión y requisitos del usuario

- **Objetivo principal:** crear **hpOS**, un sistema operativo Linux basado en **Arch Linux minimalista**, adaptado y optimizado específicamente para la **HP Laptop 15-dw1xxx**, con la máxima duración de batería posible, ligereza extrema y fluidez a 60 Hz.
- **Experiencia UX (inspiración macOS, siendo críticos con Linux):**
  - Apariencia minimalista estilo macOS (tema oscuro/claro translúcido, iconos `Papirus-Dark`, `adw-gtk3-dark`, barra superior, Dock de cristal flotante, menú superior `◆ hpOS`).
  - Gestos multitáctiles 1:1 en el trackpad (`ELAN0709` I2C).
  - Gestor de archivos estilo Finder (Thunar afinado + **Vista Rápida / Quick Look**).
  - Buscador **Spotlight (`Super+Space`)** con calculadora segura, conversor de unidades, búsqueda de archivos bajo demanda (sin demonio indexador continuo) y acciones del sistema.
  - **Sin límites artificiales de RAM:** usar filosofía macOS (memoria comprimida `zram` `zstd` + `MGLRU` + **App Nap real vía `cgroups v2`** para ralentizar/congelar apps en segundo plano sin audio ni terminales).
  - **Honestidad con apps de terceros:** perfiles curados + sintetizador `hpos-opt` + avisos no invasivos cuando una app no está optimizada o corre bajo XWayland + exportación de brief para optimización asistida por **Antigravity**.
  - **Navegador por defecto:** **Firefox** afinado (Wayland nativo + VA-API Intel `iHD` + WebRender + **`media.av1.enabled=false`** + descarga automática de pestañas).
  - **Distribución:** ambos — **ISO bootable (`archiso` compilada en GitHub Actions)** e **instalador declarativo** (`installer/install-hpos.sh`) + instalador gráfico Dual Boot / Disco Completo (`hpos-installer`).

---

## 2. Hardware real medido (`HP Laptop 15-dw1xxx`)

Capturado directamente desde Windows 11 en el dispositivo objetivo:

| Subsistema | Modelo / Detalle exacto | ID / Notas clave |
|---|---|---|
| **Equipo / Placa** | `HP Laptop 15-dw1xxx` / Board `85F1` (v37.30) | BIOS Insyde `F.68` (2024-10-13), UEFI x86_64 |
| **CPU** | Intel Core i3-10110U (Comet Lake-U, 2c/4t, 15W TDP) | `intel_pstate` HWP/EPP, RAPL PL1/PL2, `thermald`, PC8/PC10 |
| **GPU** | Intel UHD Graphics (Gen 9.5) | `PCI\VEN_8086&DEV_9B41&SUBSYS_85F1103C` — `i915` FBC/PSR/DC5-DC6/GuC-HuC. **NO decodifica AV1 por hardware** |
| **Pantalla** | 1366×768 @ 60 Hz (eDP integrada) | 60 FPS fluidos con bajo consumo GPU; toggle PSR disponible si hay parpadeo |
| **RAM** | 4 GB DDR4-2667 (Micron `4ATF51264HZ-3G2J1`, 1×4 GB) | Base hpOS objetivo ~280–350 MB + `zram` `zstd` (4 GB) + `MGLRU` |
| **Almacenamiento** | KIOXIA 256 GB NVMe (`KXG60ZNV256G`) | APST (`default_ps_max_latency_us=10000`) + Btrfs `zstd:1` |
| **Wi-Fi** | Realtek RTL8821CE 802.11ac | `PCI\VEN_10EC&DEV_C821&SUBSYS_831A103C` — `rtw88` ASPM/LPS + toggle *Modo Estabilidad* |
| **Bluetooth** | Realtek Bluetooth 4.2 | `USB\VID_0BDA&PID_B00A` (auriculares conocidos: AirPods Pro #4, Redmi Buds 3 Lite, Thinkplus LP40pro, TWS V5.1) |
| **Ethernet** | Realtek PCIe GbE Family | `PCI\VEN_10EC&DEV_8168&SUBSYS_85F1103C` — Runtime PM `auto` + WoL desactivado |
| **Audio** | Realtek High Definition Audio (ALC236) + Intel Display Audio | `VEN_10EC&DEV_0236` / `VEN_8086&DEV_280B` — `power_save=1` + WirePlumber suspend 3 s |
| **Trackpad** | ELAN0709 Precision Touchpad (I2C HID) | `ACPI\ELAN0709` — gestos 1:1 en Wayland (`libinput`), wakeup activo para evitar lag |
| **Cámara** | HP TrueVision HD Camera | `USB\VID_13D3&PID_56C9` — autosuspensión USB |
| **Radio button** | HP Wireless Button | `ACPI\HPQ6001` |
| **Suspensión** | **ACPI S3 Deep Sleep** + Hibernate | S0ix NO soportado por el firmware. *Safe Sleep*: `suspend-then-hibernate` (2 h) |
| **Batería** | `PABAS0241231` | Capacidad actual medida: **35.032 Wh** (nominal ~41.04 Wh → ~85 % de salud) |

---

## 3. Análisis honesto de autonomía de batería

El usuario busca que hpOS dure como una MacBook Air. Evaluación técnica realista:

- **Límite físico vs MacBook Air M2/M3:** esta HP tiene **35.03 Wh** (vs 52.6 Wh de una MBA 13", **−33 %**) y un CPU x86 **14nm++** con pantalla de **15.6"** (vs ARM 3–5 nm unificado). Ningún SO puede empatar literalmente 15–18 h sobre este silicio.
- **Lo que hpOS SÍ logra (casi 2× frente a Windows 11):**

| Escenario (batería actual 35 Wh) | Windows 11 típico | hpOS afinado (objetivo real) |
|---|---|---|
| Reposo / lectura / notas (brillo 35–40 %) | ~6.5–8 W (**4.5–5.3 h**) | **~2.8–3.6 W → 9.5–12.5 h** |
| Uso mixto (web ligera, PDFs, música, YouTube VA-API) | ~8.5–11 W (**3.2–4.1 h**) | **~4.2–5.5 W → 6.5–8.3 h** |
| Tapa cerrada (*Standby*) | Drena si despierta | **S3 real + Safe Sleep (2 h) → casi 0 % de noche** |

- **Techo futuro:** reemplazar la batería desgastada (35 → 41 Wh) sumaría ~17 % (+1–1.5 h). Con la misma arquitectura de hpOS en una laptop moderna de 55–70 Wh (Lunar Lake / Ryzen eficiente), sí competiría cara a cara con una MacBook Air.

---

## 4. Historial de versiones, bugs resueltos y lecciones aprendidas

> Esta sección registra todo lo que falló y se corrigió en pruebas reales para **no repetir errores** en futuras sesiones.

### v1.0 — Repositorio inicial e ISO base
- **`bc584d1`**: creación de los 85 archivos iniciales (`docs/`, `system/`, `core/`, `desktop/`, `installer/`, `iso/`, `tests/`, `.github/workflows/build-iso.yml`). Todo con finales de línea **LF** (`.gitattributes`).
- **`59775be`**: corrección de 1 carácter detectada por CI (`run 51998898650`): `safe_calc()` en `core/ui/hpos_spotlight.py` omitía `^` en el filtro de operadores (`"+-*/%^"`). Validación pasó **15/15**.
- **`6951a3d`**: hardening para `archiso` moderno (`mkinitcpio-archiso`, `e2fsprogs`, `HOOKS=(... microcode ... archiso)` sin `initrd intel-ucode.img` duplicado, `zstd -6`, `hpos-live-init.service`, autodetección de `bootmodes=('uefi.systemd-boot')`).
- **Build Actions `51999829246`**: PASS en 2m 34s.
- **Resultado del primer arranque live en la HP 15-dw1xxx:**
  - `sudo hpos-doctor` dio **todo OK** excepto **`LIBVA_DRIVER_NAME` no definido** (debía ser `iHD`).
  - La interfaz estaba vacía/rota (sin dock, menús, reloj, spotlight, instalador gráfico ni tutorial).

### v1.1 — Experiencia visual, entorno VA-API e instalador gráfico
- **`89a28bf`**:
  - **Causa 1 (`LIBVA_DRIVER_NAME`):** `greetd` no cargaba `/etc/environment.d/` y `sudo` limpiaba el entorno. Solución: escribir `/etc/environment` + `/etc/profile.d/hpos-env.sh` + wrapper `/usr/local/bin/hpos-session` y actualizar `hpos_doctor.py` (`detect_libva_driver()`) para leer `/etc/environment` incluso bajo `sudo`.
  - **Causa 2 (`gtk4-layer-shell`):** requiere `LD_PRELOAD=/usr/lib/libgtk4-layer-shell.so` en Arch Linux. Inyectado en los wrappers de `hpos-spotlight`, `hpos-control-center`, `hpos-dock` y `hpos-menu`, con `try/except` de fallback.
  - **Componentes nuevos añadidos:**
    - `core/tools/hpos_wallpaper.py` (genera wallpaper **macOS Sequoia** 1366×768 PNG con stdlib pura + `swaybg`).
    - `core/ui/hpos_dock.py` (Dock de cristal flotante siempre visible con iconos `Papirus-Dark`).
    - `core/ui/hpos_menu.py` (menú superior `◆ hpOS`: Acerca de, Ajustes, App Nap, Instalar, Guía, Suspender, Bloquear, Reiniciar, Apagar).
    - `core/ui/hpos_welcome.py` (ventana de Bienvenida y Tutorial de 3 pestañas).
    - `core/ui/hpos_installer.py` + `iso/airootfs/usr/local/bin/hpos-install-disk` con soporte **Dual Boot seguro junto a Windows 11** o Disco Completo.
    - `desktop/hpos/start-shell.sh` (log de arranque en `~/.cache/hpos/shell.log`).
    - `desktop/waybar/config.jsonc` y `style.css` (28 px, sin glifos PUA rotos, reloj centrado, batería + W reales).
    - Tema unificado `desktop/gtk/settings.ini` (`adw-gtk3-dark` + `Papirus-Dark`).
    - Paquetes añadidos (solo `core`/`extra`): `swaybg`, `papirus-icon-theme`, `adw-gtk-theme`, `fuzzel`, `gsettings-desktop-schemas`.
  - **Build Actions `52010783562`**: PASS en 3m 55s (19/19 tests).
  - **Resultado del segundo arranque live (confirmado con 2 fotos del usuario):**
    - Apareció **`"You're using an autogenerated config! ... ~/.config/hypr/hyprland.lua"`**, la ventana *Welcome to Hyprland!* con triángulos azules por defecto y el banner rojo **`"Hyprland was started without start-hyprland"`**.

### v1.2 — Migración nativa a Hyprland 0.57+ (`hyprland.lua`) y `start-hyprland`
- **Causa raíz definitiva:** Arch Linux instaló **`hyprland-0.57.2`**, versión que **dejó de leer `hyprland.conf`** y exige **`~/.config/hypr/hyprland.lua`** + el wrapper **`start-hyprland`**.
- **`1312e10`**:
  - Migración completa a la API Lua oficial verificada en `hyprwm/Hyprland/example/hyprland.lua`:
    - `desktop/hypr/hyprland.lua`
    - `desktop/hypr/hpos_input.lua` (`hl.gesture` 3 y 4 dedos + `ELAN0709`)
    - `desktop/hypr/hpos_animations.lua` (`hl.curve` spring/bezier + `hl.animation`)
    - `desktop/hypr/hpos_rules.lua` (`hl.window_rule` con `name` y `match`)
  - `hpos-session` ahora ejecuta **`start-hyprland`**.
  - `installer/apply-user-config.sh` elimina cualquier `hyprland.conf` residual e instala los `*.lua`.
  - `core/ui/hpos_settings.py` (`render_trackpad_conf`) ahora genera `~/.config/hypr/hpos_input.lua`.
  - CI (`.github/workflows/build-iso.yml`) valida sintaxis Lua con **`luac -p desktop/hypr/*.lua`**.
- **Build Actions `52014535464`**: PASS en 3m 33s (`luac -p` + `19/19` tests + `mkarchiso`).
- **ISO v1.2 verificada:** `hpOS-2026.12.26-x86_64.iso` (**2,173.25 MB**) — SHA256: `76cba8815425a6e3dffda18d1a6404025f1c0ba88bd798939e5683c30761765b`.
- **USB grabado y verificado (`Disk 1 — Kingston DataTraveler 3.0`, 57.73 GB, GPT):** `OK` — `2,278,815,744` bytes escritos (`D:` 1,931.19 MB + EFI 242 MB).
  - *(Nota Windows: el script grabador `out/flash-hpos-usb.ps1` falló primero en PowerShell 5.1 por un em-dash `—` interpretado como Windows-1252, y luego se pausó por QuickEdit `Seleccionar` en la consola; corregido a ASCII y completado tras pulsar `Esc`/`Enter`).*

### v1.3 — Ingeniería de requisitos, conectividad real, OSD y pulido UX macOS
- **Especificación formal:** creado [`docs/REQUIREMENTS.md`](REQUIREMENTS.md) con requisitos funcionales (`FR-01`–`FR-10`), no funcionales (`NFR-01`–`NFR-06`) y matriz de completitud.
- **Corrección de bugs reales de las 4 capturas v1.2:**
  - Eliminados `misc.vfr` y `["tap-to-click"]` (ahora `tap_to_click`) en `hyprland.lua`, `hpos_input.lua` y `render_trackpad_conf()`.
  - Corregido `desktop/foot/foot.ini` (`[colors]` → `[colors-dark]`).
  - Waybar compactada para `1366×768` sin recortes a la derecha.
  - Reescritos `hpos-dark.css` y `hpos-light.css` + `gtk-application-prefer-dark-theme` y `STYLE_PROVIDER_PRIORITY_USER` (eliminados fondo blanco de Spotlight y texto oscuro en sidebar de Ajustes).
  - Deduplicado `Ajustes de hpOS` en Spotlight y eliminados literales `None W` / `None h`.
- **Nuevos subsistemas desacoplados y testeables:**
  - `core/hpos_common/connectivity.py`: Wi-Fi (`nmcli`), Bluetooth (`bluetoothctl`), Night Shift (`gammastep`) y No Molestar (`makoctl`).
  - `core/hpos_common/theme.py`: cambio de tema Oscuro/Claro en vivo (`state.json`, `gtk-3.0`/`gtk-4.0`, `gsettings`, recarga de shell).
  - `core/tools/hpos_osd.py`: OSD ligero (sin demonio) vía `notify-send`/`mako` para volumen y brillo.
- **Apps y ergonomía actualizadas:**
  - `hpos-control-center`: cuadrícula `2×2` de toggles rápidos, sliders reales con `%` en vivo, perfil reactivo y cambio real de tema.
  - `hpos-settings`: gestión gráfica asíncrona de Wi-Fi (con entrada de contraseña en línea) y Bluetooth, sliders de sensibilidad/scroll en Trackpad `ELAN0709`, Night Shift, tema en vivo y telemetría refrescable.
  - `hpos-dock`: zona exclusiva (`auto_exclusive_zone_enable`), punto indicador de app en ejecución y *focus-or-launch*.
  - `hyprland.lua`: atajos `Super+W`, `Super+Tab`/`Shift+Tab`, `Super+H`/`Shift+H` y teclas físicas enlazadas a `hpos-osd`. Eliminados los `.conf` obsoletos de Hyprland (`hyprland.conf`, `hpos-input.conf`, `hpos-animations.conf`, `hpos-rules.conf`).
  - `hpos-installer` + `hpos-install-disk`: soporte `--timezone` y selector de zona horaria.
  - Paquetes `core`/`extra` añadidos: `gammastep`, `powertop`, `openssh`, `imv`, `zathura`, `zathura-pdf-mupdf`.
- **Suite de pruebas:** añadido `tests/test_hpos_v13.py` cubriendo conectividad, temas, OSD, dock, formateadores, zona horaria y regresiones.

### v2.0 — Overhaul completo estilo macOS Sequoia (paneles ricos, iconos squircle, 0 transparencias fantasma)
- **Corrección de bugs de las capturas v1.3:**
  - `hpos_appnapd.py`: `is_native_hpos_or_system_class()` exime `org.hpos.*`, `hpos-*`, `thunar`, `imv`, `zathura`, eliminando el spam de `"sin optimizar"`.
  - `hpos_opt.py`: apps nativas marcadas como `optimized` (`hpos-native`) + `filter_clutter=True` para ocultar basura XFCE (`About Xfce`, `Bulk Rename`).
  - `hpos_doctor.py`: fallback a `/proc/cmdline` y `/etc/modprobe.d/10-hpos-i915.conf` cuando `/sys/module/i915/parameters/*` devuelve `PermissionError` sin `sudo`.
  - **Cero transparencia fantasma:** `inactive_opacity = 1.0` en `hyprland.lua` + fondos sólidos opacos (`#1c1d22` / `#f4f5f8`) en `hpos-dark.css` y `hpos-light.css` (solo Dock y Waybar usan cristal translúcido).
- **Identidad visual macOS Sequoia:**
  - 8 iconos SVG squircle propios en `core/ui/icons/` (Finder, Launchpad, Terminal, Spotlight, Ajustes, Monitor, Instalar, Guía).
  - Kit compartido `core/ui/hpos_ui.py` (titlebars con semáforo rojo/amarillo/verde arrastrables, secciones agrupadas inset, carga de iconos full-color, acentos dinámicos).
  - 6 presets de fondo de pantalla nativos `1366×768` en `hpos_wallpaper.py` + 6 colores de énfasis en `theme.py`.
- **Nuevos servicios desacoplados y testeables:**
  - `core/hpos_common/audio.py` (PipeWire/WirePlumber + MPRIS `playerctl`).
  - `core/hpos_common/system_info.py` (RAM, procesos, discos, zona horaria, historial `makoctl`).
  - Ampliado `core/hpos_common/connectivity.py` (`forget_wifi`, `list_network_interfaces`, `get_wifi_details`, `scan_bluetooth_discover`, `remove_bluetooth`).
- **Apps nuevas y reconstruidas:**
  - **`hpos-settings` (12 paneles):** Wi-Fi, Bluetooth, Red, Sonido, Pantalla, Apariencia y Fondo, Escritorio y Dock, Batería y Energía, App Nap y Apps, Trackpad y Teclado, Almacenamiento y Fecha, Acerca de esta HP + Doctor visual.
  - **`hpos-monitor` (`Super+Esc`):** Monitor de Actividad (CPU/RAM/Batería/App Nap, lista de procesos con *Forzar salida* y Doctor visual).
  - **`hpos-launchpad` (`Super+A`):** Cuadrícula visual de aplicaciones estilo Launchpad.
  - **`hpos-notifications` (clic en reloj):** Calendario, No Molestar, widget de Batería/RAM e historial de notificaciones.
  - **`hpos-spotlight`:** Panel dividido con iconos a color y vista previa en vivo (respuesta gigante para cálculo/unidades).
  - **`hpos-control-center`:** Layout macOS de 2 columnas + reproductor multimedia (`playerctl`) + Captura/Bloquear + Monitor.
  - **`hpos-dock`:** Iconos squircle a color en dos secciones con separador de cristal y etiquetas configurables.
  - **`hpos-welcome`:** Onboarding moderno con pills segmentadas y personalización rápida.

### v2.0.1 — Auditoría de seguridad, arquitectura root↔usuario y hot-reload en vivo
- **Energía real root↔usuario (`hpos-powerd`):** añadido socket UNIX estrictamente validado `/run/hpos/powerd.sock` (`RuntimeDirectory=hpos` en `hpos-powerd.service`) y `/run/hpos/power-status.json` compartido con `hpos-appnapd`. Ahora pulsar `Eco/Bal/Perf` en UI cambia realmente `RAPL PL1/PL2`, `HWP EPP` y `no_turbo`.
- **Seguridad y Safe Sleep (`hpos-install-disk` + `hpos-installer`):** validación regex estricta, `--password-stdin` (sin contraseñas en `ps`), `arch-chroot` con heredoc `'CHROOT_EOF'` (cero inyección), `chpasswd` por stdin, hook `resume` + `mkinitcpio -P` (hibernación Safe Sleep funcional), `systemd-timesyncd.service` y `fstrim.timer`.
- **Higiene de daemons y sockets:** `hpos-spotlight.service` usa wrapper `/usr/local/bin/hpos-spotlight` (`LD_PRELOAD` garantizado), socket Spotlight restringido a `0o600`, `start-shell.sh` evita duplicar daemons, `hpos-opt` sanea nombres de unidad systemd, `hpos-quicklook` limpia temporales PDF.
- **Popovers estilo macOS:** toggle al volver a clicar, exclusión mutua (`menu` / `control-center` / `notifications`) y auto-cierre al clicar fuera (`claim_popover`, `release_popover`, `attach_popover_autoclose` en `hpos_ui.py`).
- **Desarrollo *in-OS* sin reconstruir ISO:** añadido `hpos-reload` (`core/tools/hpos_reload.py`) para sincronizar `core/` + `desktop/` y recargar Hyprland/Waybar/Mako/Dock/Spotlight en <2 s (local o vía SSH desde MacBook Air).
- **Suite de auditoría:** añadido `tests/test_hpos_audit.py`.

### v3.0 — Sequoia GNOME Edition (conservando 100 % del motor de batería/kernel hpOS)
- **Por qué se migró:** las pruebas reales de `v2.0.1` confirmaron **`hpOS Doctor: 100%`** en hardware/batería/kernel, pero revelaron el techo de un escritorio artesanal sobre Hyprland (herencia de `LD_PRELOAD=libgtk4-layer-shell.so` rompiendo Firefox, sin barras de título universales, retraso Python en volumen, Thunar inglés tipo Win98, barra `[1] 2 3 4` y overlay live de 256 MB).
- **Solución arquitectónica (estilo Zorin OS / Ubuntu / Pop!_OS):**
  - **Escritorio:** **GNOME 51 Minimalista (Wayland) + GDM** (100 % Arch `core`/`extra`, cero AUR).
  - **Sin indexadores pesados:** `localsearch-3`, `tinysparql-3`, `tracker-miner-fs-3`, `tracker-extract-3` enmascarados (`crawling-interval=-2`, ahorro ~150 MB RAM y batería).
  - **macOS Sequoia de fábrica (`desktop/gnome/00-hpos-macos` + `gtk4-macos.css`/`gtk3-macos.css`):** botones semáforo rojo/amarillo/verde a la izquierda en **TODAS** las apps, Mission Control real (3 dedos arriba), escritorios dinámicos (sin `[1] 2 3 4`), scroll natural + tap-to-click `ELAN0709`, OSD nativo <10 ms, tema oscuro + acento azul + `Papirus-Dark` + `Inter 10` + carpetas 100 % en español.
  - **Ecosistema completo de apps:** `Nautilus` + `sushi` (Quick Look con Espacio), `Loupe` (fotos), `Papers` (PDF), `Celluloid` (video VA-API), `GNOME Console`, `Text Editor`, `Calculator`, `Clocks`, `Calendar`, `System Monitor`, `Disks`, `Firefox` VA-API, `Flatpak` + Flathub.
  - **App compañera minimalista:** **`hpOS Studio`** (`core/ui/hpos_studio.py`, Libadwaita nativa) con 3 pestañas limpias: *Energía* (batería, `Eco/Bal/Perf/Auto` vía `/run/hpos/powerd.sock` + animaciones GNOME), *Hardware* (`hpOS Doctor` visual + `RTL8821CE` + `PSR`) y *Sistema* (instalador Dual Boot, 6 fondos nativos `1366×768` y optimizador de apps).
  - **Fixes raíz de hardware y live ISO:** permisos de brillo `chgrp video && chmod g+w` en `99-hpos-power.rules` y `hpos-boot-tune.service`, `cow_spacesize=1G` en `01-hpos-live.conf`, `LD_PRELOAD` eliminado de helpers y wrappers.

---

## 5. Estado actual y flujo recomendado desde MacBook Air

- **Pendiente inmediato:** arrancar el USB **hpOS v1.2** recién grabado en la HP (`F9` → *Kingston DataTraveler 3.0 UEFI*) y confirmar cómo carga `hyprland.lua` + Waybar + Dock + Bienvenida + atajos (`Super+Space`, `Super+Enter`, `Super+E`, `Super+,`).
- **Por qué es ideal seguir el desarrollo desde la MacBook Air:**
  1. Entorno Unix/LF nativo (Python 3, `bash`, `git`) sin fricciones de PowerShell 5.1 ni UAC.
  2. La arquitectura ARM de la MacBook Air **no** afecta nada: `hpOS-x86_64.iso` se compila en **GitHub Actions**.
  3. **Flujo "dos máquinas":** Antigravity + repo en la MacBook Air; hpOS limpio en la HP (y más adelante **SSH** para editar configs, correr `powertop`/`hpos-doctor` y recargar Hyprland en caliente sin cargar ningún IDE en los 4 GB de la HP).

### Comandos rápidos en macOS
```bash
git clone https://github.com/aron-quito/hp-os.git
cd hp-os
python3 -m unittest discover -s tests -v
```
- **Para grabar una ISO futura desde macOS:** `sudo dd if=hpOS-*.iso of=/dev/rdiskN bs=4m status=progress` (o BalenaEtcher).
- **Para diagnosticar dentro de hpOS si algo falla:**
  ```bash
  cat ~/.cache/hpos/shell.log
  sudo hpos-doctor --json > doctor.json
  ```
- **Para medir consumo puro de batería (sin IDE abierto):**
  ```bash
  sudo powertop --time=30 --csv=powertop.csv
  ```

---

## 6. Hoja de ruta sugerida (próximo paso)

1. **Hacer commit + push de v1.3 y compilar ISO en GitHub Actions** (`luac -p`, tests y `mkarchiso`).
2. **Validar v1.3 en vivo** en la HP 15-dw1xxx (sin banner rojo, sin error `foot`, Waybar completa, Spotlight oscuro, Ajustes con Wi-Fi/BT reales, Control Center 2×2, Dock con puntos activos y `hpos-osd`).
3. **Dual Boot (40–45 GB en NVMe)** + snapshots Btrfs automáticos (`snapper` + hook `pacman`).
4. **Calibración real de vatios sobre el hardware:** conectar por **SSH** desde la MacBook Air, analizar `doctor.json` + `powertop.csv` para cazar bloqueadores de **PC8/PC10** y ajustar `PL1/PL2` reales (objetivo 5–7 W en Eco, 2.8–3.6 W en reposo).
