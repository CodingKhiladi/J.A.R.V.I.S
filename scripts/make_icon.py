"""Draw the Jarvis app icon (assets/jarvis.png, 1024 px) with numpy only."""

import os
import struct
import sys
import zlib

import numpy as np

N = 1024
y, x = np.mgrid[0:N, 0:N].astype(np.float32)
cx = cy = N / 2
u, v = (x - cx) / (N / 2), (y - cy) / (N / 2)  # -1..1
r = np.hypot(u, v)

# macOS-style rounded square ("squircle") with a margin
m = 0.80
sq = (np.abs(u / m) ** 5 + np.abs(v / m) ** 5) ** (1 / 5)
mask = np.clip((1 - sq) * N / 4, 0, 1)

bg = np.zeros((N, N, 3), np.float32)
bg += np.array([10, 9, 8], np.float32) / 255
bg += (np.clip(1 - r / 0.75, 0, 1) ** 2)[..., None] * np.array([60, 32, 10], np.float32) / 255

amber = np.array([255, 172, 92], np.float32) / 255
glow = np.zeros((N, N), np.float32)


def ring(rx, ry, angle, width, strength):
    c, s = np.cos(angle), np.sin(angle)
    a = (u * c + v * s) / rx
    b = (-u * s + v * c) / ry
    d = np.abs(np.hypot(a, b) - 1) * min(rx, ry)
    return strength * np.exp(-(d / width) ** 2) + strength * 0.25 * np.exp(-(d / (width * 6)) ** 2)


glow += ring(0.52, 0.52, 0, 0.006, 0.9)          # shell
glow += ring(0.58, 0.16, -0.35, 0.007, 1.1)      # tilted ring A
glow += ring(0.58, 0.20, 0.55, 0.006, 0.9)       # tilted ring B
glow += ring(0.30, 0.30, 0, 0.004, 0.6)          # inner orbit
# brackets: arcs of the outer circle
ang = np.arctan2(v, u)
arc = ((np.abs(np.sin(ang)) < 0.55)).astype(np.float32)
glow += ring(0.66, 0.66, 0, 0.005, 0.8) * arc
# core
glow += 1.4 * np.exp(-(r / 0.10) ** 2) + 0.5 * np.exp(-(r / 0.22) ** 2)

img = bg + glow[..., None] * amber
img += (np.exp(-(r / 0.06) ** 2) * 0.8)[..., None]  # white-hot centre
img = 1 - np.exp(-img * 1.4)  # soft tone mapping
rgba = np.dstack([np.clip(img, 0, 1), mask]) * 255
rgba = rgba.astype(np.uint8)


def png(path, data):
    h, w = data.shape[:2]
    raw = b"".join(b"\x00" + data[i].tobytes() for i in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "assets", "jarvis.png")
png(out, rgba)
print("wrote", os.path.abspath(out))
