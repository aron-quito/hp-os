# Optimización de Apps de Terceros e Integración con Antigravity

Pretender que cualquier aplicación externa instalada en Linux consuma poca batería y sea tan fluida como el sistema base sería ingenuo. Por eso **hpOS** implementa un modelo honesto y transparente de **3 niveles**:

---

## Nivel 1 — Optimización global del SO (automática)

Aplica a casi todas las aplicaciones modernas sin intervención manual:

- Variables de entorno Wayland y VA-API globales (`system/environment.d/10-hpos-wayland-vaapi.conf`):
  - `LIBVA_DRIVER_NAME=iHD`
  - `MOZ_ENABLE_WAYLAND=1`
  - `ELECTRON_OZONE_PLATFORM_HINT=auto`
  - `QT_QPA_PLATFORM=wayland;xcb`
  - `GDK_BACKEND=wayland,x11,*`
- **`hpos-appnapd`**: detecta ventanas en segundo plano que no reproducen audio ni son terminales/UI del sistema y reduce su cuota de CPU (`cgroups v2`) o las congela en modo `eco`/`balanced`.
- **`zram` + `MGLRU`**: comprime páginas frías en RAM para evitar swapping al NVMe en 4 GB de RAM.

---

## Nivel 2 — Perfiles curados, sintetizador `hpos-opt` y avisos

1. **10 perfiles curados incluidos** en `core/optimizer/profiles/`:
   - `firefox`, `chromium`, `brave`, `code`, `mpv`, `vlc`, `spotify`, `discord`, `libreoffice`, `obsidian`.
2. **Hook automático de `pacman`** (`system/pacman/hpos-app-hook.hook`):
   - Al instalar apps nuevas, ejecuta `hpos-opt scan-new --notify`.
   - Si la app no tiene perfil o requiere flags especiales (ej. Electron sin Ozone Wayland/VA-API, o Qt en XWayland), hpOS lanza una notificación discreta **una sola vez**.
3. **Observación en tiempo real (`hpos-appnapd`)**:
   - Cuando abres por primera vez una ventana bajo **XWayland** o sin perfil hpOS, te avisa con un único banner que esa app no cuenta con optimización nativa del SO.
4. **Sintetizador automático (`hpos-opt optimize <app>`)**:
   - Analiza el archivo `.desktop` y detecta el toolkit (`electron`, `chromium`, `qt`, `gtk`, `java`, `flatpak`, `native`).
   - Crea un override seguro en `~/.local/share/applications/<app>.desktop` y un perfil en `~/.config/hpos/app-profiles/<app>.json`, inyectando flags Wayland/VA-API y envolviendo el lanzamiento en `systemd-run --user --scope` para App Nap preciso.
   - Reversible en cualquier momento con `hpos-opt revert <app>`.

---

## Nivel 3 — Optimización asistida por Antigravity

Para apps complejas o propietarias (por ejemplo, clientes de chat, IDEs, suites de diseño o navegadores alternativos) donde los flags genéricos no bastan:

```bash
hpos-opt export-antigravity <app>
```

Este comando genera un paquete técnico en `~/.cache/hpos/antigravity-brief-<app>.md` (y su `.json` hermano) que contiene:
- Archivo `.desktop` original, binario y ruta.
- Toolkit detectado, banderas actuales y si corre bajo XWayland.
- Perfil de hardware objetivo (`HP 15-dw1xxx`: i3-10110U, Intel UHD Gen 9.5 sin AV1 HW, 4 GB RAM, 1366×768@60Hz).
- Esquema JSON exacto esperado por hpOS en `~/.config/hpos/app-profiles/<app>.json`.
- Prompt listo para pegar en **Antigravity** para que analice el comportamiento real de la app y genere un perfil a medida (flags, variables de entorno, reglas Hyprland, política App Nap y recomendaciones de configuración interna).

También puedes dispararlo con un clic desde **hpOS Settings → App Nap y Optimizador → Exportar para Antigravity**.
