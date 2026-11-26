# -*- coding: utf-8 -*-
"""生成 IcomRemote 图标（.ico 多尺寸）。"""
from PIL import Image, ImageDraw
import math, os

def draw(size):
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(s * 0.22)
    # 深色圆角底
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=r, fill=(22, 27, 38, 255),
                        outline=(53, 208, 186, 255), width=max(2, int(s * 0.03)))
    cx, cy = s / 2, s * 0.62
    # 天线塔
    d.line([(cx, cy), (cx, s * 0.30)], fill=(230, 235, 245, 255), width=max(3, int(s * 0.05)))
    d.ellipse([cx - s * 0.045, s * 0.26 - s * 0.045, cx + s * 0.045, s * 0.26 + s * 0.045],
              fill=(255, 138, 61, 255))
    # 信号弧
    for i, rad in enumerate((0.20, 0.30, 0.40)):
        col = (53, 208, 186, 255) if i < 2 else (53, 208, 186, 170)
        w = max(2, int(s * 0.035))
        bbox = [cx - s * rad, cy - s * rad, cx + s * rad, cy + s * rad]
        d.arc(bbox, start=205, end=335, fill=col, width=w)
    # 底座
    d.rounded_rectangle([cx - s * 0.16, cy - s * 0.01, cx + s * 0.16, cy + s * 0.06],
                        radius=int(s * 0.02), fill=(230, 235, 245, 255))
    return img.resize((size, size), Image.LANCZOS)

sizes = [16, 24, 32, 48, 64, 128, 256]
imgs = [draw(x) for x in sizes]
out = r"E:\逆向rs\IcomRemote\installer\icomremote.ico"
imgs[-1].save(out, format="ICO", sizes=[(x, x) for x in sizes])
print("icon:", out, os.path.getsize(out))
png = r"E:\逆向rs\IcomRemote\docs\screens\icon.png"
imgs[-1].save(png)
print("png:", png)
