"""Colour-vision check for the council stance colours and presence colours.

Simulates protanopia, deuteranopia and tritanopia with the Machado et al. (2009)
severity-1.0 matrices, then measures CIE76 delta-E between pairs that must be
told apart. Values come from frontend/src/index.css. Read-only; prints a table to stdout.
"""

import math

MACHADO = {
    "protanopia": [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    "deuteranopia": [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
    "tritanopia": [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]],
}


def srgb_to_lin(c):
    c = c / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb(c):
    c = max(0.0, min(1.0, c))
    v = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055
    return round(v * 255)


def parse(h):
    h = h.lstrip("#")
    return [int(h[i : i + 2], 16) for i in (0, 2, 4)]


def simulate(hex_colour, matrix):
    rgb = [srgb_to_lin(c) for c in parse(hex_colour)]
    out = [sum(matrix[i][j] * rgb[j] for j in range(3)) for i in range(3)]
    return [lin_to_srgb(c) for c in out]


def to_lab(rgb):
    r, g, b = (srgb_to_lin(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 1.0
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def delta_e(a, b):
    return math.dist(to_lab(a), to_lab(b))


# Pairs that must be told apart. Each is (label, theme, colour A, colour B).
PAIRS = [
    ("concern vs clear node", "dark", "#f5a524", "#22c55e"),
    ("concern vs clear node", "light", "#9a7010", "#0f8b5f"),
    ("concern vs not-measured node", "dark", "#f5a524", "#6e7681"),
    ("clear vs not-measured node", "dark", "#22c55e", "#6e7681"),
    ("concern vs clear chip ink", "light", "#7d5a0a", "#0a7048"),
    ("concern vs clear chip ink", "dark", "#f5a524", "#22c55e"),
    ("presence hue vs clear", "dark", "#818cf8", "#22c55e"),
    ("bull vs bear (trading)", "dark", "#22c55e", "#f43f5e"),
]

rows = []
for label, theme, a, b in PAIRS:
    base = round(delta_e(parse(a), parse(b)), 1)
    entry = {"pair": label, "theme": theme, "a": a, "b": b, "normal": base}
    for kind, m in MACHADO.items():
        sa, sb = simulate(a, m), simulate(b, m)
        entry[kind] = round(delta_e(sa, sb), 1)
    entry["min_sim"] = min(entry[k] for k in MACHADO)
    rows.append(entry)

for r in rows:
    print(
        f"{r['theme']:5} {r['pair']:32} normal {r['normal']:5}  prot {r['protanopia']:5}  deut {r['deuteranopia']:5}  tri {r['tritanopia']:5}"
    )
