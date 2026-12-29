"""Generate small gameplay VFX textures, ground telegraphs, HUD SVG icon sprite,
and resize/package PWA & shop upgrade icons for Komplek D (project_duri).

Outputs:
- public/assets/block1/tex/blob_shadow.png      (256x256 RGBA)
- public/assets/block1/tex/telegraph_ring.png   (512x512 RGBA, shape+color accessible!)
- public/assets/block1/tex/telegraph_lane.png   (512x512 RGBA, directional chevron lane)
- public/assets/block1/tex/coin_beacon.png      (256x256 RGBA, vertical amber pillar)
- public/assets/block1/tex/water_droplet.png    (128x128 RGBA)
- public/assets/block1/tex/sonic_ring.png       (256x256 RGBA)
- public/assets/block1/tex/dust_puff.png        (256x256 RGBA)
- app/assets/icons/hud-sprite.svg               (all PRD §15 HUD & modal icons)
- public/favicon.svg                            (clean vector brand icon)
- public/icons/icon-192.png, icon-512.png, icon-maskable-512.png, apple-touch-icon.png
- public/assets/block1/ui/upgrade_*.png         (6 shop upgrade cards, 256x256 PNG)
"""

from __future__ import annotations

import glob
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

sys.path.insert(0, str(Path(__file__).parent))
from gltf_builder import fbm_noise

REPO_ROOT = Path(__file__).resolve().parents[2]
TEX_DIR = REPO_ROOT / "public" / "assets" / "block1" / "tex"
UI_DIR = REPO_ROOT / "public" / "assets" / "block1" / "ui"
ICONS_DIR = REPO_ROOT / "public" / "icons"
HUD_ICON_DIR = REPO_ROOT / "app" / "assets" / "icons"
ARTIFACT_DIR = Path(r"C:\Users\alifa\.gemini\antigravity-cli\brain\ed2c6f61-0676-4951-8eea-a89ddfa86bd4")


def make_blob_shadow() -> None:
    S = 256
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = (xx - (S - 1) * 0.5) / (S * 0.5)
    dy = (yy - (S - 1) * 0.5) / (S * 0.5)
    r = np.sqrt(dx * dx + dy * dy)
    alpha = np.clip(1.0 - r, 0.0, 1.0) ** 1.85 * 0.68
    rgba = np.zeros((S, S, 4), dtype=np.uint8)
    rgba[..., 0] = 10
    rgba[..., 1] = 14
    rgba[..., 2] = 12
    rgba[..., 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(rgba, mode="RGBA").save(TEX_DIR / "blob_shadow.png", optimize=True)


def make_telegraph_ring() -> None:
    """High-contrast boss slam / shockwave ring combining shape (notches/dashes) + color (PRD §17)."""
    S = 512
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = S * 0.5, S * 0.5
    # Soft inner hazard wash
    d.ellipse((32, 32, S - 32, S - 32), fill=(239, 68, 68, 52))
    # Outer crisp danger ring
    d.ellipse((24, 24, S - 24, S - 24), outline=(255, 84, 66, 235), width=16)
    # Bright white-amber accessibility inner contour
    d.ellipse((46, 46, S - 46, S - 46), outline=(254, 215, 102, 220), width=6)
    # Radial tick chevrons for unmistakable non-color readability
    for i in range(12):
        ang = (i / 12.0) * math.tau
        r0, r1 = 186.0, 212.0
        x0, y0 = cx + math.cos(ang) * r0, cy + math.sin(ang) * r0
        x1, y1 = cx + math.cos(ang) * r1, cy + math.sin(ang) * r1
        d.line([(x0, y0), (x1, y1)], fill=(255, 242, 204, 235), width=7)
    # Dashed inner target ring
    for i in range(16):
        a0 = i * 22.5
        a1 = a0 + 12.0
        d.arc((118, 118, S - 118, S - 118), start=a0, end=a1, fill=(255, 150, 72, 185), width=6)
    # Center impact cross
    d.line([(cx - 24, cy), (cx + 24, cy)], fill=(255, 244, 214, 220), width=6)
    d.line([(cx, cy - 24), (cx, cy + 24)], fill=(255, 244, 214, 220), width=6)
    img.save(TEX_DIR / "telegraph_ring.png", optimize=True)


def make_telegraph_lane() -> None:
    """Directional hazard lane strip with bold chevrons for Trash Bin Toss & Double Hoop Dash."""
    S = 512
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Semi-transparent red hazard lane body
    d.rectangle((72, 16, S - 72, S - 16), fill=(239, 68, 68, 68))
    # Crisp side rails
    d.rectangle((64, 16, 84, S - 16), fill=(255, 118, 72, 235))
    d.rectangle((S - 84, 16, S - 64, S - 16), fill=(255, 118, 72, 235))
    # Bold forward chevrons pointing UP (-Z forward!)
    for y in (110, 220, 330, 440):
        pts = [(118, y + 36), (S * 0.5, y - 42), (S - 118, y + 36), (S - 118, y + 10), (S * 0.5, y - 68), (118, y + 10)]
        d.polygon(pts, fill=(255, 226, 128, 228))
    img.save(TEX_DIR / "telegraph_lane.png", optimize=True)


def make_coin_beacon() -> None:
    """Vertical amber beam gradient for dropped CoinDropCluster (slot 15)."""
    S = 256
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / (S - 1)
    cx = np.abs(xx - 0.5) * 2.0
    horiz = np.clip(1.0 - cx, 0.0, 1.0) ** 2.2
    vert = np.clip(1.0 - yy, 0.0, 1.0) ** 1.35 * np.clip(yy * 14.0, 0.0, 1.0)
    # Core bright white-gold streak + warm amber halo
    core = np.clip(1.0 - cx * 2.6, 0.0, 1.0) ** 2.0 * vert
    r = np.clip(250 + 5 * core, 0, 255)
    g = np.clip(165 + 78 * core, 0, 255)
    b = np.clip(28 + 160 * core, 0, 255)
    a = np.clip((horiz * 0.72 + core * 0.45) * vert * 255.0, 0, 255)
    rgba = np.stack([r, g, b, a], axis=-1).astype(np.uint8)
    # Flip Y so bottom of beacon is bright ground contact
    rgba = rgba[::-1]
    Image.fromarray(rgba, mode="RGBA").save(TEX_DIR / "coin_beacon.png", optimize=True)


def make_water_droplet() -> None:
    S = 128
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / (S - 1)
    dx = (xx - 0.5) * 2.0
    dy = (yy - 0.55) * 2.0
    r = np.sqrt(dx * dx + dy * dy)
    alpha = np.clip(1.0 - r * 1.15, 0.0, 1.0) ** 1.5
    spec = np.exp(-((dx + 0.22) ** 2 + (dy + 0.22) ** 2) / 0.06)
    rgba = np.stack([
        np.clip(72 + 183 * spec, 0, 255),
        np.clip(218 + 37 * spec, 0, 255),
        np.clip(248 + 7 * spec, 0, 255),
        np.clip(alpha * 235.0, 0, 255),
    ], axis=-1).astype(np.uint8)
    Image.fromarray(rgba, mode="RGBA").save(TEX_DIR / "water_droplet.png", optimize=True)


def make_sonic_ring() -> None:
    """Concentric teal-amber shock ring for Megaphone radial blast."""
    S = 256
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / (S - 1)
    dx = (xx - 0.5) * 2.0
    dy = (yy - 0.5) * 2.0
    r = np.sqrt(dx * dx + dy * dy)
    ring1 = np.exp(-((r - 0.80) ** 2) / (2 * 0.045 ** 2))
    ring2 = np.exp(-((r - 0.56) ** 2) / (2 * 0.030 ** 2)) * 0.65
    ring3 = np.exp(-((r - 0.34) ** 2) / (2 * 0.022 ** 2)) * 0.35
    a = np.clip(ring1 + ring2 + ring3, 0.0, 1.0)
    rgba = np.stack([
        np.clip(255 * ring1 + 92 * (ring2 + ring3), 0, 255),
        np.clip(236 * ring1 + 235 * (ring2 + ring3), 0, 255),
        np.clip(145 * ring1 + 215 * (ring2 + ring3), 0, 255),
        np.clip(a * 240.0, 0, 255),
    ], axis=-1).astype(np.uint8)
    Image.fromarray(rgba, mode="RGBA").save(TEX_DIR / "sonic_ring.png", optimize=True)


def make_dust_puff() -> None:
    S = 256
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / (S - 1)
    r = np.sqrt((xx - 0.5) ** 2 + (yy - 0.5) ** 2) * 2.0
    n = fbm_noise(S, S, seed=212, octaves=[(16.0, 0.55), (6.0, 0.30), (2.2, 0.15)])
    a = np.clip((1.0 - r * 1.06) + (n - 0.5) * 0.55, 0.0, 1.0) ** 1.4
    a = gaussian_filter(a, sigma=2.0)
    rgba = np.stack([
        np.clip(218 + 26 * n, 0, 255),
        np.clip(206 + 24 * n, 0, 255),
        np.clip(182 + 22 * n, 0, 255),
        np.clip(a * 215.0, 0, 255),
    ], axis=-1).astype(np.uint8)
    Image.fromarray(rgba, mode="RGBA").save(TEX_DIR / "dust_puff.png", optimize=True)


def write_hud_sprite() -> None:
    HUD_ICON_DIR.mkdir(parents=True, exist_ok=True)
    svg = """<svg xmlns="http://www.w3.org/2000/svg" style="display:none">
  <defs>
    <symbol id="icon-jump" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M12 19V5"/><path d="m6 11 6-6 6 6"/><path d="M5 20h14"/>
    </symbol>
    <symbol id="icon-ollie" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M5 14l14-4"/><circle cx="8" cy="17" r="1.8"/><circle cx="16" cy="14.5" r="1.8"/><path d="M12 3v5"/><path d="m9 6 3-3 3 3"/>
    </symbol>
    <symbol id="icon-skate" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M2 12c2.5 2 5 2 10 2s7.5 0 10-2"/><circle cx="7" cy="16.5" r="1.8"/><circle cx="17" cy="16.5" r="1.8"/>
    </symbol>
    <symbol id="icon-banana" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M4 13c3.5 5 10.5 6 15.5 1.5-2.5 0-5.5-1.5-7.5-4.5C10.5 7.5 10 5 10.5 3.5c-2.5 1-5 4.5-6.5 9.5Z"/>
      <path d="M10.5 3.5 12 2"/>
    </symbol>
    <symbol id="icon-blaster" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M3 10h14l2 2v3h-5l-1 5H9l1-5H3v-5Z"/><rect x="5" y="5" width="9" height="5" rx="2"/><path d="M21 12h1.5"/>
    </symbol>
    <symbol id="icon-megaphone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="m3 11 14-5v12L3 13v-2Z"/><path d="M6 13.5 7.5 20H11l-1-5.5"/><path d="M20 9.5c.8.8.8 4.2 0 5"/>
    </symbol>
    <symbol id="icon-interact" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M12 3a3 3 0 0 0-3 3v6H7.5a2 2 0 0 0-2 2v2a5 5 0 0 0 5 5h3a5 5 0 0 0 5-5v-5a2 2 0 0 0-2-2H15V6a3 3 0 0 0-3-3Z"/>
    </symbol>
    <symbol id="icon-shop" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M3 9l1.5-5h15L21 9"/><path d="M3 9a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0"/><path d="M5 12v8h14v-8"/>
    </symbol>
    <symbol id="icon-bell" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M6 8a6 6 0 0 1 12 0c0 6 3 7.5 3 7.5H3s3-1.5 3-7.5Z"/><path d="M10 19a2 2 0 0 0 4 0"/>
    </symbol>
    <symbol id="icon-vault" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M3 18h18"/><path d="M5 18v-4h5v4"/><path d="M7 10c2.5-4 6.5-4 10 0"/><path d="m15 6 2.5 4L13 11"/>
    </symbol>
    <symbol id="icon-pause" viewBox="0 0 24 24" fill="currentColor">
      <rect x="6" y="4.5" width="4.2" height="15" rx="1.4"/><rect x="13.8" y="4.5" width="4.2" height="15" rx="1.4"/>
    </symbol>
    <symbol id="icon-audio-on" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.8 5.8a9 9 0 0 1 0 12.4"/>
    </symbol>
    <symbol id="icon-audio-off" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="m22 9-6 6"/><path d="m16 9 6 6"/>
    </symbol>
    <symbol id="icon-chevron" viewBox="0 0 24 24" fill="currentColor">
      <path d="M12 3 4.5 18.5l7.5-3.6 7.5 3.6L12 3Z"/>
    </symbol>
    <symbol id="icon-coin" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1">
      <circle cx="12" cy="12" r="8.5"/><path d="M12 7.5l1.3 2.7 3 .4-2.2 2.1.5 3-2.6-1.4-2.6 1.4.5-3-2.2-2.1 3-.4L12 7.5Z" fill="currentColor"/>
    </symbol>
    <symbol id="icon-crate" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round">
      <rect x="3.5" y="5" width="17" height="14" rx="1.8"/><path d="M3.5 10h17"/><path d="M9 5v14"/><path d="M15 5v14"/>
    </symbol>
    <symbol id="icon-hp" viewBox="0 0 24 24" fill="currentColor">
      <path d="M12 20.5s-7.5-4.8-9.2-9.5C1.7 7.8 3.6 4.5 7 4.5c2 0 3.7 1.1 5 2.9 1.3-1.8 3-2.9 5-2.9 3.4 0 5.3 3.3 4.2 6.5-1.7 4.7-9.2 9.5-9.2 9.5Z"/>
    </symbol>
    <symbol id="icon-stamina" viewBox="0 0 24 24" fill="currentColor">
      <path d="M13.5 2 4.5 13h6l-1 9 10-12h-6l0-8Z"/>
    </symbol>
    <symbol id="icon-bounty" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>
    </symbol>
    <symbol id="icon-drone" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
      <rect x="9" y="9" width="6" height="6" rx="1.5"/><path d="M9 9 5.5 5.5M15 9l3.5-3.5M9 15l-3.5 3.5M15 15l3.5 3.5"/>
      <circle cx="4.5" cy="4.5" r="2"/><circle cx="19.5" cy="4.5" r="2"/><circle cx="4.5" cy="19.5" r="2"/><circle cx="19.5" cy="19.5" r="2"/>
    </symbol>
    <symbol id="icon-rotate" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <rect x="7" y="4" width="10" height="16" rx="2"/><path d="M17 11h3a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-6"/><path d="m4 9 2-2 2 2"/><path d="M6 7v5"/>
    </symbol>
  </defs>
</svg>
"""
    (HUD_ICON_DIR / "hud-sprite.svg").write_text(svg, encoding="utf-8")


def write_favicon_svg() -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="15" fill="#0d1210"/>
  <rect x="4" y="4" width="56" height="56" rx="12" fill="#184d32"/>
  <path d="M4 22L22 10h20l18 12v4H4z" fill="#0d9488" opacity="0.85"/>
  <circle cx="32" cy="34" r="16" fill="#f59e0b"/>
  <circle cx="32" cy="34" r="12" fill="#fbbf24"/>
  <path d="M32 24.5l2.6 5.4 6 .8-4.4 4.2 1 6-5.2-2.8-5.2 2.8 1-6-4.4-4.2 6-.8z" fill="#78350f"/>
</svg>
"""
    (REPO_ROOT / "public" / "favicon.svg").write_text(svg, encoding="utf-8")


def latest_artifact(prefix: str) -> Path | None:
    matches = sorted(ARTIFACT_DIR.glob(f"{prefix}_*.jpg")) + sorted(ARTIFACT_DIR.glob(f"{prefix}_*.png"))
    return matches[-1] if matches else None


def center_crop_resize(src: Path, dst: Path, size: int, pad_ratio: float = 0.0) -> None:
    im = Image.open(src).convert("RGB")
    w, h = im.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    im = im.crop((left, top, left + side, top + side))
    if pad_ratio > 0.0:
        canvas = Image.new("RGB", (size, size), (13, 18, 16))
        inner = int(round(size * (1.0 - 2.0 * pad_ratio)))
        im_r = im.resize((inner, inner), Image.Resampling.LANCZOS)
        off = (size - inner) // 2
        canvas.paste(im_r, (off, off))
        canvas.save(dst, format="PNG", optimize=True)
    else:
        im.resize((size, size), Image.Resampling.LANCZOS).save(dst, format="PNG", optimize=True)


def package_generated_icons() -> list[str]:
    packaged: list[str] = []
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    UI_DIR.mkdir(parents=True, exist_ok=True)

    app_icon = latest_artifact("komplek_d_app_icon")
    if app_icon:
        center_crop_resize(app_icon, ICONS_DIR / "icon-512.png", 512)
        center_crop_resize(app_icon, ICONS_DIR / "icon-192.png", 192)
        center_crop_resize(app_icon, ICONS_DIR / "apple-touch-icon.png", 180)
        # Maskable icon keeps central 80% safe zone (10% padding)
        center_crop_resize(app_icon, ICONS_DIR / "icon-maskable-512.png", 512, pad_ratio=0.10)
        packaged.append(f"PWA icons from {app_icon.name}")

    mapping = {
        "upgrade_skateboard.png": ["skateboard_icon", "worn_wooden_street_skateboard", "street_skateboard"],
        "upgrade_banana.png": ["banana_decoy_icon"],
        "upgrade_blaster.png": ["water_blaster_icon"],
        "upgrade_megaphone.png": ["megaphone_bullhorn_icon"],
        "upgrade_stamina.png": ["tropical_stamina_tonic_icon"],
        "upgrade_drone.png": ["scout_drone_icon"],
    }
    for out_name, prefixes in mapping.items():
        found = None
        for p in prefixes:
            found = latest_artifact(p)
            if found:
                break
        if found:
            center_crop_resize(found, UI_DIR / out_name, 256)
            packaged.append(f"{out_name} from {found.name}")
        else:
            packaged.append(f"MISSING {out_name}")
    return packaged


def main() -> None:
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    make_blob_shadow()
    make_telegraph_ring()
    make_telegraph_lane()
    make_coin_beacon()
    make_water_droplet()
    make_sonic_ring()
    make_dust_puff()
    write_hud_sprite()
    write_favicon_svg()
    packaged = package_generated_icons()
    for line in packaged:
        print(line)


if __name__ == "__main__":
    main()
