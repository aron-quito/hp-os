# Especificación Formal de Requisitos — hpOS v1.3

Documento de ingeniería de software que establece la visión, restricciones físicas, requisitos funcionales (**FR-01** a **FR-10**), requisitos no funcionales (**NFR-01** a **NFR-06**) y matriz de completitud de **hpOS**, un sistema operativo Arch Linux minimalista inspirado en **macOS** y optimizado específicamente para la **HP Laptop 15-dw1xxx**.

---

## 1. Visión del producto y restricciones de diseño

| Eje | Restricción / Meta verificable |
|---|---|
| **Hardware objetivo** | `HP Laptop 15-dw1xxx` — Intel Core `i3-10110U` (2c/4t, 15W), Intel UHD `8086:9B41` (sin AV1 HW), `1366×768 @ 60 Hz`, 4 GB DDR4-2667, KIOXIA 256 GB NVMe, `RTL8821CE` Wi-Fi + BT 4.2, `ELAN0709` I2C Touchpad, batería real `35.03 Wh`. |
| **Presupuesto de RAM** | Base de escritorio (Hyprland + Waybar + Dock + Mako + `hpos-appnapd` + `hpos-spotlight`) entre **~280–350 MB**, complementada con `zram` `zstd` (4 GB) y `MGLRU`. Sin límites rígidos sobre apps activas. |
| **Presupuesto energético** | Reposo ~**2.8–3.6 W** (9.5–12.5 h), uso mixto ~**4.2–5.5 W** (6.5–8.3 h), tapa cerrada en **ACPI S3 + Safe Sleep** (`suspend-then-hibernate` a las 2 h). |
| **Pantalla** | Todo debe caber con holgura y contraste legible en **1366×768 @ 60 Hz** sin recortes ni solapamientos. |
| **Ecosistema de paquetes** | **Cero dependencias AUR.** Solo repositorios oficiales Arch (`core` / `extra`). |
| **Demonios en segundo plano** | **Cero indexadores continuos** (`baloo`/`tracker`). Búsqueda de archivos bajo demanda (`fd`). |

---

## 2. Requisitos funcionales

### FR-01 — Desktop Shell y Barra de Menú (`Waybar` + `hpos-menu`)
- **FR-01.1:** Barra superior fija de `28 px` con menú izquierdo `◆ hpOS`, espacios de trabajo (`1–4`), título de ventana acotado (`max-length: 20`), reloj centrado y controles derechos compactos (`energía/W`, `red`, `volumen`, `Buscar`, `Panel`).
- **FR-01.2:** Sin desbordamiento ni recorte en el borde derecho a `1366 px` de ancho.
- **FR-01.3:** Menú `◆ hpOS` estilo Apple con acceso a *Acerca de esta HP*, *Ajustes*, *App Nap*, *Instalar hpOS*, *Guía*, *Suspender (Safe Sleep)*, *Bloquear*, *Reiniciar* y *Apagar*.

### FR-02 — Dock Flotante (`hpos-dock`)
- **FR-02.1:** Dock estilo cristal translúcido en el borde inferior con `LayerShell.auto_exclusive_zone_enable` para que ninguna ventana quede tapada.
- **FR-02.2:** Indicador visual de app en ejecución (punto inferior de `4 px` estilo macOS) actualizado dinámicamente vía IPC de Hyprland.
- **FR-02.3:** Comportamiento *focus-or-launch*: si la app ya está abierta (excepto lanzadores puntuales como Spotlight o nuevas terminales), la enfoca; si no, la inicia.

### FR-03 — Spotlight (`hpos-spotlight`, `Super+Space`)
- **FR-03.1:** Daemon residente GTK4 + Layer Shell sin doble marco ni fondos blancos residuales.
- **FR-03.2:** Lanzador de aplicaciones con deduplicación de entradas e insignias de estado de optimización (`⚡ hpOS`, `🔧 Opt`, `⚠ Std`).
- **FR-03.3:** Calculadora aritmética segura basada en AST (sin `eval()`), conversor de unidades, búsqueda de archivos bajo demanda (`fd`), acciones del sistema y búsqueda web explícita (`?consulta`).

### FR-04 — Centro de Control (`hpos-control-center`)
- **FR-04.1:** Cuadrícula `2×2` de *quick toggles* estilo macOS: **Wi-Fi** (muestra SSID activo o estado), **Bluetooth**, **No Molestar** (`makoctl`), y **Night Shift** (`gammastep` 4000K).
- **FR-04.2:** Selector segmentado de perfil energético (`Eco`, `Bal`, `Perf`) con actualización visual inmediata del botón activo.
- **FR-04.3:** Deslizadores de **Brillo** y **Volumen** inicializados desde el hardware real (`brightnessctl` / `wpctl`) con porcentaje en vivo.
- **FR-04.4:** Cambio de tema **Oscuro / Claro** en vivo que persiste en `state.json`, actualiza `gtk-3.0`/`gtk-4.0`/`gsettings` y recarga los componentes del shell.
- **FR-04.5:** Nunca mostrar valores crudos de Python como `None W` o `None h`.

### FR-05 — Ajustes del Sistema (`hpos-settings`)
- **FR-05.1:** Navegación lateral de alto contraste tanto en modo oscuro como claro, con áreas desplazables para `1366×768`.
- **FR-05.2:** **Batería y Energía:** telemetría limpia (`%`, estado, `W`, estimación), botón de actualización y cambio reactivo entre `Eco (7W)`, `Equilibrado (10W)`, `Rendimiento (15W)` y `Auto`.
- **FR-05.3:** **App Nap y Optimizador:** listado desplazable de apps, acciones *Optimizar*, *Revertir* y exportación de brief para **Antigravity**.
- **FR-05.4:** **Trackpad `ELAN0709`:** scroll natural, *tap-to-click* (`tap_to_click`), desactivar al escribir, deslizadores de **Sensibilidad** y **Velocidad de desplazamiento**, generando `~/.config/hypr/hpos_input.lua` válido para Hyprland `0.57+`.
- **FR-05.5:** **Pantalla y Animaciones:** cambio real de tema Oscuro/Claro en vivo, interruptor **Night Shift (4000K)** y toggle Intel PSR.
- **FR-05.6:** **Red y Bluetooth:** gestión gráfica real con `nmcli` (interruptor Wi-Fi, escaneo asíncrono, conexión con contraseña en línea, desconexión), `bluetoothctl` (interruptor BT, listado de dispositivos, emparejamiento/conexión/desconexión) y toggle `RTL8821CE` Eficiencia/Estabilidad.
- **FR-05.7:** **Acerca de esta HP:** versión (`hpOS 1.3`), métricas de CPU/RAM/`zram`/NVMe y acceso a `hpOS Doctor`.

### FR-06 — Gestión de Ventanas y Feedback de Hardware (`Hyprland 0.57+ Lua` + `hpos-osd`)
- **FR-06.1:** Configuración 100% Lua nativa (`hyprland.lua`, `hpos_input.lua`, `hpos_animations.lua`, `hpos_rules.lua`) sin claves obsoletas (`misc.vfr`, `tap-to-click`, `windowrulev2`, `workspace_swipe`) ni banner rojo de errores.
- **FR-06.2:** Atajos estilo macOS: `Super+W` y `Super+Q` cerrar ventana, `Super+Tab` / `Super+Shift+Tab` ciclar ventanas, `Super+H` ocultar al espacio especial `minimized`, `Super+Shift+H` mostrar/ocultar minimizadas, gestos 1:1 de 3 y 4 dedos.
- **FR-06.3:** Utilidad ligera `hpos-osd` (sin demonio) para teclas físicas de volumen y brillo con notificaciones reemplazables (`mako` + barra de progreso `int:value`).

### FR-07 — Gestión de Archivos y Apps Diarias
- **FR-07.1:** Thunar afinado como Finder con marcadores en español y **Vista Rápida (`hpos-quicklook`)**.
- **FR-07.2:** Firefox afinado (Wayland nativo + VA-API `iHD` + `media.av1.enabled=false`).
- **FR-07.3:** Terminal `foot` con sección `[colors-dark]` válida (sin advertencias al abrir).
- **FR-07.4:** Visores ultraligeros oficiales: `imv` (imágenes Wayland), `zathura` + `zathura-pdf-mupdf` (PDF) y `mpv` (video VA-API).

### FR-08 — Arquitectura de Energía y Memoria
- **FR-08.1:** `hpos-powerd` + `tlp` + `thermald` con perfiles `eco`/`balanced`/`performance`/`auto` (RAPL PL1/PL2 + HWP EPP + turbo).
- **FR-08.2:** `hpos-appnapd` basado en `cgroups v2` eximiendo audio activo y terminales.
- **FR-08.3:** `zram` (`zstd`, 4 GB) + `MGLRU` + `journald` volátil en RAM + **Safe Sleep** (`suspend-then-hibernate`, 2 h).

### FR-09 — Instalación y Dual Boot (`hpos-installer` + `hpos-install-disk`)
- **FR-09.1:** Soporte Dual Boot seguro preservando la partición EFI de Windows 11 o instalación en disco completo (Btrfs `zstd:1` + subvolúmenes `@`, `@home`, `@snapshots` + `swapfile` 4 GB).
- **FR-09.2:** Selector de zona horaria (`--timezone`, con validación contra `/usr/share/zoneinfo` y fallback a `UTC`).

### FR-10 — Diagnóstico y Mantenimiento Remoto
- **FR-10.1:** `hpos-doctor` audita VA-API `iHD`, `i915`, `zram`, batería, PC8/PC10 y `RTL8821CE`.
- **FR-10.2:** Paquetes `powertop` y `openssh` preinstalados en la ISO y el instalador para calibración real de vatios y depuración remota desde MacBook Air.

---

## 3. Requisitos no funcionales

| ID | Categoría | Criterio |
|---|---|---|
| **NFR-01** | **Memoria** | Escritorio base en reposo ≤ 350 MB RAM; herramientas auxiliares (`hpos-osd`) sin demonio residente. |
| **NFR-02** | **Energía** | Sin sondeos de alta frecuencia agresivos ni indexadores continuos; polling del Dock limitado a 2 s solo para estado de ventanas IPC local. |
| **NFR-03** | **Legibilidad / Contraste** | Cumplir alto contraste legible (≥ WCAG AA) en temas **Oscuro** y **Claro** en todas las superficies GTK4, Waybar, Dock, Spotlight y Ajustes. |
| **NFR-04** | **Testabilidad** | Lógica de sistema (`connectivity.py`, `theme.py`, `hpos_osd.py`, `hardware.py`, `hpos_powerd.py`, `hpos_appnapd.py`, `hpos_opt.py`) desacoplada de GTK4 con inyección de dependencias (`runner`, `sysfs_root`, `home`). `import gi` solo dentro de funciones UI. |
| **NFR-05** | **Integridad CI** | Finales de línea **LF** estrictos, `compileall` Python, `unittest` en verde, validación JSON, `bash -n`, regresión Hyprland `0.57+` y `luac -p` en build de ISO. |
| **NFR-06** | **Reproducibilidad** | Cero AUR; 100% de paquetes disponibles en `core` / `extra` de Arch Linux. |

| **FR-11** | **Monitor de Actividad** | `hpos-monitor` (`Super+Esc`): 4 tarjetas de métricas, tabla de procesos con *Forzar salida* y diagnóstico visual `hpOS Doctor`. |
| **FR-12** | **Launchpad & Notificaciones** | `hpos-launchpad` (`Super+A`): cuadrícula visual filtrable sin ruido XFCE. `hpos-notifications` (clic reloj): calendario, DND, widget sistema e historial `makoctl`. |
| **FR-13** | **Sistema visual macOS Sequoia** | Superficies sólidas opacas (cero texto fantasma tras ventanas), 8 iconos squircle SVG propios (`core/ui/icons/`), `hpos_ui.py`, 6 fondos de pantalla y 6 colores de énfasis. |

---

## 4. Matriz de completitud por subsistema

| Subsistema | Antes (`v1.2`) | Estado en `v1.3` |
|---|---|---|
| Hyprland `0.57+` Lua | Banner rojo (`misc.vfr`, `tap-to-click`), `.conf` obsoletos | Sin errores, atajos macOS (`Super+W/Tab/H`), `.conf` obsoletos eliminados |
| Terminal `foot` | Error `[colors]: invalid section name` | `[colors-dark]` válido |
| Waybar (`1366×768`) | Recortada a la derecha (`Bus...`, `Cont...`) | Compacta y holgada con todos los módulos visibles |
| Temas GTK4 Dark/Light | Fondo blanco en Spotlight, sidebar negro sobre oscuro | Contraste limpio + cambio real en vivo (`theme.py`) |
| Dock (`hpos-dock`) | Sin indicadores, solapaba ventanas | Zona exclusiva + punto indicador de app activa + *focus-or-launch* |
| Control Center | Sliders fijos `50`/`60`, `None W`, sin toggles | Grid `2×2` (Wi-Fi, BT, DND, Night Shift), sliders reales, tema en vivo |
| Ajustes — Red & BT | Solo 2 botones `RTL8821CE` | Escaneo/conexión Wi-Fi (`nmcli`) + dispositivos BT (`bluetoothctl`) + `RTL8821CE` |
| Ajustes — Trackpad | Solo 3 checkboxes | Checkboxes + deslizadores de sensibilidad y velocidad de scroll |
| Feedback OSD | Sin HUD visual al pulsar teclas físicas | `hpos-osd` ligero integrado con `mako` |
| Instalador (`hpos-install-disk`) | Zona horaria fija `UTC` | Selector `--timezone` en CLI y GUI |
| Paquetes diarios/diagnóstico | Sin `gammastep`, `powertop`, `openssh`, `imv`, `zathura` | Todos añadidos desde `core`/`extra` |
