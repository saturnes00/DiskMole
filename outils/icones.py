"""Génère les icônes de l'app (icone.png, icone.ico pour Windows, icone.icns pour macOS).

Même construction que JamJay et la Seaditors Suite (grille noire, halo, mascotte en gros
pixels, coins arrondis). La mascotte de DiskMole : une taupe cobalt.
`python3 outils/icones.py --planche` : compare les trois bleus essayés.
"""

import os
import sys

import numpy as np
from PIL import Image, ImageDraw

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
from mascotte import DEGRADE, TAUPE, W_, case  # noqa: E402

VARIANTES = {  # nom : (dégradé, teinte du halo)
    "cobalt": (DEGRADE, (6, 16, 50)),
    "pervenche": (((0xc4, 0xc8, 0xff), (0x6e, 0x78, 0xf0), (0x34, 0x30, 0xa8)), (14, 14, 48)),
    "indigo": (((0xb8, 0xc4, 0xff), (0x58, 0x5c, 0xe8), (0x26, 0x1c, 0x86)), (12, 10, 46)),
}


def dessiner(n=1024, deg=DEGRADE, halo=(6, 16, 50)):
    y, x = np.mgrid[0:n, 0:n] / n
    h = np.clip(1 - np.hypot(x - 0.5, y - 0.52) * 2.1, 0, 1) ** 1.6
    fond = np.dstack([11 + halo[0] * h, 11 + halo[1] * h, 13 + halo[2] * h]).astype(np.uint8)
    k = n // 32
    fond[::k, :] = (fond[::k, :] * 0.6).astype(np.uint8)
    fond[:, ::k] = (fond[:, ::k] * 0.6).astype(np.uint8)
    fond = Image.fromarray(fond); d = ImageDraw.Draw(fond)
    t = n * 26 // 1024
    # Centre sur les cases dessinées (les colonnes vides du bord ne comptent pas)
    cols = [i for l in TAUPE for i, c in enumerate(l) if c != "."]
    g, dr = min(cols), max(cols)
    cw, ch = (dr - g + 1) * t, len(TAUPE) * t
    x0, y0 = (n - cw) // 2 - g * t, (n - ch) // 2
    for j, l in enumerate(TAUPE):
        for i, c in enumerate(l):
            if c == ".": continue
            d.rectangle((x0+i*t, y0+j*t, x0+(i+1)*t-3, y0+(j+1)*t-3), fill=case(c, i/(W_-1), deg))
    m = Image.new("L", (n, n), 0)
    ImageDraw.Draw(m).rounded_rectangle((n*60//1024, n*60//1024, n-n*60//1024, n-n*60//1024), radius=n * 210 // 1024, fill=255)
    out = Image.new("RGBA", (n, n), (0, 0, 0, 0)); out.paste(fond, (0, 0), m)
    return out


def planche():
    imgs = [dessiner(512, *v) for v in VARIANTES.values()]
    p = Image.new("RGBA", (512 * 3 + 40, 512), (30, 30, 34, 255))
    for i, im in enumerate(imgs): p.paste(im, (i * 532, 0), im)
    p.save(os.path.join(RACINE, "outils", "planche-couleurs.png"))
    print("Planche créée : outils/planche-couleurs.png (cobalt, pervenche, indigo)")


if __name__ == "__main__":
    if "--planche" in sys.argv:
        planche(); sys.exit()
    icone = dessiner()
    icone.save(os.path.join(RACINE, "icone.png"))
    icone.save(os.path.join(RACINE, "icone.ico"),
               sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    icone.save(os.path.join(RACINE, "icone.icns"))
    print("Icônes créées : icone.png, icone.ico, icone.icns")
