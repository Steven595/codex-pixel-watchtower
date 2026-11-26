"""Build the pixel tower icon. Pillow is needed only to regenerate the assets."""

from pathlib import Path

from PIL import Image, ImageDraw


HERE = Path(__file__).resolve().parent


def make():
    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)

    # Square silhouette, stepped battlements, and a stone foundation.
    outline = "#101910"
    draw.rectangle((10, 7, 53, 23), fill=outline)
    draw.rectangle((16, 19, 47, 55), fill=outline)
    draw.rectangle((11, 55, 52, 60), fill=outline)
    draw.rectangle((10, 13, 53, 23), fill="#65715b")
    for left in (10, 27, 44):
        draw.rectangle((left, 5, left + 9, 15), fill=outline)
        draw.rectangle((left + 2, 7, left + 7, 15), fill="#a1ac8c")
        draw.line((left + 2, 7, left + 7, 7), fill="#e0e7bf")
    draw.rectangle((12, 15, 51, 19), fill="#899578")
    draw.rectangle((12, 20, 51, 22), fill="#4d5c40")
    draw.rectangle((18, 24, 45, 54), fill="#7b846f")
    draw.rectangle((18, 24, 21, 54), fill="#a5ae92")
    draw.rectangle((43, 24, 45, 54), fill="#515d49")

    # Mortar joints and individual stone faces remain legible at desktop sizes.
    for top in (25, 32, 39, 46, 53):
        draw.line((18, top, 45, top), fill="#4c5843")
        for left in ((28, 40) if top % 2 else (22, 35)):
            draw.line((left, top + 1, left, min(54, top + 6)), fill="#56624b")
    draw.rectangle((12, 23, 51, 25), fill="#15200e")
    draw.rectangle((12, 21, 51, 23), fill="#8cce4a")
    draw.rectangle((12, 21, 51, 21), fill="#c8ed87")
    draw.rectangle((14, 24, 17, 26), fill="#56912f")
    draw.rectangle((45, 24, 48, 27), fill="#56912f")
    draw.rectangle((19, 23, 22, 24), fill="#a9df65")

    # Codex's installed extension mark becomes the glowing tower window.
    draw.rectangle((21, 28, 42, 51), fill=outline)
    draw.rectangle((22, 29, 41, 50), fill="#283e25")
    source = Image.open(HERE / "codex-mark-source.png").convert("RGBA")
    # This installed asset has a solid black background, so use its luminance as the mask.
    silhouette = source.convert("L")
    silhouette = silhouette.crop(silhouette.getbbox()).resize((18, 18), Image.Resampling.LANCZOS)
    mask = silhouette.point(lambda value: 255 if value >= 100 else 0)
    mint = Image.new("RGBA", mask.size, "#d9ffb4")
    mint.putalpha(mask)
    image.alpha_composite(mint, (23, 31))
    draw = ImageDraw.Draw(image)
    draw.rectangle((13, 55, 50, 58), fill="#8c967d")
    draw.line((13, 55, 50, 55), fill="#b5bfa2")
    draw.rectangle((13, 59, 50, 59), fill="#3d4a32")

    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    frames = {size: image.resize((size, size), Image.Resampling.NEAREST) for size in sizes}
    frames[256].save(HERE / "watchtower.png")
    frames[256].save(HERE / "watchtower.ico", sizes=[(size, size) for size in sizes],
                     append_images=[frames[size] for size in sizes if size != 256])
    # Keep a large inspection preview with the exact same nearest-neighbor pixels.
    image.resize((512, 512), Image.Resampling.NEAREST).save(HERE / "watchtower-preview.png")


if __name__ == "__main__":
    make()
