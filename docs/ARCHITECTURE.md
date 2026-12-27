# Arquitectura de hpOS v3.0 (Sequoia GNOME Edition)

hpOS adapta los principios de eficiencia energética, gestión dinámica de memoria y pulcritud UX de **macOS** sobre una base **Arch Linux + GNOME 51 Minimalista (Wayland) + GDM + Libadwaita**, con el **100 %** de las optimizaciones de kernel/batería/hardware hechas a medida para la **HP Laptop 15-dw1xxx**.

*(Nota: la configuración legacy de Hyprland permanece en `desktop/hypr/` como perfil experimental opcional, pero el entorno principal y la ISO v3.0 arrancan directamente en GNOME Wayland con cero indexadores `tracker`/`localsearch`.)*

---

## 1. Mapeo de subsistemas: macOS → hpOS

| Subsistema macOS | Equivalente en hpOS | Implementación técnica |
|---|---|---|
| **VM Memory Compressor** | `zram` (`zstd`) + `MGLRU` | Swap comprimido en RAM (`zram-size = ram`, prioridad 100), `vm.swappiness=160`, `vm.page-cluster=0` |
| **App Nap** | `hpos-appnapd` | Daemon en espacio de usuario que monitorea eventos de Hyprland y aplica `cgroups v2` (`cpu.weight=20`, `cpu.max`, `cgroup.freeze=1`) a ventanas en segundo plano sin audio |
| **Power Management / Low Power Mode** | `hpos-powerd` + `tlp` + `thermald` | Perfiles `eco` (PL1=7W/PL2=12W), `balanced` (PL1=10W/PL2=18W) y `performance` (PL1=15W/PL2=25W) con HWP EPP dinámico y ajustes en vivo de efectos visuales |
| **Safe Sleep** | `systemd` `suspend-then-hibernate` | S3 *Deep Sleep* inmediato con paso automático a hibernación tras 2 horas en batería |
| **APFS Snapshots** | Btrfs con `zstd:1` | Subvolúmenes `@`, `@home`, `@snapshots` para menos escrituras al NVMe y reversión rápida |
| **Spotlight (`Cmd+Space`)** | `hpos-spotlight` (`Super+Space`) | Daemon residente GTK4 + Layer Shell con arranque `<15 ms`, calculadora AST segura, conversor de unidades, búsqueda de archivos bajo demanda (`fd`/`plocate`) y badges de optimización |
| **Finder + Quick Look** | Thunar afinado + `hpos-quicklook` | Barra lateral limpia, acciones personalizadas, vista rápida de imágenes/texto/PDF/multimedia |
| **Menu Bar + Control Center** | Waybar (26 px) + `hpos-control-center` | Barra minimalista con consumo real en vatios (W), estado de Wi-Fi/BT/audio, brillo y selector de energía |
| **System Settings** | `hpos-settings` | Interfaz GTK4 de dos paneles para Batería, App Nap/Optimizador, Trackpad ELAN0709, Pantalla/Animaciones, Red (toggle RTL8821CE) y Acerca de esta HP |
| **Safari efficiency** | Firefox afinado para Intel Comet Lake | Wayland nativo, VA-API `iHD`, WebRender, AV1 desactivado (forzando H.264/VP9 por HW), descarga automática de pestañas en poca RAM |

---

## 2. Presupuesto energético estimado (`HP 15-dw1xxx`, batería ~35.03 Wh)

| Escenario | Windows 11 (referencia típica) | hpOS (objetivo de diseño) | Autonomía estimada en hpOS |
|---|---|---|---|
| **Reposo en escritorio (Wi-Fi on, brillo 40%)** | ~6.0–7.5 W | **~2.6–3.4 W** | **10–13 h** |
| **Ofimática / lectura / PDF / notas** | ~7.5–9.5 W | **~3.3–4.4 W** | **8–10.5 h** |
| **Navegación web ligera + música** | ~9.0–12.0 W | **~4.2–5.5 W** | **6.4–8.3 h** |
| **Video YouTube 720p/1080p (VA-API H.264/VP9)** | ~8.5–11.0 W | **~4.0–5.2 W** | **6.7–8.7 h** |
| **Suspensión S3 (tapa cerrada)** | ~0.35–0.6 W | **~0.20–0.35 W** | Días (y pasa a hibernación a las 2 h) |

Los dos multiplicadores más grandes en esta laptop concreta son:
1. Alcanzar estados de reposo profundos **PC8/PC10** en el i3-10110U eliminando demonios ruidosos, activando ASPM/Runtime PM y configurando `i915` (FBC/PSR/DC5-DC6).
2. Evitar decodificación por CPU de **AV1** y forzar **Wayland + VA-API** (`direct_scanout = 1`) en navegador y reproductores multimedia.

---

## 3. Filosofía de memoria (4 GB DDR4 sin topes artificiales)

Inspirado en macOS:
- La memoria libre sin usar es energía desaprovechada; hpOS **no** estrangula apps activas con límites rígidos de RAM.
- La base del escritorio (Hyprland + Waybar + Dock + Mako + `hpos-appnapd` + `hpos-spotlight`) se mantiene en **~280–350 MB**, dejando casi **3.6 GB** utilizables para aplicaciones.
- Con `zram` (`zstd`, 4 GB lógicos), la RAM efectiva típica en tareas de escritorio/navegación alcanza **~5.5–7.0 GB** sin tocar el NVMe.
- `MGLRU` mejora el criterio de qué páginas se comprimen o descartan, reduciendo micro-tirones al cambiar entre apps.
- `hpos-appnapd` reduce primero la prioridad de CPU y luego (si la app sigue invisible mucho tiempo y no reproduce audio) congela el grupo `cgroup` entero. Al volver a enfocarla, despierta en menos de 5 ms.

---

## 4. Decisiones UX para pantalla 1366×768 @ 60 Hz

- **Barra superior de 26 px**: limpia, legible y con mínimo coste vertical.
- **Dock con auto-ocultado inteligente**: ofrece los **742 px** restantes completos a las ventanas productivas.
- **Modo híbrido flotante + tiling (`Super+T`)**: la fluidez de ventanas flotantes estilo macOS con la eficiencia de mosaico opcional estilo Sequoia (`Super+Left/Right` y `dwindle`).
- **Animaciones a 60 Hz reales**: curvas Bézier inspiradas en muelles de Apple (180–240 ms). En modo `eco`, `blur` y `shadow` se apagan al instante para bajar vatios sin perder claridad.
- **Transparencia total en `journald` volátil**: los logs del sistema viven en RAM (máximo 32 MB) para eliminar escrituras innecesarias al SSD NVMe durante la sesión en batería.
