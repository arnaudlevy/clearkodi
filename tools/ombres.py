#!/usr/bin/env python3
"""Génère les ombres de focus de media/ d'après l'effet Figma des pochettes et des artistes :
ombre portée noire, opacité 28 %, décalage (0, 22), flou 48 (écart type 24), sans étalement.

    python3 tools/ombres.py

ombre-carre.png  (240 × 240, à poser en 9-slice avec border="120") pour un carré de taille quelconque ;
ombre-cercle.png (404 × 404) pour un cercle de 260 px.
ombre-ligne.png  (80 × 80, border="40") : ombre courte des lignes de liste (pistes…), pas dans le Figma :
    noir 16 %, décalage (0, 4), flou 16 (écart type 8). Placement : left −24, top −20, width L + 48, height H + 48.

Placement dans Kodi, par rapport à l'image qui a le focus (L × H) :
    left = −72, top = −50 (= −72 + 22), width = L + 144, height = H + 144
"""

import math
import struct
import zlib
from pathlib import Path

MEDIA = Path(__file__).resolve().parent.parent / "src" / "media"
OPACITE = 0.28
SIGMA = 24          # flou Figma 48 = 2 écarts types
MARGE = 72          # 3 écarts types : au-delà, l'ombre est invisible


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def ecrire_png(chemin, largeur, hauteur, alpha):
    """PNG RGBA noir dont seule l'opacité varie ; alpha(x, y) renvoie 0..1."""
    brut = bytearray()
    for y in range(hauteur):
        brut.append(0)  # filtre « aucun »
        for x in range(largeur):
            brut += bytes((0, 0, 0, round(255 * max(0.0, min(1.0, alpha(x + 0.5, y + 0.5))))))

    def bloc(type_, donnees):
        return struct.pack("!I", len(donnees)) + type_ + donnees + struct.pack("!I", zlib.crc32(type_ + donnees))

    png = (b"\x89PNG\r\n\x1a\n"
           + bloc(b"IHDR", struct.pack("!IIBBBBB", largeur, hauteur, 8, 6, 0, 0, 0))
           + bloc(b"IDAT", zlib.compress(bytes(brut), 9))
           + bloc(b"IEND", b""))
    chemin.write_bytes(png)
    print(f"{chemin.relative_to(MEDIA.parent.parent)}  {largeur}×{hauteur}")


def carre():
    # carré central de 96 px : les bords (120) couvrent toute la zone où l'ombre varie
    cote = 96
    taille = cote + 2 * MARGE
    a, b = MARGE, MARGE + cote

    def profil(t):
        return phi((t - a) / SIGMA) - phi((t - b) / SIGMA)

    ecrire_png(MEDIA / "ombre-carre.png", taille, taille, lambda x, y: OPACITE * profil(x) * profil(y))


def ligne():
    sigma, marge, cote = 8, 24, 32
    taille = cote + 2 * marge
    a, b = marge, marge + cote

    def profil(t):
        return phi((t - a) / sigma) - phi((t - b) / sigma)

    ecrire_png(MEDIA / "ombre-ligne.png", taille, taille, lambda x, y: 0.16 * profil(x) * profil(y))


def cercle():
    rayon = 130
    taille = 2 * rayon + 2 * MARGE
    c = taille / 2

    def alpha(x, y):
        r = math.hypot(x - c, y - c)
        return OPACITE * phi((rayon - r) / SIGMA)

    ecrire_png(MEDIA / "ombre-cercle.png", taille, taille, alpha)


if __name__ == "__main__":
    carre()
    cercle()
    ligne()
