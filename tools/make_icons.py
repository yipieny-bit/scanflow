"""Génère les icônes de l'application mobile (PWA) : 192, 512, maskable, apple-touch."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path("/home/user/scanflow/static/icons")
OUT.mkdir(parents=True, exist_ok=True)

SIZE = 1024


def gradient(size, c1=(59, 91, 255), c2=(124, 77, 255)):
    img = Image.new("RGB", (size, size), c1)
    top = Image.new("RGB", (size, size), c2)
    mask = Image.new("L", (size, size))
    px = mask.load()
    for y in range(size):
        value = int(255 * (y / max(size - 1, 1)) ** 1.15)
        for x in range(size):
            px[x, y] = value
    img.paste(top, (0, 0), mask)
    return img


def scanner_glyph(draw, size, color=(255, 255, 255, 255)):
    """Quatre crochets de scan + ligne de balayage + lignes de texte, sans chevauchement."""
    s = size / 1024.0
    w = int(80 * s)
    m = int(148 * s)
    arm = int(215 * s)
    r = int(54 * s)

    for x0, y0, x1, y1 in (
        (m, m, m + arm, m + w), (m, m, m + w, m + arm),
        (size - m - arm, m, size - m, m + w), (size - m - w, m, size - m, m + arm),
        (m, size - m - w, m + arm, size - m), (m, size - m - arm, m + w, size - m),
        (size - m - arm, size - m - w, size - m, size - m),
        (size - m - w, size - m - arm, size - m, size - m),
    ):
        draw.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=color)

    left = m + int(92 * s)
    right = size - m - int(92 * s)
    cy = size // 2

    # une ligne de texte au-dessus, une en dessous
    for y, ratio, alpha in ((cy - int(132 * s), 0.72, 240), (cy + int(132 * s), 0.48, 240)):
        draw.rounded_rectangle(
            [left, y - int(26 * s), left + int((right - left) * ratio), y + int(26 * s)],
            radius=int(26 * s), fill=(255, 255, 255, alpha))

    # ligne de balayage
    draw.rounded_rectangle([left, cy - w // 2, right, cy + w // 2], radius=r, fill=color)


base = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
grad = gradient(SIZE).convert("RGBA")
mask = Image.new("L", (SIZE, SIZE), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE, SIZE], radius=int(SIZE * 0.22), fill=255)
base.paste(grad, (0, 0), mask)

glyph = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
scanner_glyph(ImageDraw.Draw(glyph), SIZE)
base = Image.alpha_composite(base, glyph)

# versions "any"
for target in (192, 512):
    base.resize((target, target), Image.LANCZOS).save(OUT / f"icon-{target}.png")

# version "maskable" : fond plein + glyphe réduit (zone de sécurité)
maskable = gradient(SIZE).convert("RGBA")
inner = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
scanner_glyph(ImageDraw.Draw(inner), SIZE)
scale = 0.72
small = inner.resize((int(SIZE * scale), int(SIZE * scale)), Image.LANCZOS)
offset = (SIZE - small.width) // 2
maskable.alpha_composite(small, (offset, offset))
for target in (192, 512):
    maskable.resize((target, target), Image.LANCZOS).save(OUT / f"icon-maskable-{target}.png")

# apple-touch-icon : fond opaque, coins arrondis natifs gérés par iOS
apple = Image.new("RGB", (SIZE, SIZE), (59, 91, 255))
apple.paste(base.convert("RGB"), (0, 0), mask)
apple.resize((180, 180), Image.LANCZOS).save(OUT / "apple-touch-icon.png")

# favicon
base.resize((64, 64), Image.LANCZOS).save(OUT / "favicon.png")
print("icônes générées :", sorted(p.name for p in OUT.iterdir()))
