# hpOS

**hpOS** es un sistema operativo Linux basado en **Arch Linux minimalista**, diseñado y afinado específicamente para la **HP Laptop 15-dw1xxx**, con el objetivo de ofrecer:

- **Autonomía de batería máxima estilo macOS** (objetivo realista: **7–10+ horas** en uso ligero/ofimática/video con decodificación por hardware VA-API frente a ~3.5–4.5 horas en Windows 11, sobre una batería actual de ~35.03 Wh).
- **Fluidez y ligereza extremas** en **4 GB de RAM DDR4-2667** y pantalla **1366×768 @ 60 Hz**, con base en reposo de ~280–350 MB de RAM.
- **Filosofía de recursos de macOS**: no se limita artificialmente la RAM; en su lugar, se combina memoria comprimida (`zram` `zstd` + `MGLRU`) con **App Nap real mediante `cgroups v2`** para pausar o congelar apps en segundo plano cuando no las estás viendo.
- **Estética y experiencia macOS minimalista**: barra superior de 26 px, Dock flotante con auto-ocultado inteligente, **Spotlight (`Super+Space`)**, **Vista Rápida (`Quick Look`)** integrada en Finder (Thunar), **Centro de Control**, **Ajustes del sistema** nativos y **gestos multitáctiles 1:1** en el trackpad ELAN0709 I2C.
- **Optimización inteligente de apps de terceros** (perfiles curados, sintetizador automático `hpos-opt`, avisos no invasivos cuando una app no está optimizada y exportación para optimización asistida con **Antigravity**).

---

## Hardware objetivo exacto

| Componente | Especificación detectada (`HP Laptop 15-dw1xxx`) | Estrategia clave en hpOS |
|---|---|---|
| **CPU** | Intel Core i3-10110U (2c/4t, Comet Lake-U, 15W TDP) | `intel_pstate` HWP/EPP, RAPL PL1/PL2 dinámicos, `thermald`, PC8/PC10 (<0.8W en reposo) |
| **GPU** | Intel UHD Graphics (`8086:9B41`), 1366×768 @ 60 Hz | Driver `i915` puro, FBC, PSR, DC5/DC6, GuC/HuC, VA-API `iHD`, `direct_scanout` |
| **RAM** | 4 GB DDR4-2667 | `zram` (`zstd`, tamaño = RAM) + `MGLRU` + `vm.swappiness=160` |
| **Almacenamiento** | KIOXIA 256 GB NVMe (`KXG60ZNV256G`) | NVMe APST (`default_ps_max_latency_us=10000`) + Btrfs `zstd:1` |
| **Wi-Fi / BT** | Realtek RTL8821CE (`10EC:C821`) + BT 4.2 (`0BDA:B00A`) | `rtw88` ASPM/LPS + modo seguro alternable desde Ajustes |
| **Ethernet** | Realtek GbE (`10EC:8168`) | Runtime PM activo y Wake-on-LAN desactivado |
| **Audio** | Realtek ALC236 (`10EC:0236`) | `snd_hda_intel power_save=1` + PipeWire suspend en 3 s |
| **Trackpad** | ELAN0709 Precision Touchpad (I2C) | Gestos 1:1 en Wayland (`libinput`), scroll natural y tap-to-click |
| **Suspensión** | ACPI S3 Deep Sleep + Hibernate | *Safe Sleep* estilo MacBook (`suspend-then-hibernate` tras 2 h) |
| **Batería** | `PABAS0241231` (~35.03 Wh actuales) | Objetivo de consumo en reposo: ~2.8–3.6 W en pantalla media-baja |

---

## Arquitectura del repositorio

```text
c:\hp-os\
├── docs/                  # Arquitectura, perfil de hardware y flujo Antigravity
├── system/                # Kernel, modprobe, sysctl, udev, systemd, TLP, thermald, PipeWire, NM
├── core/
│   ├── hpos_common/       # Config, lectores sysfs (batería/RAPL/PC10/zram) y cliente Hyprland
│   ├── daemons/           # hpos-powerd (perfiles Eco/Balanced/Perf) y hpos-appnapd (App Nap)
│   ├── optimizer/         # Motor hpos-opt + 10 perfiles curados (Firefox, VS Code, MPV, etc.)
│   ├── tools/             # hpos-doctor (auditoría de energía y hardware HP 15-dw1xxx)
│   └── ui/                # Apps GTK4 nativas: Spotlight, Settings, Control Center, Quick Look
├── desktop/               # Hyprland (60Hz + gestos), Waybar, Dock, Mako, Thunar, Foot, Firefox
├── installer/             # Lista de paquetes oficiales Arch + instaladores idempotentes
├── iso/                   # Perfil archiso bootable + instalador seguro a disco (hpos-install-disk)
├── tests/                 # Suite de pruebas unitarias (stdlib unittest)
└── .github/workflows/     # CI de validación + compilación en la nube de hpOS-x86_64.iso
```

---

## Formas de instalar o probar hpOS

### Opción A: Compilar `hpOS-x86_64.iso` en GitHub Actions (recomendado)
Al hacer *push* de este repositorio a GitHub, puedes ejecutar el workflow **Build hpOS ISO** (`workflow_dispatch` o al crear un tag `v*`). Así la ISO se compila en la nube sin agotar los 4 GB de RAM de la laptop.
1. Descarga el artefacto `hpOS-x86_64.iso` (y su `.sha256`).
2. Grábalo en un USB con Ventoy o Rufus (modo DD/GPT).
3. Arranca en la HP 15-dw1xxx (UEFI) y ejecuta en la terminal:
   ```bash
   sudo hpos-install-disk
   ```

### Opción B: Instalar sobre Arch Linux minimalista ya instalado
```bash
git clone https://github.com/aron-quito/hp-os.git
cd hp-os
sudo ./installer/install-hpos.sh --user "$USER"
```

---

## Herramientas principales

| Comando | Descripción |
|---|---|
| `hpos-doctor` | Audita `i915`, VA-API, HWP EPP, RAPL, PC8/PC10, batería (W), `zram`, NVMe APST, Wi-Fi, WoL y S3 |
| `hpos-power --status` | Consulta el modo actual (`eco` / `balanced` / `performance`), vatios y autonomía estimada |
| `hpos-opt scan` | Analiza apps instaladas y clasifica su estado (`optimized` / `optimizable` / `unoptimized`) |
| `hpos-opt optimize <app>` | Genera perfil y lanzador optimizado (Wayland/VA-API + slice App Nap) |
| `hpos-opt export-antigravity <app>` | Crea un informe técnico + esquema JSON para optimización profunda con Antigravity |
| `hpos-spotlight` | Lanza o alterna Spotlight (`Super+Space`) |
| `hpos-settings` | Abre los Ajustes de hpOS (`Super+,`) |
| `hpos-control-center` | Abre el Centro de Control rápido |
| `hpos-quicklook <archivo>` | Vista rápida instantánea desde Thunar/Finder |

---

## Decisiones críticas de diseño (Linux + macOS)

1. **Sin demonio de indexación continua**: en lugar de un proceso `mds`/`baloo` despertando el NVMe y la CPU, Spotlight usa búsqueda instantánea bajo demanda con `fd`/`plocate`.
2. **Wayland nativo + AV1 desactivado en Firefox**: el i3-10110U (Comet Lake-U) **no** decodifica AV1 por hardware; desactivarlo fuerza H.264/VP9 por VA-API Intel y ahorra **3–5 W** al ver YouTube.
3. **Tecla `Super` como `Cmd` sin romper la terminal**: los atajos de sistema usan `Super` (`Super+Space`, `Super+Q`, `Super+E`, `Super+,`), preservando `Ctrl+C`/`Ctrl+Z` intactos en `foot` y editores.
4. **Honestidad sobre apps de terceros**: hpOS nunca finge que cualquier binario funciona igual de bien; cuando detecta una app sin perfil o corriendo bajo XWayland, avisa una sola vez y ofrece optimizarla o exportarla para Antigravity.

Consulta [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) (resumen completo de decisiones, hardware, historial `v1.0`–`v1.2` y traspaso a MacBook Air), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/HARDWARE_HP_15_DW1XXX.md](docs/HARDWARE_HP_15_DW1XXX.md) y [docs/ANTIGRAVITY_OPTIMIZATION.md](docs/ANTIGRAVITY_OPTIMIZATION.md) para todos los detalles técnicos.
