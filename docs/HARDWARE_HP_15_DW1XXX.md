# Perfil de Hardware: HP Laptop 15-dw1xxx

Datos exactos capturados directamente desde Windows 11 en el dispositivo objetivo.

---

## 1. Identificación del sistema

| Campo | Valor |
|---|---|
| **Fabricante / Modelo** | HP — `HP Laptop 15-dw1xxx` |
| **Familia / Board** | `103C_5335KV HP Notebook` / Board `85F1` (v37.30) |
| **BIOS** | Insyde `F.68` (2024-10-13) |
| **Arquitectura** | x86_64 (UEFI) |

---

## 2. Inventario de subsistemas e IDs

| Subsistema | Dispositivo | Identificador PCI / ACPI / USB | Driver Linux | Notas de optimización hpOS |
|---|---|---|---|---|
| **CPU** | Intel Core i3-10110U (2c/4t, Comet Lake-U, 15W TDP) | x86_64 family 6 | `intel_pstate` (active) | HWP EPP dinámico, RAPL PL1/PL2 vía `hpos-powerd`, `thermald` silencioso |
| **GPU** | Intel UHD Graphics (Gen 9.5) | `PCI\VEN_8086&DEV_9B41&SUBSYS_85F1103C` | `i915` + `intel-media-driver` (`iHD`) | `enable_fbc=1`, `enable_psr=1`, `enable_dc=2`, `enable_guc=2`, `fastboot=1`. Sin HW decode AV1 |
| **Pantalla** | Panel integrado 1366×768 @ 60 Hz | eDP integrado | `i915` | Si algún panel eDP presenta parpadeo con PSR, usar toggle en *Ajustes → Pantalla* o `hpos-doctor --psr-toggle` |
| **RAM** | 4 GB DDR4-2667 (Micron `4ATF51264HZ-3G2J1`, 1×4 GB) | DIMM | Kernel MM + `zram` | `zstd`, `zram-size=ram`, `MGLRU`, `vm.swappiness=160` |
| **NVMe** | KIOXIA 256 GB (`KXG60ZNV256G`) | `NVME\KXG60ZNV256G` | `nvme` | APST activo (`nvme_core.default_ps_max_latency_us=10000`) + Btrfs `zstd:1` |
| **Wi-Fi** | Realtek RTL8821CE 802.11ac | `PCI\VEN_10EC&DEV_C821&SUBSYS_831A103C` | `rtw88_8821ce` | `disable_aspm=0`, `disable_lps_deep=0` por defecto. Incluye toggle **Modo Estabilidad** si algún router presenta cortes |
| **Bluetooth** | Realtek Bluetooth 4.2 | `USB\VID_0BDA&PID_B00A` | `btusb` | Autosuspensión USB controlada; audio BT con `pipewire` + `wireplumber` |
| **Ethernet** | Realtek PCIe GbE Family | `PCI\VEN_10EC&DEV_8168&SUBSYS_85F1103C` | `r8169` | Runtime PM `auto` + Wake-on-LAN (`wol d`) desactivado por udev y TLP |
| **Audio** | Realtek High Definition Audio (ALC236) | `INTELAUDIO\FUNC_01&VEN_10EC&DEV_0236&SUBSYS_103C85F1` | `snd_hda_intel` | `power_save=1`, `power_save_controller=Y`, PipeWire suspend tras 3 s de silencio |
| **Audio HDMI** | Intel Display Audio | `INTELAUDIO\FUNC_01&VEN_8086&DEV_280B` | `snd_hda_intel` | Comparte ahorro de energía con `snd_hda_intel` |
| **Trackpad** | ELAN0709 Precision Touchpad | `ACPI\ELAN0709` (I2C HID) | `i2c_hid_acpi` + `libinput` | Mantener wakeup seguro para evitar latencia al primer toque; gestos 1:1 en Wayland |
| **Radio Button** | HP Wireless Button | `ACPI\HPQ6001` | `hp_wmi` / `wireless-hotkey` | Teclas de avión y brillo integradas |
| **Cámara** | HP TrueVision HD Camera | `USB\VID_13D3&PID_56C9` | `uvcvideo` | Autosuspensión USB cuando no está en uso |
| **Batería** | `PABAS0241231` | `BAT0` (actual ~35.032 Wh) | ACPI battery | Monitoreo directo de `power_now` o `current_now × voltage_now` |
| **Suspensión** | ACPI S3 + Hibernate | Firmware Insyde F.68 | `systemd-sleep` | `mem_sleep_default=deep` (S0ix NO está soportado en este firmware) |

---

## 3. Riesgos conocidos y mitigaciones integradas

1. **Realtek RTL8821CE y ASPM/LPS profundo**: en algunos routers 2.4/5 GHz antiguos, `disable_aspm=0` puede causar desconexiones ocasionales. hpOS expone un interruptor inmediato en *Ajustes → Red y Bluetooth* (y `hpos-doctor --wifi-safe-mode`) que desactiva ASPM/LPS sin perder el resto del ahorro energético.
2. **Panel eDP + Intel PSR**: si se observa parpadeo sutil al estar quieto el escritorio, desactivar PSR desde *Ajustes → Pantalla* o `hpos-doctor --psr-toggle` (costo típico ~0.2–0.3 W).
3. **S3 real vs Modern Standby**: este HP **sí soporta S3 real** (`Modo de espera (S3)`), lo cual es excelente en Linux porque consume mucho menos que S0ix. No cambiar `mem_sleep_default=deep`.
4. **Watchdogs y telemetría de kernel**: `iTCO_wdt`, `pcspkr`, `nmi_watchdog` y `audit` se deshabilitan para reducir interrupciones periódicas que impiden entrar en PC10.
