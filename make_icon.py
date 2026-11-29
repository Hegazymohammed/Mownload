"""Draws the Mownload icon (red rounded square, white play button, download arrow) -> assets/mownload.ico"""
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024  # draw big, then downscale for smooth edges
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# background: rounded square with a subtle vertical gradient
grad = Image.new("RGBA", (S, S))
gd = ImageDraw.Draw(grad)
top, bottom = (239, 71, 77), (186, 24, 27)
for y in range(S):
    t = y / S
    gd.line([(0, y), (S, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([40, 40, S - 40, S - 40], radius=220, fill=255)
img.paste(grad, (0, 0), mask)

# white play triangle (slightly above centre)
cx, cy = S // 2 + 30, 430
d.polygon([(cx - 170, cy - 200), (cx - 170, cy + 200), (cx + 200, cy)], fill=(255, 255, 255, 255))

# download arrow + tray at the bottom
w = (255, 255, 255, 255)
d.rounded_rectangle([S // 2 - 45, 640, S // 2 + 45, 790], radius=20, fill=w)          # shaft
d.polygon([(S // 2 - 130, 760), (S // 2 + 130, 760), (S // 2, 890)], fill=w)            # head
d.rounded_rectangle([250, 880, S - 250, 930], radius=25, fill=(255, 255, 255, 210))    # tray

out = Path(__file__).parent / "assets"
out.mkdir(exist_ok=True)
img.save(out / "mownload.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((256, 256), Image.LANCZOS).save(out / "mownload.png")
print("saved", out / "mownload.ico")
