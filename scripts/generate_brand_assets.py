"""Idempotent VaaniSetu brand asset, favicon, PWA, OG card, Android & iOS icon generator."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parents[1]
APP_DIR = ROOT_DIR / "app_mobile_web"
BRAND_DIR = APP_DIR / "assets" / "branding"
WEB_DIR = APP_DIR / "web"
WEB_ICONS_DIR = WEB_DIR / "icons"
ANDROID_RES_DIR = APP_DIR / "android" / "app" / "src" / "main" / "res"
IOS_APPICON_DIR = APP_DIR / "ios" / "Runner" / "Assets.xcassets" / "AppIcon.appiconset"

LIGHT_SRC = BRAND_DIR / "vaanisetu_logo_light.png"
DARK_SRC = BRAND_DIR / "vaanisetu_logo_dark.png"

NAVY_BG = (20, 36, 75)      # #14244B Peacock Indigo
DARK_BG = (11, 16, 32)      # #0B1020 Midnight Navy
LIGHT_SURFACE = (255, 255, 255)
SANDSTONE_BG = (250, 248, 245)  # #FAF8F5

ANDROID_MIPMAPS: dict[str, int] = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}

# (filename, pixel_size, idiom, size_pt, scale)
IOS_ICON_SPECS: list[tuple[str, int, str, str, str]] = [
    ("Icon-App-20x20@1x.png", 20, "ipad", "20x20", "1x"),
    ("Icon-App-20x20@2x.png", 40, "iphone", "20x20", "2x"),
    ("Icon-App-20x20@3x.png", 60, "iphone", "20x20", "3x"),
    ("Icon-App-29x29@1x.png", 29, "ipad", "29x29", "1x"),
    ("Icon-App-29x29@2x.png", 58, "iphone", "29x29", "2x"),
    ("Icon-App-29x29@3x.png", 87, "iphone", "29x29", "3x"),
    ("Icon-App-40x40@1x.png", 40, "ipad", "40x40", "1x"),
    ("Icon-App-40x40@2x.png", 80, "iphone", "40x40", "2x"),
    ("Icon-App-40x40@3x.png", 120, "iphone", "40x40", "3x"),
    ("Icon-App-60x60@2x.png", 120, "iphone", "60x60", "2x"),
    ("Icon-App-60x60@3x.png", 180, "iphone", "60x60", "3x"),
    ("Icon-App-76x76@1x.png", 76, "ipad", "76x76", "1x"),
    ("Icon-App-76x76@2x.png", 152, "ipad", "76x76", "2x"),
    ("Icon-App-83.5x83.5@2x.png", 167, "ipad", "83.5x83.5", "2x"),
    ("Icon-App-1024x1024@1x.png", 1024, "ios-marketing", "1024x1024", "1x"),
]


def _detect_horizontal_bands(
    mask: np.ndarray, min_row_pixels: int = 8
) -> list[tuple[int, int, int, int]]:
    row_counts = mask.sum(axis=1)
    bands: list[tuple[int, int, int, int]] = []
    in_band = False
    y_start = 0
    for y, cnt in enumerate(row_counts):
        if not in_band and cnt > min_row_pixels:
            in_band = True
            y_start = y
        elif in_band and cnt <= min_row_pixels:
            in_band = False
            xs = np.where(mask[y_start:y].sum(axis=0) > 0)[0]
            if xs.size:
                bands.append((int(xs[0]), y_start, int(xs[-1]) + 1, y))
    if in_band:
        xs = np.where(mask[y_start:].sum(axis=0) > 0)[0]
        if xs.size:
            bands.append((int(xs[0]), y_start, int(xs[-1]) + 1, len(row_counts)))
    return bands


def _clean_dark_source(img: Image.Image) -> Image.Image:
    """Clean dark PNG canvas and scrub any bottom-right corner artifact."""
    rgb = img.convert("RGB")
    arr = np.array(rgb)
    h, w, _ = arr.shape
    # Scrub far bottom-right corner artifact region cleanly to pure canvas dark
    arr[max(0, h - 140) : h, max(0, w - 140) : w] = (3, 5, 8)
    return Image.fromarray(arr, mode="RGB")


def _crop_and_fit_square(
    fg_img: Image.Image,
    target_size: int,
    bg_color: tuple[int, int, int],
    fill_ratio: float = 0.78,
    transparent_dark_halo: bool = False,
    transparent_light_halo: bool = False,
) -> Image.Image:
    canvas = Image.new("RGBA", (target_size, target_size), (*bg_color, 255))
    if transparent_dark_halo:
        arr = np.array(fg_img.convert("RGB"), dtype=np.float32)
        luma = arr.max(axis=-1)
        alpha = np.clip((luma - 12.0) * 3.2, 0.0, 255.0).astype(np.uint8)
        rgba_arr = np.dstack([arr.astype(np.uint8), alpha])
        src = Image.fromarray(rgba_arr, mode="RGBA")
    elif transparent_light_halo:
        arr = np.array(fg_img.convert("RGB"), dtype=np.float32)
        min_rgb = arr.min(axis=-1)
        alpha = np.clip((250.0 - min_rgb) * 7.0, 0.0, 255.0).astype(np.uint8)
        rgba_arr = np.dstack([arr.astype(np.uint8), alpha])
        src = Image.fromarray(rgba_arr, mode="RGBA")
    else:
        src = fg_img.convert("RGBA")

    max_dim = max(1, int(round(target_size * fill_ratio)))
    scale = min(max_dim / src.width, max_dim / src.height)
    new_w = max(1, int(round(src.width * scale)))
    new_h = max(1, int(round(src.height * scale)))
    resized = src.resize((new_w, new_h), Image.Resampling.LANCZOS)
    x_off = (target_size - new_w) // 2
    y_off = (target_size - new_h) // 2
    canvas.alpha_composite(resized, (x_off, y_off))
    return canvas


def _fit_lockup_card(
    src_img: Image.Image,
    crop_box: tuple[int, int, int, int],
    target_size: tuple[int, int],
    bg_color: tuple[int, int, int],
    transparent_dark_halo: bool = False,
) -> Image.Image:
    cropped = src_img.crop(crop_box)
    tw, th = target_size
    canvas = Image.new("RGBA", (tw, th), (*bg_color, 255))
    if transparent_dark_halo:
        arr = np.array(cropped.convert("RGB"), dtype=np.float32)
        luma = arr.max(axis=-1)
        alpha = np.clip((luma - 10.0) * 3.4, 0.0, 255.0).astype(np.uint8)
        fg = Image.fromarray(np.dstack([arr.astype(np.uint8), alpha]), mode="RGBA")
    else:
        fg = cropped.convert("RGBA")

    inner_w = int(tw * 0.90)
    inner_h = int(th * 0.88)
    scale = min(inner_w / fg.width, inner_h / fg.height)
    nw = max(1, int(round(fg.width * scale)))
    nh = max(1, int(round(fg.height * scale)))
    resized = fg.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.alpha_composite(resized, ((tw - nw) // 2, (th - nh) // 2))
    return canvas


def _load_sans_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _generate_og_image(
    dark_clean: Image.Image, lockup_box: tuple[int, int, int, int]
) -> Image.Image:
    width, height = 1200, 630
    arr = np.zeros((height, width, 4), dtype=np.uint8)
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(round(11 + (20 - 11) * t))
        g = int(round(16 + (36 - 16) * t))
        b = int(round(32 + (75 - 32) * t))
        arr[y, :] = (r, g, b, 255)
    canvas = Image.fromarray(arr, mode="RGBA")

    # Subtle ambient saffron & teal accents
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (44, 44, width - 44, height - 44),
        radius=28,
        outline=(255, 255, 255, 36),
        width=2,
    )
    draw.rounded_rectangle((76, 86, 84, 544), radius=4, fill=(242, 100, 25, 255))

    # Composite luminous official dark lockup (with crisp Devanagari "वाणीसेतु वाणीसेतुः")
    lockup = dark_clean.crop(lockup_box)
    l_arr = np.array(lockup.convert("RGB"), dtype=np.float32)
    alpha = np.clip((l_arr.max(axis=-1) - 10.0) * 3.4, 0.0, 255.0).astype(np.uint8)
    lockup_rgba = Image.fromarray(np.dstack([l_arr.astype(np.uint8), alpha]), mode="RGBA")
    target_lw = 400
    scale = target_lw / lockup_rgba.width
    lw = target_lw
    lh = max(1, int(round(lockup_rgba.height * scale)))
    lockup_resized = lockup_rgba.resize((lw, lh), Image.Resampling.LANCZOS)
    canvas.alpha_composite(lockup_resized, (112, (height - lh) // 2))

    # Right-side executive value headline & highlights cleanly bounded inside card frame
    font_h1 = _load_sans_font(36, bold=True)
    font_sub = _load_sans_font(22, bold=False)
    font_pill = _load_sans_font(18, bold=True)
    font_meta = _load_sans_font(19, bold=False)

    rx = 560
    draw.text((rx, 140), "Speak Any Indian Language.", font=font_h1, fill=(255, 255, 255, 255))
    draw.text((rx, 192), "Hear Your Own Voice.", font=font_h1, fill=(255, 138, 61, 255))
    draw.text(
        (rx, 264),
        "Real-time voice translation across all 22 scheduled",
        font=font_sub,
        fill=(226, 232, 240, 255),
    )
    draw.text(
        (rx, 298),
        "Indian languages + English. Online & Offline.",
        font=font_sub,
        fill=(226, 232, 240, 255),
    )

    badges = [
        ("Zero-Friction · No Login", (242, 100, 25, 255)),
        ("17 Offline Packs Ready", (14, 159, 110, 255)),
    ]
    bx = rx
    by = 374
    for text, color in badges:
        tb = draw.textbbox((0, 0), text, font=font_pill)
        tw = tb[2] - tb[0]
        pill_w = tw + 36
        draw.rounded_rectangle((bx, by, bx + pill_w, by + 44), radius=22, fill=color)
        draw.text((bx + 18, by + 10), text, font=font_pill, fill=(255, 255, 255, 255))
        bx += pill_w + 14

    draw.text(
        (rx, 474),
        "Quantum Mind Network  ·  vaanisetu.pages.dev",
        font=font_meta,
        fill=(147, 180, 255, 255),
    )
    return canvas.convert("RGB")


def generate_all_assets() -> dict[str, str]:
    """Generate theme lockups, marks, Web/PWA icons, OG card, and Android/iOS launcher icons."""
    if not LIGHT_SRC.is_file() or not DARK_SRC.is_file():
        raise FileNotFoundError(
            f"Missing official VaaniSetu logos under {BRAND_DIR}"
        )

    light_src = Image.open(LIGHT_SRC).convert("RGB")
    dark_clean = _clean_dark_source(Image.open(DARK_SRC))

    light_arr = np.array(light_src)
    light_bands = _detect_horizontal_bands((light_arr < 245).any(axis=-1))
    dark_arr = np.array(dark_clean)
    dark_bands = _detect_horizontal_bands((dark_arr > 20).any(axis=-1))

    if len(light_bands) < 3 or len(dark_bands) < 3:
        raise RuntimeError(
            f"Unexpected logo geometry bands: light={len(light_bands)}, dark={len(dark_bands)}"
        )

    # First band = arched bridge emblem + soundwaves only (clean crop, no small tagline text)
    light_emblem = light_src.crop(light_bands[0])
    dark_emblem = dark_clean.crop(dark_bands[0])

    light_full_box = (
        max(0, min(b[0] for b in light_bands) - 24),
        max(0, light_bands[0][1] - 24),
        min(light_src.width, max(b[2] for b in light_bands) + 24),
        min(light_src.height, light_bands[-1][3] + 24),
    )
    dark_full_box = (
        max(0, min(b[0] for b in dark_bands) - 24),
        max(0, dark_bands[0][1] - 24),
        min(dark_clean.width, max(b[2] for b in dark_bands) + 24),
        min(dark_clean.height, dark_bands[-1][3] + 24),
    )

    outputs: dict[str, str] = {}

    # 1. UI Lockups & Icon-Only Marks
    lockup_light = _fit_lockup_card(light_src, light_full_box, (1024, 820), LIGHT_SURFACE)
    lockup_dark = _fit_lockup_card(
        dark_clean, dark_full_box, (1024, 820), DARK_BG, transparent_dark_halo=True
    )
    mark_light = _crop_and_fit_square(
        light_emblem, 512, SANDSTONE_BG, fill_ratio=0.80, transparent_light_halo=True
    )
    mark_dark = _crop_and_fit_square(
        dark_emblem, 512, NAVY_BG, fill_ratio=0.80, transparent_dark_halo=True
    )

    for path, im in [
        (BRAND_DIR / "vaanisetu_lockup_light.png", lockup_light),
        (BRAND_DIR / "vaanisetu_lockup_dark.png", lockup_dark),
        (BRAND_DIR / "vaanisetu_mark_light.png", mark_light),
        (BRAND_DIR / "vaanisetu_mark_dark.png", mark_dark),
    ]:
        im.save(path, format="PNG", optimize=True)
        outputs[str(path.relative_to(ROOT_DIR))] = f"{im.size[0]}x{im.size[1]}"

    # 2. Web Favicon, PWA Icons (standard + 20% maskable safe-zone), and 1200x630 OG card
    WEB_ICONS_DIR.mkdir(parents=True, exist_ok=True)
    web_standard = _crop_and_fit_square(
        dark_emblem, 512, NAVY_BG, fill_ratio=0.80, transparent_dark_halo=True
    )
    web_maskable = _crop_and_fit_square(
        dark_emblem, 512, NAVY_BG, fill_ratio=0.60, transparent_dark_halo=True
    )
    favicon = web_standard.resize((64, 64), Image.Resampling.LANCZOS)
    favicon_ico_src = _crop_and_fit_square(
        light_emblem, 256, SANDSTONE_BG, fill_ratio=0.80, transparent_light_halo=True
    )
    favicon_ico_src.save(
        WEB_DIR / "favicon.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48)],
    )
    outputs[str((WEB_DIR / "favicon.ico").relative_to(ROOT_DIR))] = "16x16,32x32,48x48"
    icon_192 = web_standard.resize((192, 192), Image.Resampling.LANCZOS)
    icon_maskable_192 = web_maskable.resize((192, 192), Image.Resampling.LANCZOS)
    og_img = _generate_og_image(dark_clean, dark_full_box)

    for path, im in [
        (WEB_DIR / "favicon.png", favicon),
        (WEB_ICONS_DIR / "Icon-192.png", icon_192),
        (WEB_ICONS_DIR / "Icon-512.png", web_standard),
        (WEB_ICONS_DIR / "Icon-maskable-192.png", icon_maskable_192),
        (WEB_ICONS_DIR / "Icon-maskable-512.png", web_maskable),
        (WEB_DIR / "og-image.png", og_img),
    ]:
        im.save(path, format="PNG", optimize=True)
        outputs[str(path.relative_to(ROOT_DIR))] = f"{im.size[0]}x{im.size[1]}"

    # 3. Android Mipmap Launcher Icons
    for folder, px in ANDROID_MIPMAPS.items():
        out_dir = ANDROID_RES_DIR / folder
        out_dir.mkdir(parents=True, exist_ok=True)
        resized = web_standard.resize((px, px), Image.Resampling.LANCZOS)
        out_path = out_dir / "ic_launcher.png"
        resized.save(out_path, format="PNG", optimize=True)
        outputs[str(out_path.relative_to(ROOT_DIR))] = f"{px}x{px}"

    # 4. iOS AppIcon.appiconset (strict RGB without alpha per App Store Connect rules)
    IOS_APPICON_DIR.mkdir(parents=True, exist_ok=True)
    ios_base = _crop_and_fit_square(
        dark_emblem, 1024, NAVY_BG, fill_ratio=0.76, transparent_dark_halo=True
    ).convert("RGB")
    contents_images = []
    for filename, px, idiom, size_pt, scale in IOS_ICON_SPECS:
        icon_im = ios_base.resize((px, px), Image.Resampling.LANCZOS)
        out_path = IOS_APPICON_DIR / filename
        icon_im.save(out_path, format="PNG", optimize=True)
        outputs[str(out_path.relative_to(ROOT_DIR))] = f"{px}x{px}"
        contents_images.append(
            {
                "filename": filename,
                "idiom": idiom,
                "scale": scale,
                "size": size_pt,
            }
        )
    (IOS_APPICON_DIR / "Contents.json").write_text(
        json.dumps(
            {
                "images": contents_images,
                "info": {"author": "vaanisetu-brand-generator", "version": 1},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return outputs


def main() -> None:
    generated = generate_all_assets()
    print(f"Generated {len(generated)} brand assets:")
    for rel, dim in sorted(generated.items()):
        print(f"  {rel}: {dim}")


if __name__ == "__main__":
    main()
