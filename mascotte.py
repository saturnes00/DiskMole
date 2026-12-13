"""La taupe de DiskMole, case par case (partagée par l'appli et le script d'icônes).

Chibi assise de face, contour sombre, pattes-pelles levées. On dessine la moitié gauche,
la droite est son miroir : elle reste symétrique au pixel près.
"""

# S = pelage (dégradé de gauche à droite), D = contour, L = museau et ventre clairs,
# N = yeux, R = truffe, T = dents, P = coussinets des pieds, O = griffes
MOITIE = [
    ".O.O.O.......",
    "DODODOD...DDD",
    "DSSSSSD..DSSS",
    "DSSSSSD.DSSSS",
    "DSSSSSDDSSSSS",
    "DSSSSSDDSNNSS",
    ".DSSSD.DSSSLR",
    ".DSSSD.DSSLLR",
    "..DSSD..DSLLL",
    "..DSSSD.DLLLL",
    "...DSSSDDDDDT",
    "...DSSSSSLLLL",
    "..DSSSSLLLLLL",
    ".DSSSSLLLLLLL",
    ".DSSSSLLLLLLL",
    "DSSSSSSLLLLLL",
    "DSPPPSSSLLLLL",
    "DPPPPPSSSSSSS",
    "DSPPPSDDDDDDD",
    ".OOOD........",
]
TAUPE = [m + m[::-1] for m in MOITIE]
W_ = len(TAUPE[0])

DEGRADE = ((0xa8, 0xd0, 0xff), (0x3a, 0x6c, 0xff), (0x1a, 0x2a, 0x9a))  # cobalt
FIXES = {"N": (14, 16, 34), "O": (150, 162, 205), "T": (240, 244, 255), "P": (255, 196, 214),
         "R": (255, 120, 180)}


def degrade(u, deg=DEGRADE):
    a, b, v = (deg[0], deg[1], u / 0.5) if u < 0.5 else (deg[1], deg[2], (u - 0.5) / 0.5)
    return tuple(round(x + (y - x) * v) for x, y in zip(a, b))


def case(c, u, deg=DEGRADE):
    if c in FIXES: return FIXES[c]
    r, g, b = degrade(u, deg)
    if c == "D": return (round(r*.3), round(g*.3), round(b*.5))
    if c == "L": return tuple(min(255, round(x + (255 - x) * .7)) for x in (r, g, b))
    return (r, g, b)
