#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Jardin du monde
===============

Un générateur procédural de fleurs du monde entier, en pur Python
(aucune bibliothèque à installer).

Chaque fleur est dessinée en SVG à partir de formes mathématiques
(courbes de Bézier, spirale d'or, anneaux de pétales…). Le hasard
contrôlé par une « graine » fait que chaque variante est unique.

Le script fabrique un dossier prêt à l'emploi :

    jardin/
      index.html            la page Web interactive (tout est dedans)
      manifest.webmanifest  pour l'installer comme une appli
      sw.js                 pour qu'elle marche hors ligne
      icone-180.png, icone-512.png
      svg/                  chaque fleur en fichier SVG séparé

Utilisation
-----------
    python3 jardin_du_monde.py                 # crée le dossier « jardin »
    python3 jardin_du_monde.py --ouvrir        # … et l'ouvre dans le navigateur
    python3 jardin_du_monde.py --servir        # … et le sert sur http://localhost:8000
    python3 jardin_du_monde.py --liste         # affiche les fleurs disponibles
    python3 jardin_du_monde.py --variantes 6 --graine 2026
    python3 jardin_du_monde.py --fleur sakura --graine 7   # une seule fleur en SVG
"""

import argparse
import json
import math
import os
import random
import struct
import sys
import webbrowser
import zlib

VERSION = "11.0"

# ---------------------------------------------------------------------------
# Petits outils
# ---------------------------------------------------------------------------


def n(x):
    """Nombre court pour le SVG."""
    s = f"{x:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return "0" if s == "-0" else s


def hsl(h, s, l):
    return f"hsl({n(h % 360)} {n(max(0, min(100, s)))}% {n(max(0, min(100, l)))}%)"


def teinte(rng, h, s, l, dh=6, dl=4):
    """Couleur légèrement variée autour de (h, s, l)."""
    return hsl(h + rng.uniform(-dh, dh), s, l + rng.uniform(-dl, dl))


def lisse(points):
    """Courbe fermée passant par tous les points (Catmull-Rom -> Bézier)."""
    m = len(points)
    d = f"M{n(points[0][0])},{n(points[0][1])}"
    for i in range(m):
        p0, p1 = points[i - 1], points[i]
        p2, p3 = points[(i + 1) % m], points[(i + 2) % m]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f"C{n(c1[0])},{n(c1[1])} {n(c2[0])},{n(c2[1])} {n(p2[0])},{n(p2[1])}"
    return d + "Z"


def petale(L, W, forme="rond", onde=0.0, freq=7):
    """Un pétale pointant vers le haut, dont la base est en (0, 0)."""
    if forme == "pointu":
        return (f"M0,0C{n(W)},{n(-L*.3)} {n(W*.7)},{n(-L*.75)} 0,{n(-L)}"
                f"C{n(-W*.7)},{n(-L*.75)} {n(-W)},{n(-L*.3)} 0,0Z")
    if forme == "encoche":
        return (f"M0,0C{n(W)},{n(-L*.2)} {n(W*1.05)},{n(-L*.85)} {n(W*.35)},{n(-L*.98)}"
                f"Q0,{n(-L*.84)} {n(-W*.35)},{n(-L*.98)}"
                f"C{n(-W*1.05)},{n(-L*.85)} {n(-W)},{n(-L*.2)} 0,0Z")
    if forme == "fin":
        return (f"M0,0C{n(W*.6)},{n(-L*.1)} {n(W)},{n(-L*.7)} {n(W*.5)},{n(-L*.95)}"
                f"Q0,{n(-L*1.04)} {n(-W*.5)},{n(-L*.95)}"
                f"C{n(-W)},{n(-L*.7)} {n(-W*.6)},{n(-L*.1)} 0,0Z")
    if forme == "ondule":
        pts = []
        k = 30
        for i in range(k):
            a = math.pi / 2 + 2 * math.pi * i / k
            x = W * math.cos(a)
            y = -L / 2 + (L / 2) * math.sin(a)
            r = -y / L
            x *= min(1.0, r / 0.35) ** 0.7 if r > 0 else 0
            if r > 0.45:
                w = onde * W * math.sin(freq * a) * (r - 0.45) / 0.55
                x += w * math.cos(a)
                y += w * math.sin(a) * 0.6
            pts.append((x, y))
        return lisse(pts)
    # rond
    return (f"M0,0C{n(W*.9)},{n(-L*.15)} {n(W*1.05)},{n(-L*.8)} 0,{n(-L)}"
            f"C{n(-W*1.05)},{n(-L*.8)} {n(-W*.9)},{n(-L*.15)} 0,0Z")


def anneau(rng, nb, L, W, forme, fill, rot0=0.0, interieur=None, trait=None,
           jit=4.0, onde=0.0, nervure=None, decale=0.0):
    """Un cercle de pétales autour de (0, 0)."""
    out = []
    for i in range(nb):
        a = rot0 + 360 * i / nb + rng.uniform(-jit, jit)
        l = L * rng.uniform(.92, 1.06)
        w = W * rng.uniform(.92, 1.06)
        f = fill(rng) if callable(fill) else fill
        st = f' stroke="{trait}" stroke-width=".8"' if trait else ""
        tr = f"rotate({n(a)})" + (f" translate({n(decale)},0)" if decale else "")
        g = f'<path d="{petale(l, w, forme, onde)}" fill="{f}"{st}/>'
        if interieur:
            g += f'<path d="{petale(l*.5, w*.55, forme)}" fill="{interieur}"/>'
        if nervure:
            g += f'<path d="M0,0L0,{n(-l*.7)}" stroke="{nervure}" stroke-width="1" fill="none"/>'
        out.append(f'<g transform="{tr}">{g}</g>')
    return "".join(out)


def point_quad(p0, p1, p2, t):
    x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
    y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
    dx = 2 * (1 - t) * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0])
    dy = 2 * (1 - t) * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1])
    return x, y, math.degrees(math.atan2(dy, dx))


FEUILLES = {
    "lance": (46, 10, "pointu"),
    "large": (40, 17, "rond"),
    "etroite": (60, 5, "pointu"),
    "ronde": (26, 14, "rond"),
    "grande": (58, 20, "pointu"),
}


def feuille(x, y, angle, sorte, vert, clair, echelle=1.0):
    L, W, forme = FEUILLES[sorte]
    L *= echelle
    W *= echelle
    return (f'<g transform="translate({n(x)},{n(y)}) rotate({n(angle)})">'
            f'<path d="{petale(L, W, forme)}" fill="{vert}"/>'
            f'<path d="M0,0Q{n(W*.15)},{n(-L*.5)} 0,{n(-L*.85)}" stroke="{clair}" stroke-width="1.2" fill="none"/></g>')


def tige(rng, hx, hy, vert="#3d8b40", clair="#8cc97a", sorte="lance", nb=2,
         largeur=5.0, base=(100, 258)):
    p0 = base
    p1 = (base[0] + rng.uniform(-28, 28), (base[1] + hy) / 2 + rng.uniform(-10, 10))
    p2 = (hx, hy)
    s = (f'<path d="M{n(p0[0])},{n(p0[1])}Q{n(p1[0])},{n(p1[1])} {n(p2[0])},{n(p2[1])}" '
         f'stroke="{vert}" stroke-width="{n(largeur)}" fill="none" stroke-linecap="round"/>')
    cote = rng.choice([-1, 1])
    for i in range(nb):
        t = 0.18 + 0.5 * i / max(1, nb) + rng.uniform(-.04, .04)
        x, y, ang = point_quad(p0, p1, p2, t)
        s += feuille(x, y, ang + 90 + cote * rng.uniform(40, 62), sorte, vert, clair,
                     rng.uniform(.85, 1.1))
        cote = -cote
    return s


def disque_or(rng, r, nb, c1, c2):
    """Cœur en spirale d'or (tournesol, marguerites…)."""
    ang = math.pi * (3 - math.sqrt(5))
    s = f'<circle r="{n(r)}" fill="{c1}"/>'
    for i in range(nb):
        rr = r * 0.95 * math.sqrt((i + .5) / nb)
        a = i * ang
        s += f'<circle cx="{n(rr*math.cos(a))}" cy="{n(rr*math.sin(a))}" r="{n(.9 + 1.1*rr/r)}" fill="{c2}"/>'
    return s


def etamines(rng, nb, r, couleur, pointe, rayon=1.6, epaisseur=.9):
    s = ""
    for i in range(nb):
        a = 2 * math.pi * i / nb + rng.uniform(-.15, .15)
        rr = r * rng.uniform(.75, 1.05)
        x, y = rr * math.cos(a), rr * math.sin(a)
        s += f'<path d="M0,0L{n(x)},{n(y)}" stroke="{couleur}" stroke-width="{n(epaisseur)}"/>'
        s += f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(rayon)}" fill="{pointe}"/>'
    return s


class Ids:
    compteur = 0

    @classmethod
    def nouveau(cls, prefixe):
        cls.compteur += 1
        return f"{prefixe}{cls.compteur}"


# ---------------------------------------------------------------------------
# Les fleurs. Chaque fonction renvoie un dict :
#   tige  : SVG de la tige / du décor (coordonnées absolues, 200 x 260)
#   tete  : SVG de la fleur, centré en (0, 0)
#   x, y  : position de la fleur
#   sol   : décor fixe facultatif (eau…)
#   defs  : dégradés facultatifs
# ---------------------------------------------------------------------------


def f_sakura(rng):
    brun, brun2 = "#6b4a3a", "#8a6450"
    rose = lambda r: teinte(r, 345, 85, 90, 5, 3)
    p0 = (96, 258)
    p1 = (60 + rng.uniform(-10, 10), 150)
    p2 = (112 + rng.uniform(-8, 8), 62)
    s = (f'<path d="M{n(p0[0])},{n(p0[1])}Q{n(p1[0])},{n(p1[1])} {n(p2[0])},{n(p2[1])}" '
         f'stroke="{brun}" stroke-width="6" fill="none" stroke-linecap="round"/>')
    fleurs = ""
    for t, cote in ((.45, 1), (.68, -1)):
        x, y, a = point_quad(p0, p1, p2, t)
        ex = x + cote * rng.uniform(24, 34)
        ey = y - rng.uniform(8, 20)
        s += (f'<path d="M{n(x)},{n(y)}Q{n((x+ex)/2)},{n(y-4)} {n(ex)},{n(ey)}" '
              f'stroke="{brun2}" stroke-width="3" fill="none" stroke-linecap="round"/>')
        fleurs += (f'<g transform="translate({n(ex)},{n(ey)}) scale(.55)">'
                   + anneau(rng, 5, 34, 19, "encoche", rose, rng.uniform(0, 72), "hsl(340 75% 80%)")
                   + f'<circle r="5" fill="hsl(338 70% 62%)"/></g>')
        bx, by, _ = point_quad(p0, p1, p2, t + .1)
        fleurs += f'<ellipse cx="{n(bx - cote*8)}" cy="{n(by-4)}" rx="4" ry="6" fill="hsl(340 70% 75%)"/>'
    tete = (anneau(rng, 5, 38, 21, "encoche", rose, rng.uniform(0, 72), "hsl(340 75% 80%)",
                   trait="hsl(340 60% 82%)")
            + '<circle r="8" fill="hsl(338 70% 62%)"/>'
            + etamines(rng, 16, 16, "hsl(340 60% 70%)", "hsl(45 90% 55%)"))
    # les petites fleurs sont dans la « tige » pour qu'elles restent sur la branche
    return dict(tige=s + fleurs, tete=tete, x=p2[0], y=p2[1])


def f_lotus(rng):
    gid = Ids.nouveau("lot")
    h = rng.uniform(-8, 8)
    defs = (f'<linearGradient id="{gid}" x1="0" y1="1" x2="0" y2="0">'
            f'<stop offset="0" stop-color="{hsl(340+h,70,94)}"/>'
            f'<stop offset="1" stop-color="{hsl(335+h,75,66)}"/></linearGradient>')
    sol = ('<ellipse cx="100" cy="246" rx="96" ry="14" fill="hsl(200 60% 62%)" opacity=".9"/>'
           '<path d="M60,244a30,9 0 1,0 60,0a30,9 0 1,0 -60,0Z" fill="#3f8f4d"/>'
           '<path d="M90,244L120,240L118,248Z" fill="hsl(200 60% 62%)"/>')
    x, y = 100 + rng.uniform(-6, 6), 92
    s = tige(rng, x, y + 18, sorte="lance", nb=0, largeur=4.5, base=(100, 244))
    t = ""
    for a in (-40, -14, 14, 40):
        t += (f'<g transform="translate(0,22) rotate({n(a + rng.uniform(-4,4))})">'
              f'<path d="{petale(52, 15, "pointu")}" fill="{hsl(335+h,70,72)}"/></g>')
    for a in (-78, 78, -54, 54, -28, 28, 0):
        t += (f'<g transform="translate(0,22) rotate({n(a + rng.uniform(-4,4))})">'
              f'<path d="{petale(55*rng.uniform(.93,1.05), 18, "pointu")}" fill="url(#{gid})" '
              f'stroke="{hsl(335+h,60,70)}" stroke-width=".7"/></g>')
    return dict(tige=s, tete=t, x=x, y=y, sol=sol, defs=defs)


def f_tulipe(rng, couleurs=None):
    h, sa, l = rng.choice(couleurs or [(355, 80, 50), (48, 95, 55), (285, 50, 45), (20, 90, 58), (330, 70, 70)])
    x, y = 100 + rng.uniform(-10, 10), 78
    s = tige(rng, x, y + 20, sorte="grande", nb=2, largeur=5)
    fonce, moyen, clair = hsl(h, sa, l - 10), hsl(h, sa, l), hsl(h, sa, l + 10)
    t = ""
    for a, c in ((-16, fonce), (16, fonce)):
        t += f'<g transform="translate(0,24) rotate({n(a)})"><path d="{petale(58, 21, "rond")}" fill="{c}"/></g>'
    t += f'<ellipse cx="0" cy="8" rx="23" ry="19" fill="{moyen}"/>'
    t += f'<g transform="translate(0,26)"><path d="{petale(62, 23, "rond")}" fill="{moyen}"/></g>'
    t += f'<g transform="translate(0,26)"><path d="{petale(40, 9, "rond")}" fill="{clair}" opacity=".6"/></g>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_rose_damas(rng, h0=335, l0=0):
    x, y = 100 + rng.uniform(-10, 10), 88
    s = tige(rng, x, y, sorte="ronde", nb=3, largeur=4.5, vert="#356f3a")
    h = h0 + rng.uniform(-8, 8)
    t = '<g transform="scale(1 .86)">'
    tours = 6
    for k in range(tours):
        frac = k / (tours - 1)
        nb = 5 + (k % 2)
        t += anneau(rng, nb, 44 - 30 * frac, 22 - 9 * frac, "rond",
                    hsl(h, 70 + 10 * frac, 82 - 32 * frac + l0), rng.uniform(0, 72), jit=8,
                    trait=hsl(h, 60, 62 - 20 * frac))
    t += f'<path d="M0,0m-4,0a4,4 0 1,1 8,0a6,6 0 1,1 -12,0a8,8 0 1,1 16,0" fill="none" stroke="{hsl(h,70,38)}" stroke-width="1.4"/>'
    t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y)


def f_tournesol(rng):
    x, y = 100 + rng.uniform(-8, 8), 84
    s = tige(rng, x, y, sorte="large", nb=3, largeur=6.5, vert="#4c8a32")
    jaune = lambda r: teinte(r, 46, 95, 54, 4, 5)
    t = anneau(rng, 21, 50, 8, "pointu", lambda r: teinte(r, 40, 95, 48, 3, 4), 8)
    t += anneau(rng, 21, 46, 8.5, "pointu", jaune, 0, nervure="hsl(40 95% 45%)")
    t += disque_or(rng, 24, 150, "#5a3415", "#2e1a0b")
    return dict(tige=s, tete=t, x=x, y=y)


def f_protea(rng, h0=345, s0=55, l0=0):
    x, y = 100 + rng.uniform(-8, 8), 96
    s = tige(rng, x, y + 10, sorte="ronde", nb=3, largeur=6, vert="#5d7a45", clair="#b56d6d")
    h = h0 + rng.uniform(-10, 8)
    t = '<g transform="scale(1 .8)">'
    t += anneau(rng, 14, 58, 12, "pointu", lambda r: teinte(r, h, s0, 72 + l0, 4, 5), 0,
                interieur=hsl(h, s0 * .7, 86 + l0 / 2), jit=6)
    t += anneau(rng, 12, 44, 10, "pointu", lambda r: teinte(r, h, s0 + 5, 64 + l0, 4, 5), 15, jit=6)
    t += f'<circle r="26" fill="{hsl(40,35,90)}"/>'
    for i in range(70):
        a = rng.uniform(0, 2 * math.pi)
        rr = 25 * math.sqrt(rng.random())
        t += f'<circle cx="{n(rr*math.cos(a))}" cy="{n(rr*math.sin(a))}" r="1.6" fill="{hsl(h,30,70)}"/>'
    t += anneau(rng, 30, 8, 1.6, "pointu", "hsl(0 0% 98%)", 0, jit=6, decale=0)
    t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y)


def f_hibiscus(rng, couleurs=None):
    x, y = 100 + rng.uniform(-10, 10), 92
    s = tige(rng, x, y, sorte="large", nb=2, largeur=4.5, vert="#2f7a3a")
    h, sa, l = rng.choice(couleurs or [(355, 85, 50), (340, 80, 58), (20, 95, 58), (48, 95, 55)])
    t = anneau(rng, 5, 56, 30, "ondule", lambda r: teinte(r, h, sa, l, 4, 3), rng.uniform(0, 72),
               onde=.12, jit=5, trait=hsl(h, sa, l - 12))
    t += anneau(rng, 5, 18, 9, "rond", hsl(h - 5, 80, 30), 0)
    t += f'<path d="M0,0Q16,-30 30,-56" stroke="{hsl(h,70,82)}" stroke-width="3" fill="none"/>'
    for i in range(14):
        k = .45 + .45 * i / 14
        ex, ey = 30 * k + rng.uniform(-6, 6) * k, -56 * k + rng.uniform(-4, 4)
        t += f'<circle cx="{n(ex)}" cy="{n(ey)}" r="2" fill="hsl(48 95% 58%)"/>'
    for a in (-30, 0, 30):
        t += f'<circle cx="{n(30+6*math.sin(math.radians(a)))}" cy="{n(-58-5*math.cos(math.radians(a)))}" r="2.6" fill="hsl(350 80% 40%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_edelweiss(rng):
    x, y = 100 + rng.uniform(-10, 10), 104
    s = tige(rng, x, y, sorte="etroite", nb=3, largeur=4, vert="#8a9a85", clair="#c8d2c4")
    t = anneau(rng, rng.choice([8, 9, 10]), 40, 10, "pointu",
               lambda r: teinte(r, 90, 8, 95, 5, 2), rng.uniform(0, 40),
               trait="hsl(90 8% 78%)", jit=10, interieur="hsl(90 10% 88%)")
    for i in range(6):
        a = 2 * math.pi * i / 6 + rng.uniform(-.2, .2)
        cx, cy = 9 * math.cos(a), 9 * math.sin(a)
        t += f'<circle cx="{n(cx)}" cy="{n(cy)}" r="6" fill="hsl(55 35% 80%)" stroke="hsl(55 30% 68%)" stroke-width=".8"/>'
        for j in range(5):
            b = rng.uniform(0, 2 * math.pi)
            t += f'<circle cx="{n(cx+3*math.cos(b))}" cy="{n(cy+3*math.sin(b))}" r=".9" fill="hsl(45 60% 50%)"/>'
    t += '<circle r="5.5" fill="hsl(55 35% 76%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_cattleya(rng, h0=300, s0=55, l0=0):
    x, y = 100 + rng.uniform(-8, 8), 92
    s = tige(rng, x, y + 14, sorte="grande", nb=2, largeur=4.5, vert="#4f8a4b")
    h = h0 + rng.uniform(-14, 10)
    pale, moyen, fort = hsl(h, s0, min(97, 84 + l0)), hsl(h, s0, min(95, 74 + l0)), hsl(h, s0 + 15, min(90, 42 + l0 * 2))
    t = ""
    for a in (0, 128, 232):
        t += f'<g transform="rotate({n(a + rng.uniform(-6,6))})"><path d="{petale(50, 9, "pointu")}" fill="{pale}" stroke="{moyen}" stroke-width=".7"/></g>'
    for a in (-62, 62):
        t += (f'<g transform="rotate({n(a + rng.uniform(-6,6))})">'
              f'<path d="{petale(50, 22, "ondule", .18, 9)}" fill="{moyen}" stroke="{hsl(h,50,66)}" stroke-width=".7"/></g>')
    t += (f'<g transform="rotate(180)"><path d="{petale(52, 24, "ondule", .22, 11)}" fill="{fort}"/>'
          f'<path d="{petale(34, 12, "rond")}" fill="hsl(50 95% 60%)"/>'
          f'<path d="{petale(20, 7, "rond")}" fill="{hsl(h,60,95)}"/></g>')
    t += f'<ellipse cx="0" cy="-2" rx="5" ry="9" fill="{pale}"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_coquelicot(rng, h0=2, s0=88, l0=50, coeur='#1d1414'):
    x, y = 100 + rng.uniform(-14, 14), 90
    s = tige(rng, x, y, sorte="etroite", nb=2, largeur=3, vert="#5c8f3c")
    rouge = lambda r: teinte(r, h0, s0, l0, 3, 3)
    rot = rng.uniform(0, 90)
    t = '<g transform="scale(1 .9)">'
    t += anneau(rng, 2, 50, 34, "ondule", rouge, rot, onde=.1, jit=6, trait=hsl(h0, s0 - 8, l0 - 10))
    t += anneau(rng, 2, 48, 33, "ondule", lambda r: teinte(r, h0 + 2, s0, l0 + 5, 3, 3), rot + 90, onde=.1,
                jit=6, trait=hsl(h0, s0 - 8, l0 - 8))
    for i in range(4):
        a = rot + 90 * i
        t += f'<g transform="rotate({n(a)})"><ellipse cx="0" cy="-9" rx="7" ry="8" fill="{coeur}"/></g>'
    t += etamines(rng, 40, 15, "#2a1d1d", "#1a1010", 1.4, .7)
    t += '<circle r="7" fill="hsl(85 25% 55%)"/>'
    t += "".join(f'<path d="M0,0L{n(7*math.cos(math.radians(a)))},{n(7*math.sin(math.radians(a)))}" stroke="#3a2a2a" stroke-width="1"/>' for a in range(0, 360, 45))
    t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y)


def f_lavande(rng):
    vert, clair = "#7f9a7a", "#b7c9b1"
    s = ""
    t = ""
    for k, (dx, haut) in enumerate(((-26, 70), (0, 52), (26, 76))):
        bx = 100 + dx * .3
        hx = 100 + dx + rng.uniform(-6, 6)
        hy = haut + rng.uniform(-8, 8)
        s += (f'<path d="M{n(bx)},258Q{n((bx+hx)/2 + rng.uniform(-6,6))},{n((258+hy)/2)} {n(hx)},{n(hy+60)}" '
              f'stroke="{vert}" stroke-width="2.6" fill="none"/>')
        s += f'<path d="M{n(hx)},{n(hy+60)}L{n(hx)},{n(hy)}" stroke="{vert}" stroke-width="2.2"/>'
        for j in range(9):
            yy = hy + 58 - j * 6.6
            r = 4.8 - j * .3
            for cote in (-1, 1):
                col = teinte(rng, 268, 45, 55 - j * 1.5, 6, 5)
                t += f'<ellipse cx="{n(hx + cote*r*.75)}" cy="{n(yy)}" rx="{n(r)}" ry="{n(r*.8)}" fill="{col}"/>'
            t += f'<ellipse cx="{n(hx)}" cy="{n(yy-2)}" rx="{n(r*.8)}" ry="{n(r*.7)}" fill="{teinte(rng, 270, 50, 62, 6, 4)}"/>'
    for i in range(5):
        a = -60 + 30 * i + rng.uniform(-8, 8)
        s += feuille(100, 256, a, "etroite", vert, clair, rng.uniform(.8, 1.1))
    return dict(tige=s, tete=t, x=0, y=0)


def f_chrysantheme(rng):
    x, y = 100 + rng.uniform(-10, 10), 90
    s = tige(rng, x, y, sorte="large", nb=3, largeur=4.5, vert="#4a7d3c")
    h, sa, l = rng.choice([(45, 95, 55), (28, 90, 55), (50, 30, 92), (330, 55, 70), (5, 65, 45)])
    t = '<g transform="scale(1 .9)">'
    for k, (L, nb) in enumerate(((50, 26), (42, 24), (32, 20), (22, 16), (13, 12))):
        t += anneau(rng, nb, L, 4.6 - k * .3, "fin", lambda r, k=k: teinte(r, h, sa, l + 4 - k * 5, 4, 3),
                    rng.uniform(0, 20), jit=5)
    t += f'<circle r="6" fill="{hsl(h, sa, l - 18)}"/></g>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_dahlia(rng):
    x, y = 100 + rng.uniform(-10, 10), 88
    s = tige(rng, x, y, sorte="large", nb=2, largeur=5, vert="#3e7a3a")
    h, sa, l = rng.choice([(330, 75, 55), (350, 75, 48), (25, 95, 58), (280, 50, 55), (45, 95, 60)])
    t = '<g transform="scale(1 .92)">'
    for k in range(7):
        frac = k / 6
        nb = 16 - k
        L, W = 52 - 40 * frac, 11 - 5 * frac
        t += anneau(rng, nb, L, W, "rond", lambda r, f=frac: teinte(r, h, sa, l + 12 - 22 * f, 3, 3),
                    rng.uniform(0, 30), interieur=hsl(h, sa, l - 10 - 10 * frac), jit=3)
    t += f'<circle r="5" fill="{hsl(h, sa, l - 25)}"/></g>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_passiflore(rng):
    x, y = 100 + rng.uniform(-8, 8), 94
    s = tige(rng, x, y, sorte="ronde", nb=2, largeur=3.5, vert="#4d8a43")
    s += (f'<path d="M{n(x-30)},200q-14,-6 -10,-18q4,-10 12,-4q6,6 -2,10" stroke="#4d8a43" '
          f'stroke-width="1.6" fill="none"/>')
    t = '<g transform="scale(1 .92)">'
    t += anneau(rng, 5, 48, 13, "rond", "hsl(100 30% 92%)", 0, trait="hsl(100 25% 78%)")
    t += anneau(rng, 5, 46, 12, "rond", "hsl(0 0% 97%)", 36, trait="hsl(0 0% 85%)")
    for i in range(72):
        a = 2 * math.pi * i / 72
        c, sn = math.cos(a), math.sin(a)
        ondu = 1 + .06 * math.sin(i * 1.7)
        for r0, r1, col in ((8, 16, "hsl(275 60% 30%)"), (16, 24, "hsl(0 0% 98%)"), (24, 34 * ondu, "hsl(250 55% 60%)")):
            t += f'<path d="M{n(r0*c)},{n(r0*sn)}L{n(r1*c)},{n(r1*sn)}" stroke="{col}" stroke-width="1"/>'
    t += '<circle r="8" fill="hsl(90 40% 60%)"/>'
    for i in range(5):
        a = 2 * math.pi * i / 5
        t += f'<ellipse cx="{n(11*math.cos(a))}" cy="{n(11*math.sin(a))}" rx="4" ry="2" transform="rotate({n(math.degrees(a))} {n(11*math.cos(a))} {n(11*math.sin(a))})" fill="hsl(55 80% 60%)"/>'
    for i in range(3):
        a = 2 * math.pi * i / 3 - math.pi / 2
        t += f'<path d="M0,0L{n(9*math.cos(a))},{n(9*math.sin(a))}" stroke="hsl(285 40% 30%)" stroke-width="2"/><circle cx="{n(9*math.cos(a))}" cy="{n(9*math.sin(a))}" r="2.4" fill="hsl(285 40% 30%)"/>'
    t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y)


def f_trille(rng):
    x, y = 100 + rng.uniform(-8, 8), 100
    s = tige(rng, x, y, sorte="lance", nb=0, largeur=4, vert="#3f7f45")
    for a in (-150, -30, 90):
        aa = a + rng.uniform(-8, 8)
        s += f'<g transform="translate({n(x)},{n(y+34)}) scale(1 .5) rotate({n(aa+90)})"><path d="{petale(46, 26, "pointu")}" fill="#3f7f45"/><path d="M0,0L0,-38" stroke="#7fbf73" stroke-width="1.4"/></g>'
    rot = rng.uniform(-10, 10)
    t = '<g transform="scale(1 .9)">'
    t += anneau(rng, 3, 30, 7, "pointu", "#5f9c4f", rot + 60)
    t += anneau(rng, 3, 50, 24, "rond", lambda r: teinte(r, 60, 20, 97, 4, 1), rot,
                trait="hsl(60 10% 82%)", jit=6)
    for a in (0, 120, 240):
        for d in (-8, 0, 8):
            t += f'<g transform="rotate({n(a+rot)})"><path d="M0,-6Q{n(d)},-25 {n(d*1.6)},-42" stroke="hsl(80 15% 85%)" stroke-width=".8" fill="none"/></g>'
    t += etamines(rng, 6, 9, "hsl(60 30% 80%)", "hsl(48 90% 55%)", 2.2, 1.2)
    t += '<circle r="3" fill="hsl(80 40% 70%)"/></g>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_rhododendron(rng):
    x, y = 100 + rng.uniform(-6, 6), 96
    vert = "#2e5e34"
    s = tige(rng, x, y + 20, sorte="lance", nb=0, largeur=6, vert="#6b5040")
    for a in range(-150, 151, 50):
        s += feuille(x, y + 22, a + 180 + rng.uniform(-8, 8), "grande", vert, "#6d9a6f", .9)
    h = 352 + rng.uniform(-8, 8)
    t = ""
    pos = [(0, -22), (-24, -10), (24, -10), (-14, 10), (14, 10), (0, -2), (-32, 12), (32, 12), (0, 22)]
    rng.shuffle(pos)
    pos.sort(key=lambda p: p[1])
    for px, py in pos:
        t += f'<g transform="translate({n(px + rng.uniform(-3,3))},{n(py + rng.uniform(-3,3))}) scale(.42)">'
        t += anneau(rng, 5, 40, 22, "rond", lambda r: teinte(r, h, 78, 48, 4, 5), rng.uniform(0, 72),
                    trait=hsl(h, 70, 36))
        t += f'<circle r="7" fill="{hsl(h,60,30)}"/>' + etamines(rng, 8, 26, hsl(h, 50, 80), "hsl(40 60% 40%)", 2.4, 1.4)
        t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y)


def f_frangipanier(rng):
    x, y = 100 + rng.uniform(-8, 8), 92
    s = tige(rng, x, y, sorte="grande", nb=3, largeur=7, vert="#6a7d4a", clair="#a8bf86")
    blanc = rng.choice([(48, 90, 96), (340, 70, 90), (40, 90, 92)])
    rot = rng.uniform(0, 72)
    t = ""
    for i in range(5):
        a = rot + 72 * i
        t += (f'<g transform="rotate({n(a)}) translate(6,0) rotate(18)">'
              f'<path d="{petale(46, 18, "rond")}" fill="{hsl(*blanc)}" stroke="{hsl(blanc[0], 40, 80)}" stroke-width=".8"/>'
              f'<path d="{petale(22, 9, "rond")}" fill="hsl(46 95% 58%)"/></g>')
    t += '<circle r="6" fill="hsl(46 95% 52%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_lotus_bleu(rng, h0=215, s0=70):
    sol = ('<ellipse cx="100" cy="238" rx="98" ry="22" fill="hsl(195 55% 55%)"/>'
           '<ellipse cx="100" cy="236" rx="80" ry="15" fill="hsl(195 60% 64%)"/>')
    s = (f'<path d="M40,232a34,11 0 1,0 68,0a34,11 0 1,0 -68,0Z" fill="#3f8a4a"/>'
         f'<path d="M74,232L108,226L106,236Z" fill="hsl(195 60% 64%)"/>'
         f'<path d="M118,246a22,7 0 1,0 44,0a22,7 0 1,0 -44,0Z" fill="#4f9a55"/>')
    x, y = 112 + rng.uniform(-6, 6), 196
    h = h0 + rng.uniform(-10, 10)
    t = '<g transform="scale(1 .55)">'
    t += anneau(rng, 12, 52, 10, "pointu", lambda r: teinte(r, h, s0, 72 + (90 - 72) * (s0 < 20), 5, 4), 0, jit=5,
                trait=hsl(h, s0 * .85, 62 + 18 * (s0 < 20)))
    t += anneau(rng, 10, 42, 9, "pointu", lambda r: teinte(r, h, s0, 80 + 12 * (s0 < 20), 5, 3), 18, jit=5,
                interieur=hsl(h, s0, 90 + 5 * (s0 < 20)))
    t += '</g>'
    for a in (-50, -25, 0, 25, 50):
        t += f'<g transform="translate(0,4) rotate({n(a + rng.uniform(-5,5))})"><path d="{petale(34, 8, "pointu")}" fill="{hsl(h, s0, 76 + 18 * (s0 < 20))}" stroke="{hsl(h, s0 * .85, 64 + 18 * (s0 < 20))}" stroke-width=".7"/></g>'
    t += '<ellipse cx="0" cy="0" rx="12" ry="6" fill="hsl(48 95% 58%)"/>'
    return dict(tige=s, tete=t, x=x, y=y, sol=sol)


def f_glorieuse(rng):
    x, y = 100 + rng.uniform(-10, 10), 98
    s = tige(rng, x, y + 8, sorte="lance", nb=2, largeur=3.5, vert="#4f8a3f")
    t = ""
    for k, a in enumerate((-66, -40, -14, 14, 40, 66)):
        aa = a + rng.uniform(-6, 6)
        t += (f'<g transform="rotate({n(aa)})">'
              f'<path d="{petale(56, 9, "ondule", .35, 13)}" fill="{teinte(rng, 356, 82, 48, 4, 4)}"/>'
              f'<path d="{petale(26, 6, "ondule", .3, 11)}" fill="hsl(48 95% 58%)"/></g>')
    for a in (110, 140, 170, 190, 220, 250):
        aa = math.radians(a + rng.uniform(-6, 6))
        ex, ey = 34 * math.cos(aa), 18 + 20 * abs(math.sin(aa))
        t += (f'<path d="M0,0Q{n(ex*.5)},{n(ey*1.1)} {n(ex)},{n(ey)}" stroke="hsl(90 35% 50%)" stroke-width="1.4" fill="none"/>'
              f'<ellipse cx="{n(ex)}" cy="{n(ey)}" rx="5" ry="1.8" fill="hsl(40 80% 45%)"/>')
    t += '<path d="M0,0Q20,8 26,24" stroke="hsl(90 35% 45%)" stroke-width="1.6" fill="none"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_mimosa(rng):
    brun, vert, clair = "#7a6a4a", "#6e8f5a", "#a9c08f"
    p0, p1, p2 = (100, 258), (80 + rng.uniform(-10, 10), 160), (104 + rng.uniform(-10, 10), 50)
    s = (f'<path d="M{n(p0[0])},{n(p0[1])}Q{n(p1[0])},{n(p1[1])} {n(p2[0])},{n(p2[1])}" stroke="{brun}" '
         f'stroke-width="4" fill="none"/>')
    t = ""
    for i in range(7):
        tt = .35 + .62 * i / 6
        x, y, ang = point_quad(p0, p1, p2, tt)
        cote = 1 if i % 2 else -1
        s += feuille(x, y, ang + 90 + cote * 55, "etroite", vert, clair, .7)
        bx, by = x - cote * 16, y - 10
        s += f'<path d="M{n(x)},{n(y)}L{n(bx)},{n(by)}" stroke="{brun}" stroke-width="1.4"/>'
        for j in range(3):
            cx, cy = bx + rng.uniform(-11, 11), by + rng.uniform(-10, 6)
            r = rng.uniform(5.5, 7.5)
            t += f'<circle cx="{n(cx)}" cy="{n(cy)}" r="{n(r)}" fill="{teinte(rng, 50, 100, 56, 3, 4)}"/>'
            for k in range(12):
                a = 2 * math.pi * k / 12
                t += f'<path d="M{n(cx+r*.6*math.cos(a))},{n(cy+r*.6*math.sin(a))}L{n(cx+(r+2.2)*math.cos(a))},{n(cy+(r+2.2)*math.sin(a))}" stroke="hsl(52 100% 64%)" stroke-width="1"/>'
    return dict(tige=s, tete=t, x=0, y=0)


def f_pohutukawa(rng):
    x, y = 100 + rng.uniform(-6, 6), 92
    s = tige(rng, x, y + 18, sorte="lance", nb=0, largeur=5, vert="#6b5a4a")
    for a in (-120, -60, 60, 120):
        s += feuille(x, y + 22, a + 180 + rng.uniform(-10, 10), "large", "#4f6e4f", "#c9d6c4", .9)
    t = ""
    for cx, cy in ((-20, 4), (20, 4), (0, -12), (-10, 14), (10, 14)):
        cx += rng.uniform(-4, 4)
        cy += rng.uniform(-4, 4)
        for k in range(26):
            a = 2 * math.pi * k / 26 + rng.uniform(-.1, .1)
            r = rng.uniform(16, 22)
            ex, ey = cx + r * math.cos(a), cy + r * math.sin(a) * .85
            t += f'<path d="M{n(cx)},{n(cy)}L{n(ex)},{n(ey)}" stroke="{teinte(rng, 354, 85, 42, 4, 5)}" stroke-width="1.3"/>'
            t += f'<circle cx="{n(ex)}" cy="{n(ey)}" r="1.4" fill="hsl(45 90% 55%)"/>'
        t += f'<circle cx="{n(cx)}" cy="{n(cy)}" r="3" fill="hsl(354 60% 32%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_tiare(rng):
    x, y = 100 + rng.uniform(-8, 8), 96
    s = tige(rng, x, y, sorte="grande", nb=2, largeur=4, vert="#246b3a", clair="#68a979")
    rot = rng.uniform(0, 50)
    nb = rng.choice([6, 7, 8])
    t = ""
    for i in range(nb):
        a = rot + 360 * i / nb
        t += (f'<g transform="rotate({n(a)}) translate(4,0) rotate(14)">'
              f'<path d="{petale(44, 10, "rond")}" fill="hsl(50 60% 97%)" stroke="hsl(50 25% 82%)" stroke-width=".8"/></g>')
    t += '<circle r="6.5" fill="hsl(48 80% 78%)"/><circle r="3" fill="hsl(45 90% 55%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_chardon(rng):
    x, y = 100 + rng.uniform(-8, 8), 96
    s = tige(rng, x, y + 16, sorte="lance", nb=3, largeur=4.5, vert="#5f7f5a", clair="#a9bfa3")
    h = 285 + rng.uniform(-10, 10)
    t = ""
    for i in range(46):
        a = math.radians(-165 + 150 * i / 45 + rng.uniform(-3, 3))
        L = rng.uniform(20, 30)
        t += (f'<path d="M0,2L{n(L*math.cos(a))},{n(2 + L*math.sin(a))}" stroke="{teinte(rng, h, 55, 58, 6, 8)}" '
              f'stroke-width="1.6" stroke-linecap="round"/>')
    t += f'<ellipse cx="0" cy="16" rx="17" ry="15" fill="#4f7a4a"/>'
    for i in range(16):
        a = 360 * i / 16
        t += f'<g transform="translate(0,16) rotate({n(a)})"><path d="{petale(26, 3, "pointu")}" fill="#6f9a5f"/></g>'
    for i in range(5):
        t += f'<path d="M{n(-14+i*7)},4L{n(-10+i*5)},28" stroke="#86ad74" stroke-width="1"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_anemone(rng):
    x, y = 100 + rng.uniform(-12, 12), 96
    s = tige(rng, x, y, sorte="etroite", nb=0, largeur=3, vert="#4d7f3c")
    for a in (-60, -20, 20, 60):
        s += feuille(x + (258 - y) * .02, y + 78, a + rng.uniform(-8, 8), "etroite", "#4d7f3c", "#8cbf74", .6)
    h, sa, l = rng.choice([(358, 85, 48), (358, 85, 48), (280, 55, 50), (330, 70, 62)])
    rot = rng.uniform(0, 60)
    t = '<g transform="scale(1 .92)">'
    t += anneau(rng, 6, 44, 22, "rond", lambda r: teinte(r, h, sa, l, 3, 4), rot, jit=6, trait=hsl(h, sa, l - 12))
    t += anneau(rng, 6, 14, 9, "rond", "hsl(0 0% 96%)", rot, jit=4)
    t += '<circle r="10" fill="#141018"/>'
    t += etamines(rng, 28, 16, "#2a2030", "#18121c", 1.6, .9)
    t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y)


def f_mugunghwa(rng):
    x, y = 100 + rng.uniform(-10, 10), 94
    s = tige(rng, x, y, sorte="ronde", nb=3, largeur=4, vert="#3f7a3e")
    h, sa, l = rng.choice([(300, 45, 82), (330, 60, 85), (50, 30, 96), (270, 40, 80)])
    t = anneau(rng, 5, 48, 26, "ondule", lambda r: teinte(r, h, sa, l, 4, 3), rng.uniform(0, 72),
               onde=.1, jit=5, trait=hsl(h, sa - 10, l - 12))
    t += anneau(rng, 5, 17, 9, "pointu", "hsl(345 75% 38%)", 0)
    t += '<path d="M0,0L6,-20" stroke="hsl(50 40% 92%)" stroke-width="3"/>'
    for i in range(8):
        t += f'<circle cx="{n(2 + i*0.6 + rng.uniform(-3,3))}" cy="{n(-8 - i*1.6)}" r="1.6" fill="hsl(48 90% 60%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_baobab(rng):
    x, y = 100 + rng.uniform(-6, 6), 100
    s = tige(rng, x, y + 10, sorte="large", nb=0, largeur=9, vert="#7a5c44", clair="#a8855f")
    for a in (-70, -35, 35, 70):
        s += feuille(x, y + 34, a + rng.uniform(-6, 6), "lance", "#4f7f3f", "#8fbf76", .8)
    t = ""
    for k, a in enumerate((-150, -110, -70, -30, 10)):
        aa = a + rng.uniform(-6, 6) + 90
        t += (f'<g transform="rotate({n(aa)})"><path d="{petale(44, 17, "ondule", .12, 8)}" fill="hsl(45 40% 95%)" '
              f'stroke="hsl(40 25% 80%)" stroke-width=".8"/></g>')
    for i in range(90):
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(6, 24)
        ex, ey = r * math.cos(a), 6 + r * math.sin(a) * .8
        t += f'<path d="M0,6L{n(ex)},{n(ey)}" stroke="hsl(45 30% 90%)" stroke-width=".8"/><circle cx="{n(ex)}" cy="{n(ey)}" r="1.2" fill="hsl(40 50% 75%)"/>'
    t += '<circle cx="0" cy="6" r="5" fill="hsl(330 40% 70%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def trompette(L, couleur, gorge):
    return (f'<path d="{petale(L, L*.34, "ondule", .35, 10)}" fill="{couleur}"/>'
            f'<path d="M0,0L0,{n(-L*.7)}" stroke="{gorge}" stroke-width="1.4"/>')


def f_ipe(rng):
    brun = "#6b5240"
    p0, p1, p2 = (100, 258), (88 + rng.uniform(-10, 10), 160), (100 + rng.uniform(-10, 10), 84)
    s = (f'<path d="M{n(p0[0])},{n(p0[1])}Q{n(p1[0])},{n(p1[1])} {n(p2[0])},{n(p2[1])}" stroke="{brun}" '
         f'stroke-width="6" fill="none" stroke-linecap="round"/>')
    t = ""
    for cx, cy, sc in ((p2[0], p2[1], 1), (p2[0] - 34, p2[1] + 40, .7), (p2[0] + 32, p2[1] + 30, .75)):
        if sc < 1:
            s += f'<path d="M{n((p2[0]+cx)/2)},{n(cy+24)}L{n(cx)},{n(cy)}" stroke="{brun}" stroke-width="3"/>'
        t += f'<g transform="translate({n(cx)},{n(cy)}) scale({sc})">'
        for i in range(9):
            a = -170 + 160 * i / 8 + rng.uniform(-8, 8)
            t += f'<g transform="rotate({n(a + 90)})">{trompette(rng.uniform(26, 34), teinte(rng, 50, 100, 55, 4, 5), "hsl(25 90% 45%)")}</g>'
        t += '<circle r="4" fill="hsl(40 60% 40%)"/></g>'
    return dict(tige=s, tete=t, x=0, y=0)


def f_cantuta(rng):
    vert, brun = "#4f7a3c", "#6b5a40"
    p0, p1, p2 = (70, 258), (60 + rng.uniform(-8, 8), 70), (150 + rng.uniform(-8, 8), 92)
    s = (f'<path d="M{n(p0[0])},{n(p0[1])}Q{n(p1[0])},{n(p1[1])} {n(p2[0])},{n(p2[1])}" stroke="{brun}" '
         f'stroke-width="4" fill="none"/>')
    t = ""
    for i in range(7):
        tt = .42 + .58 * i / 6
        x, y, ang = point_quad(p0, p1, p2, tt)
        s += feuille(x, y, ang + 90 + (55 if i % 2 else -55), "ronde", vert, "#9cc98a", .5)
        L = rng.uniform(34, 44)
        dx = rng.uniform(-4, 4)
        t += f'<path d="M{n(x)},{n(y)}L{n(x+dx)},{n(y+8)}" stroke="{vert}" stroke-width="1.4"/>'
        t += (f'<g transform="translate({n(x+dx)},{n(y+8)}) rotate(180)">'
              f'<path d="{petale(L, 6, "rond")}" fill="{teinte(rng, 345, 80, 45, 5, 5)}"/>'
              f'<path d="{petale(L*.45, 4.5, "rond")}" fill="hsl(48 95% 58%)"/>'
              f'<g transform="translate(0,{n(-L)})">'
              f'<path d="{petale(9, 7, "rond")}" transform="rotate(150)" fill="{teinte(rng, 345, 80, 50, 4, 4)}"/>'
              f'<path d="{petale(9, 7, "rond")}" transform="rotate(210)" fill="{teinte(rng, 345, 80, 50, 4, 4)}"/>'
              f'<path d="{petale(9, 7, "rond")}" transform="rotate(180)" fill="{teinte(rng, 345, 80, 54, 4, 4)}"/></g></g>')
    return dict(tige=s, tete=t, x=0, y=0)


def f_rose_mgouna(rng):
    d = f_rose_damas(rng, h0=345, l0=8)
    return d


def f_hibiscus_jaune(rng):
    return f_hibiscus(rng, couleurs=[(50, 100, 56), (46, 100, 54)])





# ---------------------------------------------------------------------------
# Fabriques : des familles de dessins qu'on décline en couleurs et en formes
# ---------------------------------------------------------------------------


def centre_svg(rng, c):
    if not c:
        return ""
    k = c[0]
    if k == "disque":            # ("disque", rayon, couleur, points)
        return disque_or(rng, c[1], int(c[1] * 5), c[2], c[3])
    if k == "cercle":            # ("cercle", rayon, couleur)
        return f'<circle r="{n(c[1])}" fill="{c[2]}"/>'
    if k == "etamines":          # ("etamines", nb, rayon, couleur, pointe, coeur)
        return etamines(rng, c[1], c[2], c[3], c[4], 1.6, .9) + f'<circle r="{n(c[2] * .35)}" fill="{c[5]}"/>'
    if k == "trompette":         # ("trompette", rayon, couleur, bord)
        r = c[1]
        s = f'<circle r="{n(r)}" fill="{c[3]}"/>'
        s += anneau(rng, 14, r * 1.15, r * .32, "rond", c[3], 0, jit=3)
        return s + f'<circle r="{n(r * .78)}" fill="{c[2]}"/><circle r="{n(r * .35)}" fill="hsl(40 80% 40%)"/>'
    return ""


def radiale(couches, centre=None, tige_kw=None, sy=1.0, y=92, taches=None, pistil=None):
    """Fleur vue de face : des anneaux de pétales et un cœur."""
    def f(rng):
        x, yy = 100 + rng.uniform(-10, 10), y + rng.uniform(-4, 4)
        kw = dict(sorte="lance", nb=2, largeur=4.5, vert="#3f7f3f")
        kw.update(tige_kw or {})
        s = tige(rng, x, yy, **kw)
        t = f'<g transform="scale(1 {sy})">'
        for (nb, L, W, forme, (h, sa, l), onde) in couches:
            t += anneau(rng, nb, L, W, forme, lambda r, h=h, sa=sa, l=l: teinte(r, h, sa, l, 4, 4),
                        rng.uniform(0, 360 / nb), onde=onde, jit=5, trait=hsl(h, sa, max(5, l - 14)))
        if taches:
            for i in range(26):
                a, rr = rng.uniform(0, 2 * math.pi), rng.uniform(16, 44)
                t += f'<circle cx="{n(rr*math.cos(a))}" cy="{n(rr*math.sin(a))}" r="{n(rng.uniform(1.6, 3.2))}" fill="{taches}"/>'
        if pistil:
            t += (f'<path d="M0,0Q10,-18 22,-40" stroke="{pistil}" stroke-width="2" fill="none"/>'
                  f'<circle cx="22" cy="-40" r="2.5" fill="{pistil}"/>')
        t += centre_svg(rng, centre) + "</g>"
        return dict(tige=s, tete=t, x=x, y=yy)
    return f


def clochettes(h, sa, l, nb=7, L=32, W=8, bout=None, vert="#4f7a3c", brin="#6b5a40", evase=True, rond=False):
    """Clochettes pendues à une branche en arc (muguet, copihue, kōwhai…)."""
    def f(rng):
        p0, p1, p2 = (70, 258), (60 + rng.uniform(-8, 8), 66), (150 + rng.uniform(-8, 8), 90)
        s = (f'<path d="M{n(p0[0])},{n(p0[1])}Q{n(p1[0])},{n(p1[1])} {n(p2[0])},{n(p2[1])}" '
             f'stroke="{brin}" stroke-width="3.5" fill="none"/>')
        s += feuille(70, 250, -30, "grande", vert, "#9cc98a", 1.1) + feuille(70, 250, 20, "grande", vert, "#9cc98a", .9)
        t = ""
        for i in range(nb):
            tt = .4 + .6 * i / max(1, nb - 1)
            x, y, ang = point_quad(p0, p1, p2, tt)
            dx = rng.uniform(-3, 3)
            LL = L * rng.uniform(.85, 1.05)
            t += f'<path d="M{n(x)},{n(y)}L{n(x+dx)},{n(y+8)}" stroke="{vert}" stroke-width="1.3"/>'
            t += f'<g transform="translate({n(x+dx)},{n(y+8)}) rotate(180)">'
            if rond:
                t += f'<circle cx="0" cy="{n(-LL*.45)}" r="{n(LL*.45)}" fill="{teinte(rng, h, sa, l, 4, 4)}"/>'
            else:
                t += f'<path d="{petale(LL, W, "rond")}" fill="{teinte(rng, h, sa, l, 4, 4)}"/>'
                t += f'<path d="{petale(LL*.5, W*.55, "rond")}" fill="{hsl(h, sa, min(95, l + 12))}"/>'
            if evase:
                c = bout or hsl(h, sa, min(95, l + 8))
                t += (f'<g transform="translate(0,{n(-LL*(0.9 if rond else 1))})">'
                      f'<path d="{petale(W*1.1, W*.8, "rond")}" transform="rotate(145)" fill="{c}"/>'
                      f'<path d="{petale(W*1.1, W*.8, "rond")}" transform="rotate(215)" fill="{c}"/>'
                      f'<path d="{petale(W*1.1, W*.8, "rond")}" transform="rotate(180)" fill="{c}"/></g>')
            t += "</g>"
        return dict(tige=s, tete=t, x=0, y=0)
    return f


def epi(h, sa, l, tiges=3, grain=4.8, vert="#6f8f5f", etages=9, h2=None):
    """Épis de petites fleurs serrées (bruyère, teuila…)."""
    def f(rng):
        s, t = "", ""
        for k, (dx, haut) in enumerate(((-26, 74), (0, 54), (26, 80))[:tiges] if tiges > 1 else ((0, 60),)):
            bx, hx, hy = 100 + dx * .3, 100 + dx + rng.uniform(-6, 6), haut + rng.uniform(-8, 8)
            s += (f'<path d="M{n(bx)},258Q{n((bx+hx)/2 + rng.uniform(-6,6))},{n((258+hy)/2)} {n(hx)},{n(hy+70)}" '
                  f'stroke="{vert}" stroke-width="2.8" fill="none"/><path d="M{n(hx)},{n(hy+70)}L{n(hx)},{n(hy)}" stroke="{vert}" stroke-width="2.2"/>')
            for j in range(etages):
                yy, r = hy + 66 - j * (66 / etages), grain - j * grain * .035
                for cote in (-1, 1):
                    t += f'<ellipse cx="{n(hx + cote*r*.8)}" cy="{n(yy)}" rx="{n(r)}" ry="{n(r*.85)}" fill="{teinte(rng, h, sa, l - j, 5, 5)}"/>'
                t += f'<ellipse cx="{n(hx)}" cy="{n(yy-2)}" rx="{n(r*.8)}" ry="{n(r*.7)}" fill="{teinte(rng, h2 if h2 is not None else h, sa, l + 8, 5, 4)}"/>'
        for i in range(5):
            s += feuille(100, 256, -60 + 30 * i + rng.uniform(-8, 8), "etroite", vert, "#b7c9b1", rng.uniform(.8, 1.1))
        return dict(tige=s, tete=t, x=0, y=0)
    return f


def grappe(h, sa, l, petales=5, nb=9, taille=.42, coeur=None, vert="#3f6f3f", brin="#6b5a40", forme="rond", feuilles="grande"):
    """Bouquet serré de petites fleurs (lilas, bougainvillier, flamboyant…)."""
    def f(rng):
        x, y = 100 + rng.uniform(-6, 6), 96
        s = tige(rng, x, y + 20, sorte="lance", nb=0, largeur=5, vert=brin)
        for a in range(-150, 151, 60):
            s += feuille(x, y + 22, a + 180 + rng.uniform(-8, 8), feuilles, vert, "#7fae7f", .85)
        pos = [(0, -22), (-24, -10), (24, -10), (-14, 10), (14, 10), (0, -2), (-32, 12), (32, 12), (0, 22), (-12, -26), (12, -26)][:nb]
        rng.shuffle(pos)
        pos.sort(key=lambda p: p[1])
        t = ""
        for px, py in pos:
            t += f'<g transform="translate({n(px + rng.uniform(-3,3))},{n(py + rng.uniform(-3,3))}) scale({taille})">'
            t += anneau(rng, petales, 40, 24 if petales < 5 else 20, forme, lambda r: teinte(r, h, sa, l, 5, 5),
                        rng.uniform(0, 72), trait=hsl(h, sa, l - 14))
            t += f'<circle r="7" fill="{coeur or hsl(h, sa, l - 22)}"/>'
            t += "</g>"
        return dict(tige=s, tete=t, x=x, y=y)
    return f


def f_strelitzia(rng):
    x, y = 96 + rng.uniform(-6, 6), 110
    s = tige(rng, x, y + 6, sorte="lance", nb=0, largeur=5, vert="#4f7f4a")
    s += feuille(100, 256, -28, "grande", "#3f7a45", "#8cc08a", 1.6) + feuille(100, 256, 32, "grande", "#3f7a45", "#8cc08a", 1.4)
    t = '<path d="M-6,4C20,-4 52,-2 70,8C50,14 18,14 -6,10Z" fill="#3f6f4a"/>'
    t += '<path d="M-2,6C24,2 50,4 66,9" stroke="#b8504a" stroke-width="2" fill="none"/>'
    for a in (-80, -62, -44, -26):
        t += f'<g transform="translate(14,2) rotate({n(a + rng.uniform(-5,5))})"><path d="{petale(rng.uniform(44, 54), 6, "pointu")}" fill="{teinte(rng, 30, 100, 55, 4, 5)}"/></g>'
    t += f'<g transform="translate(18,2) rotate(-50)"><path d="{petale(42, 4, "pointu")}" fill="hsl(235 70% 50%)"/></g>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_iris(rng, h0=265, s0=55, l0=55):
    x, y = 100 + rng.uniform(-8, 8), 96
    s = tige(rng, x, y + 10, sorte="etroite", nb=0, largeur=4, vert="#4f7f5a")
    for a in (-16, -4, 10):
        s += feuille(100, 258, a + rng.uniform(-4, 4), "etroite", "#4f7f5a", "#9ac0a0", 2.2)
    h = h0 + rng.uniform(-8, 8)
    t = ""
    for a in (-120, 120, 180):                                   # 3 pétales tombants
        t += (f'<g transform="translate(0,8) rotate({n(a + rng.uniform(-6,6))})"><path d="{petale(46, 20, "ondule", .12, 9)}" fill="{hsl(h, s0, l0)}" stroke="{hsl(h, s0, l0-14)}" stroke-width=".7"/>'
              f'<path d="{petale(26, 5, "rond")}" fill="hsl(48 95% 62%)"/></g>')
    for a in (-25, 0, 25):                                       # 3 pétales dressés
        t += f'<g transform="rotate({n(a + rng.uniform(-5,5))})"><path d="{petale(44, 14, "ondule", .1, 9)}" fill="{hsl(h, s0 - 10, min(92, l0 + 14))}" stroke="{hsl(h, s0, l0)}" stroke-width=".7"/></g>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_jonquille(rng):
    x, y = 100 + rng.uniform(-10, 10), 96
    s = tige(rng, x, y, sorte="etroite", nb=2, largeur=4, vert="#4f8a43")
    t = anneau(rng, 6, 44, 15, "pointu", lambda r: teinte(r, 52, 95, 78, 3, 4), rng.uniform(0, 60), jit=5, trait="hsl(50 70% 60%)")
    t += centre_svg(rng, ("trompette", 15, "hsl(40 100% 52%)", "hsl(35 100% 58%)"))
    return dict(tige=s, tete=t, x=x, y=y)


def f_sturt(rng):
    p0, p1, p2 = (100, 258), (80 + rng.uniform(-8, 8), 180), (100 + rng.uniform(-8, 8), 118)
    s = (f'<path d="M{n(p0[0])},{n(p0[1])}Q{n(p1[0])},{n(p1[1])} {n(p2[0])},{n(p2[1])}" stroke="#7f9a7a" stroke-width="4" fill="none"/>')
    for t_ in (.3, .5, .7):
        x, y, a = point_quad(p0, p1, p2, t_)
        s += feuille(x, y, a + 90 + 60, "ronde", "#8fa88a", "#c8d6c4", .8) + feuille(x, y, a + 90 - 60, "ronde", "#8fa88a", "#c8d6c4", .8)
    t = ""
    for i, a in enumerate((-120, -60, 0, 60, 120, 180)):
        aa = math.radians(a - 90)
        cx, cy = p2[0] + 30 * math.cos(aa), p2[1] - 10 + 26 * math.sin(aa)
        t += f'<path d="M{n(p2[0])},{n(p2[1]-10)}L{n(cx)},{n(cy)}" stroke="#7f9a7a" stroke-width="1.5"/>'
        t += (f'<g transform="translate({n(cx)},{n(cy)}) rotate({n(a)})">'
              f'<path d="{petale(26, 12, "pointu")}" fill="{teinte(rng, 356, 90, 47, 3, 4)}"/>'
              f'<path d="{petale(22, 7, "pointu")}" transform="rotate(180)" fill="{teinte(rng, 356, 90, 42, 3, 4)}"/>'
              f'<ellipse cx="0" cy="-2" rx="5" ry="6" fill="#140c10"/></g>')
    return dict(tige=s, tete=t, x=0, y=0)


def f_ceibo(rng):
    x, y = 100 + rng.uniform(-6, 6), 96
    s = tige(rng, x, y + 20, sorte="lance", nb=3, largeur=5, vert="#4f6f3f")
    t = ""
    for i in range(9):
        a = -150 + 300 * i / 8 + rng.uniform(-8, 8)
        t += (f'<g transform="rotate({n(a)}) translate(0,-10)"><path d="{petale(rng.uniform(30, 38), 9, "rond")}" '
              f'fill="{teinte(rng, 356, 80, 48, 4, 5)}" stroke="hsl(356 70% 36%)" stroke-width=".6"/></g>')
    t += '<circle r="8" fill="hsl(356 60% 34%)"/>'
    return dict(tige=s, tete=t, x=x, y=y)


def f_rafflesia(rng):
    sol = '<ellipse cx="100" cy="244" rx="90" ry="14" fill="#3b2a1e"/>'
    s = '<path d="M30,246q30,-12 60,-4" stroke="#5a4a30" stroke-width="5" fill="none"/>'
    x, y = 100 + rng.uniform(-6, 6), 200
    t = '<g transform="scale(1 .5)">'
    t += anneau(rng, 5, 72, 34, "rond", lambda r: teinte(r, 8, 75, 42, 3, 4), rng.uniform(0, 72), jit=4, trait="hsl(8 70% 30%)")
    for i in range(40):
        a, rr = rng.uniform(0, 2 * math.pi), rng.uniform(26, 66)
        t += f'<circle cx="{n(rr*math.cos(a))}" cy="{n(rr*math.sin(a))}" r="{n(rng.uniform(2.5, 5))}" fill="hsl(30 40% 88%)"/>'
    t += '<circle r="26" fill="hsl(8 60% 30%)"/><circle r="20" fill="hsl(8 50% 16%)"/>'
    t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y, sol=sol)


# ---------------------------------------------------------------------------
# Le catalogue : une fleur par pays, cinq régions du monde
# ---------------------------------------------------------------------------

CATALOGUE = [
    # Europe
    dict(id="coquelicot", nom="Coquelicot", latin="Papaver rhoeas", pays="France", region="Europe",
         fait="Ses graines peuvent dormir des dizaines d’années dans le sol et refleurir dès que la terre est retournée.",
         dessin=f_coquelicot),
    dict(id="tulipe", nom="Tulipe", latin="Tulipa gesneriana", pays="Pays-Bas", region="Europe",
         fait="Venue de Turquie et d’Asie centrale, elle a déclenché au XVIIe siècle la « tulipomanie », première bulle spéculative connue.",
         dessin=f_tulipe),
    dict(id="edelweiss", nom="Edelweiss", latin="Leontopodium nivale", pays="Suisse", region="Europe",
         fait="Ses « pétales » sont des bractées couvertes de poils laineux qui la protègent du froid et des UV en altitude.",
         dessin=f_edelweiss),
    dict(id="lavande", nom="Lavande", latin="Lavandula angustifolia", pays="Bulgarie", region="Europe",
         fait="La Bulgarie est l’un des tout premiers producteurs mondiaux d’huile essentielle de lavande.",
         dessin=f_lavande),
    dict(id="tournesol", nom="Tournesol", latin="Helianthus annuus", pays="Ukraine", region="Europe",
         fait="Fleur emblématique de l’Ukraine, originaire d’Amérique du Nord. Ses graines s’enroulent selon la spirale d’or.",
         dessin=f_tournesol),
    # Asie
    dict(id="sakura", nom="Cerisier du Japon", latin="Prunus serrulata", pays="Japon", region="Asie",
         fait="Le hanami, la contemplation des cerisiers en fleurs, rassemble les Japonais chaque printemps depuis plus de mille ans.",
         dessin=f_sakura),
    dict(id="lotus", nom="Lotus sacré", latin="Nelumbo nucifera", pays="Inde", region="Asie",
         fait="Fleur nationale de l’Inde. Ses feuilles déperlantes restent toujours propres : c’est « l’effet lotus ».",
         dessin=f_lotus),
    dict(id="chrysantheme", nom="Chrysanthème", latin="Chrysanthemum morifolium", pays="Chine", region="Asie",
         fait="Cultivé en Chine depuis plus de 2 500 ans, il y symbolise l’automne et la longévité.",
         dessin=f_chrysantheme),
    dict(id="rose", nom="Rose de Damas", latin="Rosa × damascena", pays="Iran", region="Asie",
         fait="À Kashan, on distille l’eau de rose depuis des siècles ; il faut plusieurs tonnes de pétales pour un seul kilo d’essence.",
         dessin=f_rose_damas),
    dict(id="rhododendron", nom="Rhododendron arborescent", latin="Rhododendron arboreum", pays="Népal", region="Asie",
         fait="Le « lali gurans », fleur nationale du Népal, est un arbre qui couvre de rouge les flancs de l’Himalaya au printemps.",
         dessin=f_rhododendron),
    dict(id="hibiscus", nom="Hibiscus", latin="Hibiscus rosa-sinensis", pays="Malaisie", region="Asie",
         fait="La « bunga raya » est la fleur nationale de la Malaisie ; ses cinq pétales évoquent les cinq principes du pays.",
         dessin=f_hibiscus),
    dict(id="frangipanier", nom="Frangipanier", latin="Plumeria", pays="Laos", region="Asie",
         fait="Le « dok champa », fleur nationale du Laos, orne les temples et les colliers de bienvenue.",
         dessin=f_frangipanier),
    # Afrique
    dict(id="protea", nom="Protée royale", latin="Protea cynaroides", pays="Afrique du Sud", region="Afrique",
         fait="Fleur nationale sud-africaine : sa tête peut dépasser 25 cm et la plante repousse après les incendies du fynbos.",
         dessin=f_protea),
    dict(id="lotus-bleu", nom="Lotus bleu", latin="Nymphaea caerulea", pays="Égypte", region="Afrique",
         fait="Sacré pour les anciens Égyptiens : il s’ouvre le matin et se referme le soir, image du soleil qui renaît.",
         dessin=f_lotus_bleu),
    dict(id="glorieuse", nom="Glorieuse", latin="Gloriosa superba", pays="Zimbabwe", region="Afrique",
         fait="Le « lis de flamme », fleur nationale du Zimbabwe, est superbe mais très toxique.",
         dessin=f_glorieuse),
    # Amériques
    dict(id="dahlia", nom="Dahlia", latin="Dahlia pinnata", pays="Mexique", region="Amériques",
         fait="Fleur nationale du Mexique depuis 1963 ; les Aztèques en cultivaient déjà les tubercules.",
         dessin=f_dahlia),
    dict(id="cattleya", nom="Orchidée de Noël", latin="Cattleya trianae", pays="Colombie", region="Amériques",
         fait="Fleur nationale de la Colombie, elle porte le nom du botaniste colombien José Jerónimo Triana.",
         dessin=f_cattleya),
    dict(id="passiflore", nom="Passiflore", latin="Passiflora caerulea", pays="Paraguay", region="Amériques",
         fait="Le « mburucuyá » en guarani : sa couronne de filaments en fait l’une des fleurs les plus étonnantes.",
         dessin=f_passiflore),
    dict(id="trille", nom="Trille blanc", latin="Trillium grandiflorum", pays="Canada (Ontario)", region="Amériques",
         fait="Emblème de l’Ontario. Tout va par trois : trois feuilles, trois sépales, trois pétales.",
         dessin=f_trille),
    # Océanie
    dict(id="mimosa", nom="Mimosa doré", latin="Acacia pycnantha", pays="Australie", region="Océanie",
         fait="Emblème floral de l’Australie, fêté chaque 1er septembre lors du Wattle Day.",
         dessin=f_mimosa),
    dict(id="pohutukawa", nom="Pōhutukawa", latin="Metrosideros excelsa", pays="Nouvelle-Zélande", region="Océanie",
         fait="Surnommé « l’arbre de Noël » néo-zélandais : il se couvre de pompons rouges en décembre.",
         dessin=f_pohutukawa),
    dict(id="tiare", nom="Tiaré", latin="Gardenia taitensis", pays="Polynésie française", region="Océanie",
         fait="Symbole de Tahiti, on la porte à l’oreille ; elle parfume aussi le monoï.",
         dessin=f_tiare),
    # Nouvelles venues
    dict(id="chardon", nom="Chardon", latin="Onopordum acanthium", pays="Écosse", region="Europe",
         fait="Selon la légende, un Viking marcha pieds nus sur un chardon : son cri réveilla les Écossais, sauvés de l’attaque.",
         dessin=f_chardon),
    dict(id="anemone", nom="Anémone couronnée", latin="Anemone coronaria", pays="Israël", region="Asie",
         fait="Élue fleur nationale d’Israël en 2013, elle couvre de rouge les collines du Néguev à la fin de l’hiver.",
         dessin=f_anemone),
    dict(id="mugunghwa", nom="Mugunghwa", latin="Hibiscus syriacus", pays="Corée du Sud", region="Asie",
         fait="Son nom veut dire « fleur éternelle » : chaque fleur ne vit qu’un jour, mais l’arbuste fleurit tout l’été.",
         dessin=f_mugunghwa),
    dict(id="baobab", nom="Fleur de baobab", latin="Adansonia grandidieri", pays="Madagascar", region="Afrique",
         fait="Ses grandes fleurs blanches s’ouvrent au crépuscule et ne durent qu’une seule nuit.",
         dessin=f_baobab),
    dict(id="rose-mgouna", nom="Rose de M’Gouna", latin="Rosa × damascena", pays="Maroc", region="Afrique",
         fait="Chaque mois de mai, Kelaât M’Gouna fête la récolte des roses dans la « vallée des roses ».",
         dessin=f_rose_mgouna),
    dict(id="ipe", nom="Ipê jaune", latin="Handroanthus albus", pays="Brésil", region="Amériques",
         fait="Fleur nationale du Brésil depuis 1961 : l’arbre perd ses feuilles puis se couvre entièrement d’or.",
         dessin=f_ipe),
    dict(id="cantuta", nom="Cantuta", latin="Cantua buxifolia", pays="Pérou", region="Amériques",
         fait="Fleur sacrée des Incas, emblème du Pérou et de la Bolivie ; ses clochettes nourrissent les colibris.",
         dessin=f_cantuta),
    dict(id="maohauhele", nom="Ma’o hau hele", latin="Hibiscus brackenridgei", pays="Hawaï", region="Océanie",
         fait="Hibiscus jaune, fleur officielle de l’État d’Hawaï, aujourd’hui menacé d’extinction dans la nature.",
         dessin=f_hibiscus_jaune),
    # Catalogue élargi (v7)
    dict(id="bleuet", nom="Bleuet", latin="Centaurea cyanus", pays="Estonie", region="Europe",
         fait="Fleur nationale de l’Estonie ; en France, il est aussi le symbole du souvenir des soldats de 1914-1918.",
         dessin=radiale([(14, 40, 7, "fin", (222, 80, 56), 0), (10, 20, 5, "fin", (232, 70, 40), 0)],
                        ("cercle", 7, "hsl(250 50% 28%)"), dict(sorte="etroite", nb=2, largeur=3.5, vert="#6f9a7a"))),
    dict(id="rose-tudor", nom="Rose Tudor", latin="Rosa gallica", pays="Angleterre", region="Europe",
         fait="La rose Tudor réunit la rose rouge des Lancastre et la rose blanche des York après la guerre des Deux-Roses (1485).",
         dessin=lambda r: f_rose_damas(r, h0=355, l0=-10)),
    dict(id="jonquille", nom="Jonquille", latin="Narcissus pseudonarcissus", pays="Pays de Galles", region="Europe",
         fait="Les Gallois la portent à la boutonnière le 1er mars, jour de la Saint-David, leur saint patron.",
         dessin=f_jonquille),
    dict(id="iris-florence", nom="Iris de Florence", latin="Iris florentina", pays="Italie", region="Europe",
         fait="Le lys rouge de Florence est en réalité un iris ; sa racine séchée sent la violette et sert en parfumerie.",
         dessin=lambda r: f_iris(r, h0=255, s0=35, l0=80)),
    dict(id="oeillet", nom="Œillet", latin="Dianthus caryophyllus", pays="Espagne", region="Europe",
         fait="L’œillet rouge accompagne les fêtes et le flamenco espagnols ; son nom latin signifie « fleur divine ».",
         dessin=radiale([(10, 40, 14, "ondule", (352, 82, 46), .35), (8, 28, 12, "ondule", (350, 80, 52), .35),
                         (6, 16, 9, "ondule", (348, 75, 58), .3)], None,
                        dict(sorte="etroite", nb=2, largeur=3.5, vert="#6f9a8a"))),
    dict(id="muguet", nom="Muguet", latin="Convallaria majalis", pays="Finlande", region="Europe",
         fait="Fleur nationale de la Finlande depuis 1967 ; en France, on l’offre le 1er mai pour porter bonheur.",
         dessin=clochettes(60, 20, 94, nb=7, L=20, W=9, rond=True, vert="#3f7f4a", brin="#4f8f4a")),
    dict(id="marguerite", nom="Marguerite", latin="Leucanthemum vulgare", pays="Danemark", region="Europe",
         fait="Fleur officieuse du Danemark, clin d’œil à la reine Margrethe II dont elle porte le prénom.",
         dessin=radiale([(22, 44, 6, "encoche", (60, 15, 96), 0)], ("disque", 12, "hsl(45 95% 50%)", "hsl(35 90% 40%)"))),
    dict(id="bruyere", nom="Bruyère", latin="Calluna vulgaris", pays="Norvège", region="Europe",
         fait="Élue fleur nationale de la Norvège en 1976, elle colore de mauve les landes à la fin de l’été.",
         dessin=epi(310, 45, 62, tiges=3, grain=4.2, vert="#5f7f4f")),
    dict(id="campanule", nom="Campanule", latin="Campanula rotundifolia", pays="Suède", region="Europe",
         fait="Ses clochettes bleues tremblent au moindre souffle de vent ; elle fleurit jusqu’au cercle polaire.",
         dessin=clochettes(228, 60, 62, nb=5, L=30, W=12, vert="#5f8f5a")),
    dict(id="dryade", nom="Dryade à huit pétales", latin="Dryas octopetala", pays="Islande", region="Europe",
         fait="Fleur nationale de l’Islande depuis 2004, elle tapisse les sols pauvres et froids de la toundra.",
         dessin=radiale([(8, 38, 13, "rond", (55, 20, 95), 0)], ("disque", 11, "hsl(48 95% 52%)", "hsl(40 80% 38%)"),
                        dict(sorte="ronde", nb=3, largeur=3.5, vert="#4f6f3f"), y=110)),
    # Asie
    dict(id="prunier", nom="Fleur de prunier", latin="Prunus mume", pays="Taïwan", region="Asie",
         fait="Le prunier fleurit au cœur de l’hiver : il symbolise la persévérance face à l’adversité.",
         dessin=radiale([(5, 36, 20, "rond", (345, 60, 84), 0)],
                        ("etamines", 22, 16, "hsl(345 40% 70%)", "hsl(48 95% 58%)", "hsl(345 60% 50%)"),
                        dict(sorte="ronde", nb=0, largeur=6, vert="#5a3f2f"))),
    dict(id="sampaguita", nom="Sampaguita", latin="Jasminum sambac", pays="Philippines", region="Asie",
         fait="Fleur nationale des Philippines depuis 1934 ; on l’enfile en guirlandes pour accueillir les invités.",
         dessin=radiale([(8, 34, 10, "rond", (60, 10, 97), 0), (6, 20, 8, "rond", (60, 15, 92), 0)],
                        ("cercle", 4, "hsl(50 50% 75%)"), dict(sorte="large", nb=3, largeur=4, vert="#2f6f3a"))),
    dict(id="vanda", nom="Vanda Miss Joaquim", latin="Papilionanthe Miss Joaquim", pays="Singapour", region="Asie",
         fait="Hybride né à Singapour, choisi comme fleur nationale en 1981 pour sa vigueur et sa floraison continue.",
         dessin=lambda r: f_cattleya(r, h0=320, s0=50, l0=6)),
    dict(id="tulipe-turque", nom="Tulipe", latin="Tulipa", pays="Turquie", region="Asie",
         fait="Au XVIIIe siècle, l’Empire ottoman a connu « l’ère des tulipes », tant la fleur était à la mode à Istanbul.",
         dessin=lambda r: f_tulipe(r, couleurs=[(356, 85, 46), (5, 85, 50)])),
    dict(id="pavot-bleu", nom="Pavot bleu", latin="Meconopsis gakyidiana", pays="Bhoutan", region="Asie",
         fait="Fleur nationale du Bhoutan, il pousse au-dessus de 3 500 m d’altitude, au bord des neiges.",
         dessin=lambda r: f_coquelicot(r, h0=212, s0=65, l0=64, coeur="hsl(48 90% 58%)")),
    dict(id="nil-manel", nom="Nénuphar bleu", latin="Nymphaea nouchali", pays="Sri Lanka", region="Asie",
         fait="Le « nil manel » est la fleur nationale du Sri Lanka et apparaît dans la poésie bouddhiste.",
         dessin=lambda r: f_lotus_bleu(r, h0=235, s0=55)),
    dict(id="shapla", nom="Shapla", latin="Nymphaea pubescens", pays="Bangladesh", region="Asie",
         fait="Fleur nationale du Bangladesh : elle figure sur l’emblème du pays, posée sur l’eau.",
         dessin=lambda r: f_lotus_bleu(r, h0=330, s0=10)),
    dict(id="ratchaphruek", nom="Ratchaphruek", latin="Cassia fistula", pays="Thaïlande", region="Asie",
         fait="Ses grappes jaunes rappellent le lundi, jour de naissance du roi Rama IX, d’où son rôle de fleur nationale.",
         dessin=clochettes(50, 95, 58, nb=10, L=16, W=8, rond=True, vert="#4f7a3c", brin="#7a6a40")),
    dict(id="rafflesia", nom="Rafflesia", latin="Rafflesia arnoldii", pays="Indonésie", region="Asie",
         fait="La plus grande fleur du monde (jusqu’à un mètre) n’a ni tige ni feuilles et sent la viande avariée pour attirer les mouches.",
         dessin=f_rafflesia),
    # Afrique
    dict(id="strelitzia", nom="Oiseau de paradis", latin="Strelitzia reginae", pays="Afrique du Sud", region="Afrique",
         fait="Les souimangas se posent sur son « bec » : leurs pattes se couvrent alors de pollen.",
         dessin=f_strelitzia),
    dict(id="rose-desert", nom="Rose du désert", latin="Adenium obesum", pays="Kenya", region="Afrique",
         fait="Son tronc renflé stocke l’eau, ce qui lui permet de fleurir en pleine saison sèche.",
         dessin=radiale([(5, 40, 18, "rond", (340, 75, 60), 0)], ("trompette", 9, "hsl(340 60% 40%)", "hsl(345 70% 82%)"),
                        dict(sorte="ronde", nb=2, largeur=9, vert="#7a6a5a"))),
    dict(id="flamboyant", nom="Flamboyant", latin="Delonix regia", pays="Madagascar", region="Afrique",
         fait="Originaire de Madagascar, cet arbre se couvre de fleurs rouge vif ; on le plante aujourd’hui sous tous les tropiques.",
         dessin=grappe(5, 90, 52, petales=5, nb=9, taille=.45, coeur="hsl(45 90% 60%)", forme="encoche")),
    dict(id="tulipier-gabon", nom="Tulipier du Gabon", latin="Spathodea campanulata", pays="Gabon", region="Afrique",
         fait="Ses coupes orange retiennent l’eau de pluie, où viennent boire les oiseaux.",
         dessin=grappe(18, 95, 52, petales=5, nb=7, taille=.5, coeur="hsl(45 90% 55%)", forme="ondule")),
    dict(id="meskel", nom="Marguerite de Meskel", latin="Bidens macroptera", pays="Éthiopie", region="Afrique",
         fait="Elle dore les collines éthiopiennes en septembre, au moment de la fête chrétienne de Meskel.",
         dessin=radiale([(8, 40, 13, "encoche", (50, 95, 55), 0)], ("disque", 10, "hsl(35 80% 35%)", "hsl(30 70% 22%)"))),
    dict(id="jasmin", nom="Jasmin", latin="Jasminum officinale", pays="Tunisie", region="Afrique",
         fait="En Tunisie, on offre le « machmoum », un petit bouquet de jasmin que les hommes portent à l’oreille.",
         dessin=grappe(60, 10, 96, petales=5, nb=8, taille=.38, coeur="hsl(50 40% 80%)", forme="pointu", feuilles="lance")),
    dict(id="violette-africaine", nom="Violette africaine", latin="Saintpaulia ionantha", pays="Tanzanie", region="Afrique",
         fait="Originaire des monts Usambara en Tanzanie, elle est devenue une plante d’intérieur partout dans le monde.",
         dessin=grappe(270, 55, 55, petales=5, nb=6, taille=.5, coeur="hsl(50 95% 55%)", feuilles="ronde")),
    # Amériques
    dict(id="rose-usa", nom="Rose", latin="Rosa", pays="États-Unis", region="Amériques",
         fait="La rose est devenue la fleur nationale des États-Unis en 1986, par une loi signée par Ronald Reagan.",
         dessin=lambda r: f_rose_damas(r, h0=350, l0=-4)),
    dict(id="pavot-californie", nom="Pavot de Californie", latin="Eschscholzia californica", pays="Californie (États-Unis)", region="Amériques",
         fait="Emblème de la Californie : ses fleurs orange se referment le soir et par temps couvert.",
         dessin=lambda r: f_coquelicot(r, h0=30, s0=95, l0=55, coeur="hsl(40 95% 45%)")),
    dict(id="iris-versicolore", nom="Iris versicolore", latin="Iris versicolor", pays="Québec (Canada)", region="Amériques",
         fait="Emblème floral du Québec depuis 1999 ; il pousse au bord de l’eau et rappelle la fleur de lys.",
         dessin=f_iris),
    dict(id="ceibo", nom="Ceibo", latin="Erythrina crista-galli", pays="Argentine", region="Amériques",
         fait="Fleur nationale de l’Argentine et de l’Uruguay, cet arbre aime les rives des fleuves.",
         dessin=f_ceibo),
    dict(id="copihue", nom="Copihue", latin="Lapageria rosea", pays="Chili", region="Amériques",
         fait="Fleur nationale du Chili, cette liane des forêts du sud porte de grandes clochettes cireuses.",
         dessin=clochettes(352, 80, 48, nb=4, L=40, W=13, vert="#3f6f3a")),
    dict(id="mariposa", nom="Mariposa", latin="Hedychium coronarium", pays="Cuba", region="Amériques",
         fait="Fleur nationale de Cuba : les femmes y cachaient des messages pendant les guerres d’indépendance.",
         dessin=radiale([(4, 44, 20, "encoche", (60, 10, 97), 0)], None,
                        dict(sorte="grande", nb=2, largeur=4.5, vert="#3f7f3f"), pistil="hsl(50 40% 85%)")),
    dict(id="monja-blanca", nom="Monja blanca", latin="Lycaste skinneri f. alba", pays="Guatemala", region="Amériques",
         fait="Cette orchidée blanche, la « nonne blanche », est la fleur nationale du Guatemala depuis 1934.",
         dessin=lambda r: f_cattleya(r, h0=60, s0=8, l0=30)),
    dict(id="bougainvillier", nom="Bougainvillier", latin="Bougainvillea", pays="Grenade", region="Amériques",
         fait="Ce qui est coloré, ce sont les bractées : les vraies fleurs sont les petits tubes blancs au centre.",
         dessin=grappe(318, 75, 52, petales=3, nb=9, taille=.45, coeur="hsl(55 30% 92%)")),
    dict(id="gaiac", nom="Lignum vitae", latin="Guaiacum officinale", pays="Jamaïque", region="Amériques",
         fait="Fleur nationale de la Jamaïque ; son bois est si dense qu’il coule dans l’eau.",
         dessin=grappe(222, 65, 62, petales=5, nb=11, taille=.32, coeur="hsl(48 90% 55%)")),
    # Océanie
    dict(id="waratah", nom="Waratah", latin="Telopea speciosissima", pays="Australie", region="Océanie",
         fait="Emblème de la Nouvelle-Galles du Sud depuis 1962 ; son nom vient de la langue des Eora.",
         dessin=lambda r: f_protea(r, h0=355, s0=80, l0=-15)),
    dict(id="kowhai", nom="Kōwhai", latin="Sophora microphylla", pays="Nouvelle-Zélande", region="Océanie",
         fait="Ses clochettes jaunes nourrissent le tui et d’autres oiseaux au sortir de l’hiver.",
         dessin=clochettes(50, 95, 55, nb=7, L=30, W=7, evase=False, vert="#6f8f3a")),
    dict(id="sturt", nom="Fleur de Sturt", latin="Swainsona formosa", pays="Australie", region="Océanie",
         fait="Emblème de l’Australie-Méridionale : rouge vif avec un « œil » noir brillant au centre.",
         dessin=f_sturt),
    dict(id="tagimoucia", nom="Tagimoucia", latin="Medinilla waterhousei", pays="Fidji", region="Océanie",
         fait="Elle ne pousse que sur l’île de Taveuni ; la légende dit que ses fleurs sont les larmes d’une princesse.",
         dessin=clochettes(352, 85, 45, nb=8, L=24, W=8, bout="hsl(0 0% 97%)", vert="#3f6f3f")),
    dict(id="teuila", nom="Teuila", latin="Alpinia purpurata", pays="Samoa", region="Océanie",
         fait="Fleur nationale des Samoa ; elle donne son nom au grand festival Teuila chaque septembre à Apia.",
         dessin=epi(350, 80, 48, tiges=1, grain=7, vert="#3f7f3f", etages=8)),
]

REGIONS = ["Europe", "Asie", "Afrique", "Amériques", "Océanie"]


def dessiner(espece, graine):
    """Renvoie le SVG complet d'une fleur pour une graine donnée."""
    rng = random.Random(f"{espece['id']}-{graine}")
    d = espece["dessin"](rng)
    defs = f"<defs>{d['defs']}</defs>" if d.get("defs") else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 260" class="fleur">'
            f'{defs}{d.get("sol", "")}<g class="tige">{d["tige"]}</g>'
            f'<g transform="translate({n(d["x"])},{n(d["y"])})"><g class="tete">{d["tete"]}</g></g></svg>')


# ---------------------------------------------------------------------------
# Icône PNG (sans bibliothèque) pour l'écran d'accueil
# ---------------------------------------------------------------------------


def icone_png(taille):
    fond = (34, 66, 52)
    rose = (238, 96, 140)
    rose2 = (250, 170, 196)
    jaune = (255, 204, 64)
    lignes = []
    c = taille / 2
    R = taille * .4
    for y in range(taille):
        ligne = bytearray([0])
        for x in range(taille):
            dx, dy = x - c + .5, y - c + .5
            r = math.hypot(dx, dy)
            a = math.atan2(dy, dx)
            bord = R * (.55 + .45 * abs(math.cos(2.5 * a)))
            if r < R * .2:
                p = jaune
            elif r < bord * .55:
                p = rose2
            elif r < bord:
                p = rose
            else:
                p = fond
            ligne += bytes(p)
        lignes.append(bytes(ligne))
    brut = b"".join(lignes)

    def bloc(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xffffffff)

    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", taille, taille, 8, 2, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(brut, 9)) + bloc(b"IEND", b""))


# ---------------------------------------------------------------------------
# La page Web
# ---------------------------------------------------------------------------

PAGE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Flower World</title>
<meta name="claude:search" content="Flower World : un jardin de __NB__ fleurs de __NBPAYS__ pays où chaque fleur se construit caractère par caractère en art ASCII coloré, dans l’esprit d’un terminal Python. On plante, on touche le sol pour semer, on ouvre l’herbier avec recherche et favoris, on joue au quiz des pays, on change l’ambiance jour ou nuit, pluie ou automne, et on invente sa propre fleur. Application plein écran sombre avec barre d’onglets.">
<meta name="theme-color" content="#06090d">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Flower World">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icone-180.png">
<link rel="icon" href="icone-180.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;800&display=swap">
<style>
/* =========================================================
   Flower World · design v9
   Grille de 4 px · contrôles de 40 px · pastilles de 36 px
   ========================================================= */
:root{color-scheme:dark;
 --bg:#04060a;--app:#06090d;--s1:#0b0f15;--s2:#10151d;--s3:#161d27;--code:#05080c;
 --line:#1b222c;--line2:#29323e;--ink:#e8edf2;--ink2:#b2bcc7;--mute:#6f7b89;
 --vert:#3fb950;--vert2:#56d364;--jaune:#e3b341;--bleu:#79c0ff;--violet:#d2a8ff;--rose:#ff7b72;--orange:#ffa657;--fleur:#f778ba;
 --r1:10px;--r2:14px;--r3:20px;--h:40px;--pil:36px;
 --st:env(safe-area-inset-top,0px);--sb:env(safe-area-inset-bottom,0px);--sl:env(safe-area-inset-left,0px);--sr:env(safe-area-inset-right,0px)}
*{box-sizing:border-box;min-width:0;-webkit-tap-highlight-color:transparent}
html,body{margin:0;height:100%;background:var(--bg)}
body{color:var(--ink);font:14px/1.5 "JetBrains Mono",ui-monospace,Menlo,Consolas,"Courier New",monospace;overflow:hidden;-webkit-font-smoothing:antialiased}
button,input,select{font:inherit;color:inherit;margin:0}
button{cursor:pointer;-webkit-appearance:none;appearance:none}
button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--jaune);outline-offset:2px}
[hidden]{display:none!important}
.feuille:focus,#menu:focus{outline:none}
.k{color:var(--rose)}.f{color:var(--bleu)}.s{color:var(--jaune)}.c{color:var(--mute)}.v{color:var(--violet)}.o{color:var(--orange)}.ok{color:var(--vert)}
.ic{width:20px;height:20px;flex:none;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;display:block}
.ib{width:var(--h);height:var(--h);display:grid;place-items:center;padding:0;border:1px solid var(--line);border-radius:var(--r1);background:var(--s1);color:var(--ink2);transition:border-color .15s,color .15s,background .15s}
.ib:hover{border-color:var(--line2);color:var(--ink);background:var(--s2)}

/* ---------- cadre de l'appli ---------- */
.app{position:relative;display:flex;flex-direction:column;height:100vh;height:100dvh;max-width:1240px;margin:0 auto;background:var(--app);overflow:hidden}

/* ---------- en-tête : ambiance | marque centrée | menu ---------- */
.haut{flex:none;display:grid;grid-template-columns:var(--h) 1fr var(--h);align-items:center;gap:12px;
 padding:calc(10px + var(--st)) calc(12px + var(--sr)) 0 calc(12px + var(--sl));background:var(--app)}
.marque{display:flex;flex-direction:column;align-items:center;text-align:center;line-height:1.15}
.marque b{display:flex;align-items:center;gap:8px;font-size:18px;font-weight:800;letter-spacing:-.01em;white-space:nowrap}
.marque b .ic{width:18px;height:18px;color:var(--fleur);stroke-width:2}
.marque span{margin-top:3px;font-size:11px;color:var(--mute);letter-spacing:.04em}

/* ---------- sous-barre : deux pastilles centrées ---------- */
.sous{flex:none;position:relative;z-index:8;display:flex;justify-content:center;gap:8px;padding:12px calc(12px + var(--sr)) 12px calc(12px + var(--sl));background:var(--app);border-bottom:1px solid var(--line)}
.choixreg{position:relative;display:flex;max-width:50%}
.pil{height:var(--pil);display:inline-flex;align-items:center;justify-content:center;gap:8px;max-width:100%;padding:0 14px;border-radius:999px;border:1px solid var(--line);background:var(--s1);font-size:12.5px;color:var(--ink);white-space:nowrap}
.pil:hover{border-color:var(--line2);background:var(--s2)}
.pil .ic{width:16px;height:16px;color:var(--vert2)}
.pil .ic.chev{width:14px;height:14px;color:var(--mute);margin-right:-4px}
.pil>span{overflow:hidden;text-overflow:ellipsis}
#b-jour-fleur{max-width:50%}
#b-jour-fleur .ic{color:var(--jaune)}
.pil .lbl{color:var(--mute)}
@media(max-width:420px){.pil .lbl{display:none}}
#pop{position:absolute;z-index:30;top:calc(100% + 8px);left:50%;transform:translateX(-50%);min-width:200px;display:none;flex-direction:column;gap:2px;padding:6px;background:var(--s1);border:1px solid var(--line2);border-radius:var(--r2);box-shadow:0 16px 40px #000b}
#pop.ouvert{display:flex}
#pop button{height:var(--h);display:flex;align-items:center;justify-content:center;padding:0 16px;border:0;border-radius:var(--r1);background:none;color:var(--ink2);font-size:13px}
#pop button:hover{background:var(--s2);color:var(--ink)}
#pop button[aria-pressed=true]{background:var(--s3);color:var(--vert2)}

/* ---------- scène ---------- */
#scene{position:relative;flex:1;min-height:180px;overflow:hidden;background:radial-gradient(ellipse at 50% 130%,#12331c 0,#071209 45%,#010409 80%);transition:background .8s}
#scene.jour{background:linear-gradient(#0b2a4a 0,#123f5c 55%,#163a26 80%,#0f2a17 100%)}
#ecran{position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:manipulation}
#vide{position:absolute;inset:0;display:grid;place-content:center;text-align:center;gap:6px;color:var(--ink2);padding:0 24px;pointer-events:none}
#bulle{position:absolute;z-index:10;background:var(--s1);border:1px solid var(--line2);color:var(--ink);padding:8px 12px;border-radius:var(--r1);pointer-events:none;transform:translate(-50%,-100%);white-space:nowrap;font-size:12.5px;text-align:center;line-height:1.45;transition:opacity .2s;box-shadow:0 10px 24px #000a}
#toast{position:absolute;z-index:6;left:50%;bottom:16px;transform:translate(-50%,8px);max-width:min(calc(100% - 32px),620px);padding:9px 16px;border-radius:999px;background:#0b0f15ee;border:1px solid var(--line2);
 font-size:12.5px;text-align:center;opacity:0;transition:opacity .25s,transform .25s;pointer-events:none;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;box-shadow:0 10px 24px #0008}
#toast.vu{opacity:1;transform:translate(-50%,0)}
.indice{position:absolute;z-index:4;left:0;right:0;bottom:16px;text-align:center;font-size:11px;letter-spacing:.04em;color:#ffffff50;pointer-events:none}

/* ---------- le saviez-vous ? (centré, hauteur fixe) ---------- */
#savoir{flex:none;display:block;width:100%;padding:12px calc(16px + var(--sr)) 12px calc(16px + var(--sl));border:0;border-top:1px solid var(--line);background:var(--app);text-align:center;color:var(--ink2);font-size:12.5px;line-height:1.5}
#savoir:hover{background:var(--s1)}
#savoir .titre{display:flex;justify-content:center;align-items:baseline;gap:8px;white-space:nowrap;overflow:hidden;margin-bottom:2px}
#savoir .titre .lab{flex:none;font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--mute)}
#savoir .titre b{overflow:hidden;text-overflow:ellipsis;color:var(--jaune);font-weight:600}
#savoir-txt{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;height:3em;max-width:720px;margin:0 auto}
#savoir .titre,#savoir-txt{transition:opacity .25s}
.console-ouverte #savoir{display:none}
@media(max-height:560px){#savoir{display:none}}

/* ---------- console ---------- */
#tiroir{flex:none;display:none;border-top:1px solid var(--line);background:var(--app);padding:12px calc(12px + var(--sr)) 12px calc(12px + var(--sl))}
.console-ouverte #tiroir{display:block}
#tiroir>*{max-width:820px;margin-left:auto;margin-right:auto}
#console{height:6.6em;overflow-y:auto;margin-bottom:8px;padding:8px 12px;background:var(--code);border:1px solid var(--line);border-radius:var(--r1);white-space:pre-wrap;font-size:12.5px}
#console div{min-height:1.5em}
form#invite{display:flex;align-items:center;gap:8px;height:var(--h);padding:0 12px;border:1px solid var(--line);border-radius:var(--r1);background:var(--code)}
form#invite:focus-within{border-color:var(--vert)}
form#invite label{color:var(--vert);font-weight:800;flex:none}
#cmd{flex:1;height:100%;background:none;border:0;outline:0;font-size:16px;color:var(--ink);caret-color:var(--vert)}
#cmd::placeholder{color:#4a5461}

/* ---------- onglets : 5 colonnes égales, icône + libellé centrés ---------- */
.onglets{flex:none;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));padding:6px calc(8px + var(--sr)) calc(6px + var(--sb)) calc(8px + var(--sl));background:var(--app);border-top:1px solid var(--line)}
.onglets button{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;height:56px;margin:0 2px;border:0;border-radius:var(--r2);background:none;color:var(--mute);font-size:11px;letter-spacing:.02em}
.onglets button:hover{background:var(--s1);color:var(--ink2)}
.onglets .icw{position:relative;display:grid;place-items:center;width:24px;height:24px}
.onglets .ic{width:22px;height:22px;color:var(--ink2)}
.onglets .go .ic{color:var(--vert2)}
.onglets button[aria-pressed=true]{background:var(--s2);color:var(--ink)}
.onglets .badge{position:absolute;left:calc(100% + 2px);top:-5px;padding:0 5px;height:16px;line-height:16px;border-radius:999px;background:var(--s3);border:1px solid var(--line2);color:var(--vert2);font-size:9.5px;font-style:normal;white-space:nowrap}

/* ---------- mode zen ---------- */
.zen .haut,.zen .sous,.zen .onglets,.zen #tiroir,.zen #toast,.zen .indice,.zen #savoir{display:none!important}
#zen-ctl{position:absolute;z-index:9;top:calc(10px + var(--st));right:calc(10px + var(--sr));display:flex;gap:4px;opacity:.14;transition:opacity .6s}
#zen-ctl.reveil,#zen-ctl:hover,#zen-ctl:focus-within{opacity:.8}
#zen-ctl button{width:32px;height:32px;display:grid;place-items:center;padding:0;border:0;border-radius:50%;background:none;color:#d6dee8}
#zen-ctl .ic{width:16px;height:16px}

/* ---------- boutons ---------- */
.btn{height:var(--h);display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:0 14px;border-radius:var(--r1);border:1px solid var(--line);background:var(--s2);color:var(--bleu);font-size:13px;white-space:nowrap}
.btn:hover{border-color:var(--line2);background:var(--s3)}
.btn.go{background:var(--vert);border-color:var(--vert);color:#04140a;font-weight:800}
.btn.go:hover{background:var(--vert2)}
.btn[aria-pressed=true]{border-color:var(--vert);box-shadow:inset 0 0 0 1px var(--vert);color:var(--vert2)}
.btn .ic{width:16px;height:16px}

/* ---------- menu (tiroir latéral) ---------- */
#voile{position:fixed;inset:0;background:#000b;z-index:900;opacity:0;pointer-events:none;transition:opacity .25s}
#voile.ouvert{opacity:1;pointer-events:auto}
#menu{position:fixed;top:0;right:0;bottom:0;width:min(380px,100vw);z-index:950;background:var(--s1);border-left:1px solid var(--line);
 transform:translateX(105%);transition:transform .25s ease;overflow-y:auto;overscroll-behavior:contain;padding-bottom:var(--sb)}
#menu.ouvert{transform:none}
.entete{position:sticky;top:0;z-index:2;display:grid;grid-template-columns:var(--h) 1fr var(--h);align-items:center;gap:12px;min-height:64px;padding:calc(12px + var(--st)) 16px 12px;background:var(--s1);border-bottom:1px solid var(--line)}
.panneau .entete{padding-top:12px}
.entete .tt{display:flex;flex-direction:column;align-items:center;text-align:center;line-height:1.25;overflow:hidden}
.entete .tt b{font-size:15px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.entete .tt span{font-size:11px;color:var(--mute);margin-top:2px}
#menu .corps{padding:8px 20px 24px}
#menu h4{margin:20px 0 10px;text-align:center;font-size:10.5px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--mute);display:flex;align-items:center;gap:12px}
#menu h4::before,#menu h4::after,.region-titre::before,.region-titre::after{content:"";flex:1;height:1px;background:var(--line)}
.grille3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.grille3 .btn{padding:0 6px}
.creer{display:grid;gap:14px;padding:16px;border:1px solid var(--line);border-radius:var(--r2);background:var(--s2)}
.creer label{display:grid;gap:6px;font-size:12px;color:var(--mute)}
.creer .ligne{display:flex;justify-content:space-between;align-items:baseline}
.creer select,.creer input[type=text]{height:var(--h);font-size:16px;background:var(--code);border:1px solid var(--line);border-radius:var(--r1);padding:0 12px;color:var(--ink);width:100%}
.creer input[type=range]{accent-color:var(--vert);width:100%;height:24px;margin:0}
.pastilles{display:grid;grid-template-columns:repeat(8,1fr);gap:8px;justify-items:center}
.pastilles button{width:30px;height:30px;border-radius:50%;border:2px solid var(--s2);box-shadow:0 0 0 1px var(--line2);padding:0}
.pastilles button[aria-pressed=true]{box-shadow:0 0 0 2px var(--ink)}
.creer .btn{width:100%}
.pied{margin-top:24px;display:grid;gap:8px;text-align:center}
.pied .btn{width:100%}
#m-record{font-size:12px}

/* ---------- panneaux (fenêtres) ---------- */
.panneau{position:fixed;inset:0;z-index:1000;display:none;place-items:center;background:#000c;padding:24px}
.panneau.ouvert{display:grid}
.feuille{position:relative;width:100%;max-width:860px;max-height:100%;overflow:auto;background:var(--s1);border:1px solid var(--line2);border-radius:var(--r3);box-shadow:0 30px 80px #000d}
.panneau .corps{display:grid;grid-template-columns:300px minmax(0,1fr);gap:24px;align-items:start;padding:24px}
.toile{display:block;width:100%;aspect-ratio:200/260;border:1px solid var(--line);border-radius:var(--r2);background:#010409}
pre.code{margin:0;padding:12px 14px;white-space:pre-wrap;font-size:13px;line-height:1.55;background:var(--code);border:1px solid var(--line);border-radius:var(--r2)}
.actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:12px}
.actions .large{grid-column:1/-1}
#f-fav[aria-pressed=true]{color:var(--fleur);border-color:var(--fleur);box-shadow:none}
.voisines{margin-top:16px;text-align:center;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--mute)}
.voisines div{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:8px;text-transform:none;letter-spacing:0}
.voisines button{height:32px;padding:0 12px;border-radius:999px;border:1px solid var(--line);background:var(--s2);color:var(--ink);font-size:12px}
.voisines button:hover{border-color:var(--line2)}
.voisines button i{font-style:normal;color:var(--vert);margin-left:6px}

/* herbier */
#herbier .feuille{max-width:1120px;height:100%;display:flex;flex-direction:column;overflow:hidden}
.outils{flex:none;display:grid;gap:12px;padding:16px 20px 4px}
.recherche{position:relative;max-width:560px;width:100%;margin:0 auto}
.recherche .ic{position:absolute;left:14px;top:50%;transform:translateY(-50%);width:16px;height:16px;color:var(--mute)}
#h-recherche{width:100%;height:var(--h);font-size:16px;background:var(--code);border:1px solid var(--line);border-radius:999px;padding:0 16px 0 40px;color:var(--ink)}
#h-recherche:focus{border-color:var(--vert);outline:0}
.defile{overflow-x:auto;scrollbar-width:none;padding-bottom:4px}
.defile::-webkit-scrollbar{display:none}
#h-filtres{display:flex;gap:8px;width:max-content;margin:0 auto;padding:0 4px}
#h-filtres button{height:32px;padding:0 14px;border-radius:999px;border:1px solid var(--line);background:var(--s2);color:var(--ink2);font-size:12px}
#h-filtres button[aria-pressed=true]{background:var(--ink);color:var(--app);border-color:var(--ink);font-weight:600}
#grille{flex:1;min-height:0;overflow-y:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px;align-content:start;padding:8px 20px calc(24px + var(--sb))}
.region-titre{grid-column:1/-1;display:flex;align-items:center;gap:12px;margin:16px 0 4px;font-size:10.5px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--mute)}
.carte{position:relative;display:flex;flex-direction:column;align-items:center;text-align:center;gap:2px;padding:8px 8px 12px;border:1px solid var(--line);background:var(--s2);border-radius:var(--r2);transition:border-color .15s,transform .15s}
.carte:hover{border-color:var(--vert);transform:translateY(-2px)}
.carte canvas{display:block;width:100%;aspect-ratio:200/260;margin-bottom:6px;border-radius:var(--r1);background:#010409}
.carte b{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--ink);font-size:13px;font-weight:600}
.carte span{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11.5px;color:var(--jaune)}
.carte .coeur,.carte .vu{position:absolute;top:14px;width:22px;height:22px;display:grid;place-items:center;border-radius:50%;background:#000a;font-size:11px;font-style:normal}
.carte .coeur{right:14px;color:var(--fleur)}
.carte .vu{left:14px;color:var(--vert2)}
#h-rien{padding:32px 20px;text-align:center;color:var(--mute)}

/* quiz */
.segment{display:grid;grid-template-columns:1fr 1fr;gap:4px;padding:4px;margin-bottom:12px;border:1px solid var(--line);border-radius:var(--r1);background:var(--code)}
.segment button{height:32px;border:0;border-radius:7px;background:none;color:var(--mute);font-size:12px}
.segment button[aria-pressed=true]{background:var(--s3);color:var(--ink)}
#quiz.inverse .feuille{max-width:620px}
#quiz.inverse .corps{grid-template-columns:1fr}
#quiz.inverse #q-img{display:none}
.choix .mini{display:flex;flex-direction:column;align-items:center;gap:6px;padding:10px 8px}
.choix .mini canvas{display:block;width:100%;max-width:120px;aspect-ratio:200/260;border-radius:var(--r1);background:#010409}
.choix .mini span{font-size:12px}
/* mes jardins */
#jardins .feuille{max-width:540px}
.pile{display:grid;gap:12px;padding:20px 24px calc(24px + var(--sb))}
.j-form{display:flex;gap:8px}
#j-nom{flex:1;height:var(--h);font-size:16px;background:var(--code);border:1px solid var(--line);border-radius:var(--r1);padding:0 12px;color:var(--ink)}
#j-nom:focus{border-color:var(--vert);outline:0}
#j-liste{display:grid;gap:8px}
.jl{display:grid;grid-template-columns:minmax(0,1fr) auto var(--h);align-items:center;gap:8px;padding:10px 10px 10px 14px;border:1px solid var(--line);border-radius:var(--r2);background:var(--s2)}
.jl .jt{display:flex;flex-direction:column;line-height:1.35;overflow:hidden}
.jl .jt b{font-size:13px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.jl .jt span{font-size:11.5px;color:var(--mute);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.jl .ib .ic{width:16px;height:16px}
.j-vide{padding:20px 12px;text-align:center;color:var(--mute);border:1px dashed var(--line2);border-radius:var(--r2);font-size:13px}
#j-partager{width:100%}
.choix{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:12px}
.choix button{min-height:52px;padding:6px 10px;border-radius:var(--r1);border:1px solid var(--line);background:var(--s2);color:var(--ink);font-size:13px;text-align:center}
.choix button:hover:not(:disabled){border-color:var(--line2);background:var(--s3)}
.choix button.bon{border-color:var(--vert);color:var(--vert2);background:#0f2416}
.choix button.faux{border-color:var(--rose);color:var(--rose);text-decoration:line-through}
.choix button:disabled{cursor:default}
#q-suivante{width:100%;margin-top:12px}

/* accueil : une colonne centrée */
#accueil .feuille{max-width:460px}
#accueil .corps{grid-template-columns:1fr;justify-items:center;text-align:center;gap:20px}
#accueil .toile{width:180px}
#accueil .corps>div{width:100%}
.a-page{min-height:220px}
.a-page h3{margin:0 0 8px;font-size:20px;font-weight:800}
.a-page p{margin:0 0 10px;color:var(--ink2)}
#a-jour .ic{display:inline-block;vertical-align:-3px;width:15px;height:15px;color:var(--jaune);margin-right:4px}
#a-regions{display:flex;flex-wrap:wrap;justify-content:center;gap:6px;margin-top:14px}
#a-regions span{padding:4px 12px;border-radius:999px;background:var(--s2);border:1px solid var(--line);font-size:11.5px;color:var(--mute)}
#a-regions b{color:var(--ink);font-weight:600;margin-left:4px}
.gestes{margin:12px 0 0;padding:0;list-style:none;display:grid;gap:8px;text-align:left}
.gestes li{display:grid;grid-template-columns:36px 1fr;align-items:center;gap:12px;padding:10px 12px;border:1px solid var(--line);border-radius:var(--r2);background:var(--s2);font-size:13px;color:var(--ink2)}
.gestes .ic{width:36px;height:36px;padding:8px;border-radius:var(--r1);background:var(--s3);color:var(--vert2)}
.gestes b{color:var(--ink);font-weight:600}
.barre{height:8px;border-radius:999px;background:var(--s3);overflow:hidden;margin:14px 0 4px}
.barre i{display:block;height:100%;background:linear-gradient(90deg,var(--vert),var(--vert2));border-radius:999px;transition:width .6s}
.chiffres{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:16px}
.chiffres div{padding:12px 6px;border:1px solid var(--line);border-radius:var(--r2);background:var(--s2);font-size:11px;color:var(--mute)}
.chiffres b{display:block;font-size:22px;line-height:1.2;color:var(--ink)}
.points{display:flex;justify-content:center;gap:8px;margin:4px 0 16px}
.points i{width:8px;height:8px;border-radius:999px;background:var(--line2);transition:width .25s,background .25s}
.points i.on{width:22px;background:var(--vert2)}
.a-nav{display:flex;gap:8px}
.a-nav .btn{flex:1}
#a-passer{color:var(--ink2)}

/* ---------- téléphone : fenêtres en feuilles du bas ---------- */
@media(max-width:640px){
 .panneau{place-items:end center;padding:0}
 .feuille{border-radius:var(--r3) var(--r3) 0 0;max-height:92%;border-bottom:0;animation:monte .25s ease;padding-top:12px}
 .feuille::before{content:"";position:absolute;top:8px;left:50%;width:36px;height:4px;margin-left:-18px;border-radius:999px;background:var(--line2);z-index:3}
 #herbier .feuille{height:94%}
 .panneau .corps{grid-template-columns:1fr;justify-items:stretch;gap:16px;padding:16px 16px calc(20px + var(--sb))}
 .panneau .toile{width:220px;justify-self:center}
 #accueil .toile{width:150px}
 .a-page{min-height:0}
 .outils{padding:12px 16px 4px}
 #grille{grid-template-columns:repeat(2,minmax(0,1fr));padding:8px 16px calc(20px + var(--sb))}
}
/* =========================================================
   Grands écrans (le téléphone, < 641 px, reste tel quel)
   ========================================================= */
/* tablette : appli bord à bord, onglets centrés */
@media(min-width:641px){
 .haut{padding-top:calc(14px + var(--st))}
 .marque b{font-size:20px}
 .sous{padding-top:14px;padding-bottom:14px}
 .onglets{justify-content:center;grid-template-columns:repeat(5,minmax(0,112px));padding-top:8px;padding-bottom:calc(8px + var(--sb))}
 #savoir{padding-top:14px;padding-bottom:14px}
 #grille{grid-template-columns:repeat(auto-fill,minmax(160px,1fr))}
}
/* ordinateur : cadre, rail de navigation vertical à gauche */
@media(min-width:1024px){
 body{padding:16px}
 .app{height:calc(100vh - 32px);height:calc(100dvh - 32px);max-width:1440px;border:1px solid var(--line);border-radius:var(--r3);box-shadow:0 30px 80px #000c;
  display:grid;grid-template-columns:88px minmax(0,1fr);grid-template-rows:auto auto minmax(0,1fr) auto auto;
  grid-template-areas:"rail haut" "rail sous" "rail scene" "rail savoir" "rail tiroir"}
 .haut{grid-area:haut;padding:16px 20px 0}
 .sous{grid-area:sous;padding:14px 20px 16px}
 #scene{grid-area:scene;min-height:0}
 #savoir{grid-area:savoir;padding:14px 32px}
 #tiroir{grid-area:tiroir;padding:12px 20px}
 .onglets{grid-area:rail;display:flex;flex-direction:column;justify-content:center;gap:8px;padding:16px 10px;border-top:0;border-right:1px solid var(--line);background:#05080b}
 .onglets button{height:64px;margin:0;flex:none}
 .onglets .badge{left:calc(100% - 2px)}
 .panneau .corps{grid-template-columns:320px minmax(0,1fr)}
}
/* grand écran */
@media(min-width:1440px){
 body{padding:24px;font-size:15px}
 .app{height:calc(100vh - 48px);height:calc(100dvh - 48px);max-width:1760px;grid-template-columns:96px minmax(0,1fr)}
 .haut{padding:20px 28px 0}
 .marque b{font-size:22px}
 .marque span{font-size:12px}
 :root{--h:44px;--pil:40px}
 .pil{font-size:13.5px;padding:0 18px}
 .sous{padding:16px 28px 18px}
 #savoir{font-size:13.5px;padding:16px 40px}
 #savoir-txt{max-width:900px}
 .onglets button{height:72px;font-size:12px}
 .onglets .ic{width:24px;height:24px}
 .feuille{max-width:960px}
 #herbier .feuille{max-width:1400px}
 #grille{grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:16px;padding-left:28px;padding-right:28px}
 .panneau .corps{grid-template-columns:360px minmax(0,1fr);gap:32px;padding:32px}
 pre.code{font-size:14px}
}
/* très grand écran : toute la largeur */
@media(min-width:1920px){
 body{padding:32px}
 .app{height:calc(100vh - 64px);height:calc(100dvh - 64px);max-width:none;grid-template-columns:104px minmax(0,1fr)}
 #savoir-txt{max-width:1040px}
 #herbier .feuille{max-width:1640px}
}
/* écran 2K / 4K */
@media(min-width:2200px){
 body{padding:40px;font-size:16px}
 .app{height:calc(100vh - 80px);height:calc(100dvh - 80px);grid-template-columns:120px minmax(0,1fr)}
 :root{--h:52px;--pil:46px}
 .ib .ic{width:24px;height:24px}
 .haut{padding:28px 36px 0}
 .marque b{font-size:28px}.marque b .ic{width:24px;height:24px}
 .marque span{font-size:14px}
 .pil{font-size:16px;padding:0 22px}.pil .ic{width:20px;height:20px}
 .sous{padding:20px 36px 24px}
 #savoir{font-size:16px;padding:20px 48px}
 #savoir .titre .lab{font-size:12.5px}
 #savoir-txt{max-width:1300px}
 .onglets button{height:88px;font-size:14px}
 .onglets .icw{width:30px;height:30px}.onglets .ic{width:30px;height:30px}
 .onglets .badge{font-size:11.5px;height:20px;line-height:20px}
}
/* écran large mais peu haut (ordinateur portable 13") */
@media(min-width:1024px) and (max-height:760px){
 body{padding:10px}
 .app{height:calc(100vh - 20px);height:calc(100dvh - 20px)}
 .haut{padding-top:10px}
 .sous{padding-top:10px;padding-bottom:10px}
 #savoir{padding-top:10px;padding-bottom:10px}
 .onglets button{height:56px}
}

/* =========================================================
   Mode zen : tout l'écran, rien d'autre que le jardin
   ========================================================= */
body.zen-on{padding:0!important;background:#010409}
body.zen-on .app{display:flex;max-width:none;height:100vh;height:100dvh;border:0;border-radius:0;box-shadow:none}
.zen #scene{flex:1}
.zen #scene.calme,.zen #scene.calme #ecran{cursor:none}

@keyframes monte{from{transform:translateY(40px)}to{transform:none}}
@media(max-height:520px){.onglets button{height:44px}.onglets .lab{display:none}#console{height:3.2em}}
@media (prefers-reduced-motion:reduce){.feuille{animation:none}}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
 <symbol id="i-fleur" viewBox="0 0 24 24"><circle cx="12" cy="8" r="2"/><path d="M12 6a2.6 2.6 0 1 1 3.6 1.4A2.6 2.6 0 1 1 14 11.6a2.6 2.6 0 1 1-4 0A2.6 2.6 0 1 1 8.4 7.4 2.6 2.6 0 1 1 12 6z"/><path d="M12 12v9"/><path d="M12 18c-2.5 0-4.5-1.3-5-3.5 2.4-.2 4.4.9 5 3.5zM12 16.5c.6-2.3 2.4-3.4 4.8-3.3-.5 2.2-2.4 3.3-4.8 3.3z"/></symbol>
 <symbol id="i-livre" viewBox="0 0 24 24"><path d="M4 19.5V5a2 2 0 0 1 2-2h13v15H6.5A2.5 2.5 0 0 0 4 20.5 2.5 2.5 0 0 0 6.5 23H19v-5"/><path d="M8 7h7M8 10.5h5"/></symbol>
 <symbol id="i-quiz" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9.5"/><path d="M9.3 9.2a2.8 2.8 0 1 1 3.9 2.6c-.7.3-1.2 1-1.2 1.8v.6"/><circle cx="12" cy="17.2" r=".4" fill="currentColor"/></symbol>
 <symbol id="i-zen" viewBox="0 0 24 24"><path d="M12 4c2.6 2.4 3.4 6.4 0 11-3.4-4.6-2.6-8.6 0-11z"/><path d="M12 15c-3.3.3-6.6-1.2-8.5-4.5 3.4-.8 6.6.4 8.5 4.5zM12 15c3.3.3 6.6-1.2 8.5-4.5-3.4-.8-6.6.4-8.5 4.5z"/><path d="M5 19h14"/></symbol>
 <symbol id="i-console" viewBox="0 0 24 24"><rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M7.5 9.5l3 2.5-3 2.5M12.5 15h4"/></symbol>
 <symbol id="i-lune" viewBox="0 0 24 24"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/></symbol>
 <symbol id="i-soleil" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></symbol>
 <symbol id="i-menu" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></symbol>
 <symbol id="i-x" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></symbol>
 <symbol id="i-globe" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.7 5.6 3.7 9s-1.2 6.4-3.7 9c-2.5-2.6-3.7-5.6-3.7-9S9.5 5.6 12 3z"/></symbol>
 <symbol id="i-chev" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></symbol>
 <symbol id="i-note" viewBox="0 0 24 24"><path d="M9 18V5.5l11-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/></symbol>
 <symbol id="i-muet" viewBox="0 0 24 24"><path d="M9 18V5.5l11-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/><path d="M3 3l18 18"/></symbol>
 <symbol id="i-loupe" viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.3-4.3"/></symbol>
 <symbol id="i-main" viewBox="0 0 24 24"><path d="M9 11V5.5a1.5 1.5 0 0 1 3 0V11m0-1.5a1.5 1.5 0 0 1 3 0V12m0-1a1.5 1.5 0 0 1 3 0v4a6 6 0 0 1-6 6h-1a6 6 0 0 1-4.8-2.4L4 15.5a1.5 1.5 0 0 1 2.3-1.9L9 16"/></symbol>
</svg>
<main class="app">
 <header class="haut">
  <button class="ib" id="b-ambiance" data-c="ambiance()" aria-label="Changer l’ambiance"><svg class="ic"><use href="#i-lune"/></svg></button>
  <div class="marque"><b><svg class="ic"><use href="#i-fleur"/></svg>Flower World</b><span>__NB__ fleurs · __NBPAYS__ pays</span></div>
  <button class="ib" data-c="menu()" aria-label="Ouvrir le menu" aria-controls="menu"><svg class="ic"><use href="#i-menu"/></svg></button>
 </header>
 <div class="sous">
  <div class="choixreg"><button class="pil" id="b-region" aria-haspopup="true" aria-controls="pop"></button><div id="pop" role="menu"></div></div>
  <button class="pil" id="b-jour-fleur" data-c="fleur_du_jour()"></button>
 </div>
 <div id="scene">
  <canvas id="ecran" role="img" aria-label="Le jardin, dessiné en caractères ASCII"></canvas>
  <div id="zen-ctl" hidden><button id="zen-son" aria-label="Couper la musique"></button><button id="zen-sortie" aria-label="Quitter le mode zen"><svg class="ic"><use href="#i-x"/></svg></button></div>
  <div id="vide" hidden><span>Le jardin est vide.</span><span class="c">Touchez le sol pour semer.</span></div>
  <div id="bulle" style="opacity:0"></div>
  <div id="toast" aria-live="polite"></div>
  <div class="indice" id="indice">touchez le sol pour semer</div>
 </div>
 <button id="savoir" aria-label="Le saviez-vous ? Ouvrir la fiche"><span class="titre"><span class="lab">Le saviez-vous ?</span><b id="savoir-nom"></b></span><span id="savoir-txt"></span></button>
 <section id="tiroir" aria-label="Console">
  <div id="console"></div>
  <form id="invite" autocomplete="off"><label for="cmd">&gt;&gt;&gt;</label><input id="cmd" type="text" enterkeyhint="go" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder='planter()  ·  bouquet("sakura")  ·  aide()'></form>
 </section>
 <nav class="onglets" aria-label="Actions">
  <button class="go" data-c="planter()"><span class="icw"><svg class="ic"><use href="#i-fleur"/></svg></span><span class="lab">planter</span></button>
  <button data-c="herbier()"><span class="icw"><svg class="ic"><use href="#i-livre"/></svg><i class="badge" id="t-carnet"></i></span><span class="lab">herbier</span></button>
  <button data-c="quiz()"><span class="icw"><svg class="ic"><use href="#i-quiz"/></svg></span><span class="lab">quiz</span></button>
  <button data-c="zen()"><span class="icw"><svg class="ic"><use href="#i-zen"/></svg></span><span class="lab">zen</span></button>
  <button id="b-console" aria-pressed="false"><span class="icw"><svg class="ic"><use href="#i-console"/></svg></span><span class="lab">console</span></button>
 </nav>
</main>

<div id="voile"></div>
<aside id="menu" aria-label="Menu" aria-hidden="true">
 <div class="entete"><span></span><div class="tt"><b>Menu</b></div><button class="ib" id="fermer-menu" aria-label="Fermer le menu"><svg class="ic"><use href="#i-x"/></svg></button></div>
 <div class="corps">
  <h4>jardin</h4>
  <div class="grille3">
   <button class="btn" data-c="bouquet()">bouquet()</button>
   <button class="btn" data-c="favoris()">favoris()</button>
   <button class="btn" data-c="hasard()">hasard()</button>
   <button class="btn" data-c="jardins()">jardins()</button>
   <button class="btn" data-c="partager()">partager()</button>
   <button class="btn" data-c="photo()">photo()</button>
   <button class="btn" data-c="annuler()">annuler()</button>
   <button class="btn" data-c="vider()">vider()</button>
   <button class="btn" data-c="aide()">aide()</button>
  </div>
  <h4>météo</h4>
  <div class="grille3">
   <button class="btn b-vent" data-c="vent()" aria-pressed="false">vent()</button>
   <button class="btn b-pluie" data-c="pluie()" aria-pressed="false">pluie()</button>
   <button class="btn b-automne" data-c="automne()" aria-pressed="false">automne()</button>
  </div>
  <h4>créer une fleur</h4>
  <div class="creer">
   <label>couleur<span class="pastilles" id="c-couleurs"></span></label>
   <label for="c-petales"><span class="ligne"><span>pétales</span><span class="o" id="c-nb">7</span></span><input type="range" id="c-petales" min="3" max="16" value="7"></label>
   <label for="c-forme">forme<select id="c-forme"><option value="rond">rond</option><option value="pointu">pointu</option><option value="encoche">encoche</option><option value="fin">fin</option></select></label>
   <label for="c-nom">nom<input type="text" id="c-nom" maxlength="24" placeholder="Ma fleur"></label>
   <button class="btn go" id="c-go">creer()</button>
  </div>
  <div class="pied">
   <button class="btn" data-c="accueil()">revoir l’accueil</button>
   <span class="c" id="m-record"></span>
  </div>
 </div>
</aside>

<div id="herbier" class="panneau" role="dialog" aria-modal="true" aria-label="Herbier"><div class="feuille">
 <div class="entete"><span></span><div class="tt"><b>Herbier</b><span id="h-compte"></span></div><button class="ib fermer" aria-label="Fermer"><svg class="ic"><use href="#i-x"/></svg></button></div>
 <div class="outils">
  <div class="recherche"><svg class="ic"><use href="#i-loupe"/></svg><input id="h-recherche" type="search" placeholder="Chercher une fleur, un pays…" autocomplete="off" aria-label="Chercher"></div>
  <div class="defile"><div id="h-filtres"></div></div>
 </div>
 <div id="grille"></div>
 <div id="h-rien" hidden>Aucune fleur ne correspond.</div>
</div></div>

<div id="fiche" class="panneau" role="dialog" aria-modal="true" aria-labelledby="f-titre"><div class="feuille">
 <div class="entete"><span></span><div class="tt"><b id="f-titre"></b></div><button class="ib fermer" aria-label="Fermer"><svg class="ic"><use href="#i-x"/></svg></button></div>
 <div class="corps">
  <canvas id="f-img" class="toile" role="img" aria-label="La fleur en art ASCII"></canvas>
  <div>
   <pre id="f-sortie" class="code"></pre>
   <div class="actions">
    <button class="btn go large" id="f-planter">planter_ici()</button>
    <button class="btn large" id="f-arracher" hidden>arracher()</button>
    <button class="btn" id="f-autre">variante()</button>
    <button class="btn" id="f-fav" aria-pressed="false">♡ favori</button>
    <button class="btn" id="f-ecouter">♪ écouter()</button>
    <button class="btn" id="f-lien">lien()</button>
   </div>
   <div class="voisines" id="f-voisines"></div>
  </div>
 </div>
</div></div>

<div id="accueil" class="panneau" role="dialog" aria-modal="true" aria-labelledby="a-titre"><div class="feuille">
 <div class="entete"><span></span><div class="tt"><b id="a-titre">Bienvenue</b></div><button class="ib fermer" aria-label="Fermer"><svg class="ic"><use href="#i-x"/></svg></button></div>
 <div class="corps">
  <canvas id="a-img" class="toile" role="img" aria-label="La fleur du jour en art ASCII"></canvas>
  <div>
   <section class="a-page">
    <h3>Flower World</h3>
    <p>__NB__ fleurs de __NBPAYS__ pays, qui poussent caractère par caractère. Aussi hors ligne.</p>
    <p class="c" id="a-jour"></p>
    <div id="a-regions"></div>
   </section>
   <section class="a-page" hidden>
    <h3>Comment jouer</h3>
    <ul class="gestes">
     <li><svg class="ic"><use href="#i-main"/></svg><span><b>Touchez le sol</b><br>une fleur pousse à cet endroit</span></li>
     <li><svg class="ic"><use href="#i-fleur"/></svg><span><b>Touchez une fleur deux fois</b><br>sa fiche et son histoire</span></li>
     <li><svg class="ic"><use href="#i-livre"/></svg><span><b>Herbier et quiz</b><br>découvrez les __NB__ fleurs</span></li>
    </ul>
   </section>
   <section class="a-page" hidden>
    <h3>Votre carnet</h3>
    <p id="a-carnet-txt"></p>
    <div class="barre"><i id="a-barre"></i></div>
    <div class="chiffres"><div><b id="a-vus">0</b>découvertes</div><div><b id="a-fav">0</b>favoris</div><div><b id="a-rec">0</b>record quiz</div></div>
   </section>
  </div>
 </div>
 <div style="padding:0 24px calc(24px + var(--sb))">
  <div class="points"><i></i><i></i><i></i></div>
  <div class="a-nav"><button class="btn" id="a-passer">passer</button><button class="btn go" id="a-suiv">suivant</button></div>
 </div>
</div></div>

<div id="jardins" class="panneau" role="dialog" aria-modal="true" aria-label="Mes jardins"><div class="feuille">
 <div class="entete"><span></span><div class="tt"><b>Mes jardins</b><span id="j-compte"></span></div><button class="ib fermer" aria-label="Fermer"><svg class="ic"><use href="#i-x"/></svg></button></div>
 <div class="pile">
  <form class="j-form" id="j-form" autocomplete="off"><input id="j-nom" maxlength="24" placeholder="Nom du jardin" aria-label="Nom du jardin"><button class="btn go" type="submit">enregistrer</button></form>
  <div id="j-liste"></div>
  <button class="btn" id="j-partager">partager le jardin actuel</button>
 </div>
</div></div>

<div id="quiz" class="panneau" role="dialog" aria-modal="true" aria-label="Quiz"><div class="feuille">
 <div class="entete"><span></span><div class="tt"><b>Quiz</b><span id="q-sous">d’où vient cette fleur ?</span></div><button class="ib fermer" aria-label="Fermer"><svg class="ic"><use href="#i-x"/></svg></button></div>
 <div class="corps">
  <canvas id="q-img" class="toile" role="img" aria-label="Fleur mystère en art ASCII"></canvas>
  <div>
   <div class="segment" id="q-mode" role="group" aria-label="Mode du quiz"><button data-m="fleur">fleur → pays</button><button data-m="pays">pays → fleur</button></div>
   <pre id="q-sortie" class="code"></pre>
   <div class="choix" id="q-choix"></div>
   <button class="btn go" id="q-suivante">suivante()</button>
  </div>
 </div>
</div></div>

<script>
{
const FLEURS = __DONNEES__;
const REGIONS = __REGIONS__;
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const bulle = $('#bulle'), vide = $('#vide'), con = $('#console'), cmd = $('#cmd');
const CALME = matchMedia('(prefers-reduced-motion: reduce)').matches;
const lire = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } };
const garder = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } };

let region = lire('jardin-region', 'Tout');
if (region !== 'Tout' && !REGIONS.includes(region)) region = 'Tout';
let tourId = null, pluieId = null, ficheF = null, ficheV = 0, histo = [], hi = 0;
const h0 = new Date().getHours();
let ambiance = lire('jardin-ambiance', h0 >= 7 && h0 < 20 ? 'jour' : 'nuit');
const etat = {pluie: false, automne: false};

const hasard = (a, b) => a + Math.random() * (b - a);
const choix = t => t[Math.floor(Math.random() * t.length)];
const melange = t => [...t].sort(() => Math.random() - .5);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const str = s => '<span class="s">"' + esc(s) + '"</span>';
const norm = s => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const tout = () => [...FLEURS, ...creations];
const filtre = () => region === 'Tout' ? FLEURS : FLEURS.filter(f => f.region === region);
const presser = (cls, on) => $$('.' + cls).forEach(b => b.setAttribute('aria-pressed', on));

/* ---------- Créer sa fleur (SVG généré ici même) ---------- */
const COULEURS = {rose: [340, 80, 76], rouge: [355, 82, 52], jaune: [48, 95, 56], orange: [25, 95, 58], bleu: [215, 80, 66],
  violet: [278, 55, 64], blanc: [50, 30, 95], 'arc-en-ciel': null};
const nb1 = x => Math.round(x * 10) / 10;
function petaleJS(L, W, forme) {
  if (forme === 'pointu') return `M0,0C${nb1(W)},${nb1(-L*.3)} ${nb1(W*.7)},${nb1(-L*.75)} 0,${nb1(-L)}C${nb1(-W*.7)},${nb1(-L*.75)} ${nb1(-W)},${nb1(-L*.3)} 0,0Z`;
  if (forme === 'encoche') return `M0,0C${nb1(W)},${nb1(-L*.2)} ${nb1(W*1.05)},${nb1(-L*.85)} ${nb1(W*.35)},${nb1(-L*.98)}Q0,${nb1(-L*.84)} ${nb1(-W*.35)},${nb1(-L*.98)}C${nb1(-W*1.05)},${nb1(-L*.85)} ${nb1(-W)},${nb1(-L*.2)} 0,0Z`;
  if (forme === 'fin') return `M0,0C${nb1(W*.6)},${nb1(-L*.1)} ${nb1(W)},${nb1(-L*.7)} ${nb1(W*.5)},${nb1(-L*.95)}Q0,${nb1(-L*1.04)} ${nb1(-W*.5)},${nb1(-L*.95)}C${nb1(-W)},${nb1(-L*.7)} ${nb1(-W*.6)},${nb1(-L*.1)} 0,0Z`;
  return `M0,0C${nb1(W*.9)},${nb1(-L*.15)} ${nb1(W*1.05)},${nb1(-L*.8)} 0,${nb1(-L)}C${nb1(-W*1.05)},${nb1(-L*.8)} ${nb1(-W*.9)},${nb1(-L*.15)} 0,0Z`;
}
function alea(graine) { let a = graine >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ t >>> 15, t | 1); t ^= t + Math.imul(t ^ t >>> 7, t | 61); return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function svgCreation(p) {
  const r = alea(p.graine), u = (a, b) => a + r() * (b - a);
  const hx = 100 + u(-8, 8), hy = 92, cx = 100 + u(-25, 25);
  const coul = i => { const c = COULEURS[p.couleur]; if (!c) return `hsl(${(i * 360 / p.petales + p.graine) % 360} 85% 62%)`; return `hsl(${c[0] + u(-5, 5)} ${c[1]}% ${c[2] + u(-4, 4)}%)`; };
  const c0 = COULEURS[p.couleur] || [0, 0, 0];
  let s = `<path d="M100,258Q${nb1(cx)},175 ${nb1(hx)},${hy}" stroke="#3d8b40" stroke-width="5" fill="none" stroke-linecap="round"/>`;
  for (const [t, cote] of [[.3, 1], [.55, -1]]) {
    const x = (1 - t) ** 2 * 100 + 2 * (1 - t) * t * cx + t * t * hx, y = (1 - t) ** 2 * 258 + 2 * (1 - t) * t * 175 + t * t * hy;
    s += `<g transform="translate(${nb1(x)},${nb1(y)}) rotate(${cote * 52})"><path d="${petaleJS(44, 11, 'pointu')}" fill="#3d8b40"/><path d="M0,0L0,-36" stroke="#8cc97a" stroke-width="1.2"/></g>`;
  }
  const n = p.petales, L = 46, W = Math.min(24, 110 / n + 4), rot = u(0, 360 / n);
  let t = '';
  for (let i = 0; i < n; i++) t += `<g transform="rotate(${nb1(rot + 360 * i / n)})"><path d="${petaleJS(L * u(.93, 1.05), W, p.forme)}" fill="${coul(i)}"/></g>`;
  for (let i = 0; i < n; i++) t += `<g transform="rotate(${nb1(rot + 180 / n + 360 * i / n)})"><path d="${petaleJS(L * .55, W * .6, p.forme)}" fill="${p.couleur === 'arc-en-ciel' ? coul(i + .5) : `hsl(${c0[0]} ${c0[1]}% ${Math.min(96, c0[2] + 10)}%)`}"/></g>`;
  t += `<circle r="10" fill="hsl(45 95% 55%)"/>`;
  for (let i = 0; i < 14; i++) { const a = i * 2.4, rr = 7 * Math.sqrt((i + .5) / 14); t += `<circle cx="${nb1(rr * Math.cos(a))}" cy="${nb1(rr * Math.sin(a))}" r="1.3" fill="hsl(30 80% 35%)"/>`; }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 260" class="fleur"><g class="tige">${s}</g><g transform="translate(${nb1(hx)},${hy})"><g class="tete">${t}</g></g></svg>`;
}
function fleurCreee(p) {
  return {id: p.id, nom: p.nom, latin: 'Flora inventa', pays: 'Mon jardin', region: 'Mes créations',
    fait: `Créée avec creer(couleur="${p.couleur}", petales=${p.petales}, forme="${p.forme}").`, svg: [svgCreation(p)], p};
}
let creations = lire('jardin-creations', []).filter(p => p && p.id).map(fleurCreee);

/* ---------- Conversion d'une fleur SVG en art ASCII ---------- */
const RAMPE = " .'`^\",:;Il!i~+_-?][}{1)(|tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$";
const BRUIT = "01<>/\\|#$%&*+=?@XYZ";
const images = new Map(), asciis = new Map();
function image(svg) {
  if (!images.has(svg)) images.set(svg, new Promise((ok, ko) => {
    const im = new Image();
    im.onload = () => ok(im); im.onerror = ko;
    im.src = URL.createObjectURL(new Blob([svg.replace('<svg ', '<svg width="400" height="520" ')], {type: 'image/svg+xml'}));
  }));
  return images.get(svg);
}
async function ascii(svg, cols, rows) {
  const cle = cols + 'x' + rows + svg;
  if (asciis.has(cle)) return asciis.get(cle);
  const im = await image(svg);
  const S = 4, W = cols * S, H = rows * S;
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const x = cv.getContext('2d', {willReadFrequently: true});
  x.drawImage(im, 0, 0, W, H);
  const d = x.getImageData(0, 0, W, H).data;
  const N = cols * rows, A = new Float32Array(N), Lu = new Float32Array(N), V = new Float32Array(N);
  const R = new Uint8Array(N), G = new Uint8Array(N), B = new Uint8Array(N);
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    let sa = 0, sr = 0, sg = 0, sb = 0;
    for (let y = 0; y < S; y++) for (let xx = 0; xx < S; xx++) {
      const i = ((r * S + y) * W + c * S + xx) * 4, a = d[i + 3];
      sa += a; sr += d[i] * a; sg += d[i + 1] * a; sb += d[i + 2] * a;
    }
    const k = r * cols + c;
    A[k] = sa / (S * S * 255);
    if (sa) { R[k] = sr / sa; G[k] = sg / sa; B[k] = sb / sa; }
    Lu[k] = (0.299 * R[k] + 0.587 * G[k] + 0.114 * B[k]) / 255;
    V[k] = A[k] * (0.35 + 0.65 * Lu[k]);
  }
  const ch = new Array(N).fill(''), co = new Array(N);
  const v = (r, c) => (r < 0 || c < 0 || r >= rows || c >= cols) ? 0 : V[r * cols + c];
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const k = r * cols + c;
    if (A[k] < 0.14) continue;
    const gx = v(r-1,c+1) + 2*v(r,c+1) + v(r+1,c+1) - v(r-1,c-1) - 2*v(r,c-1) - v(r+1,c-1);
    const gy = v(r+1,c-1) + 2*v(r+1,c) + v(r+1,c+1) - v(r-1,c-1) - 2*v(r-1,c) - v(r-1,c+1);
    const mag = Math.hypot(gx, gy);
    if (mag > 1.5 && A[k] < 0.85) {
      const ang = ((Math.atan2(gy, gx) * 180 / Math.PI) + 270) % 180;
      ch[k] = ang < 22.5 || ang >= 157.5 ? '-' : ang < 67.5 ? '\\' : ang < 112.5 ? '|' : '/';
    } else {
      ch[k] = RAMPE[1 + Math.round((0.12 + 0.88 * Lu[k]) * (RAMPE.length - 2))];
    }
    const m = Math.max(R[k], G[k], B[k], 1), f = m < 160 ? 160 / m : 1;
    co[k] = `rgb(${Math.min(255, R[k] * f) | 0},${Math.min(255, G[k] * f) | 0},${Math.min(255, B[k] * f) | 0})`;
  }
  const g = {cols, rows, ch, co};
  asciis.set(cle, g);
  return g;
}

const ic = n => '<svg class="ic" aria-hidden="true"><use href="#i-' + n + '"/></svg>';
/* ---------- Un écran de caractères qui se remplit petit à petit ---------- */
class Ecran {
  constructor(cv, o) {
    this.cv = cv; this.o = o; this.plantes = []; this.vent = false; this.anim = 0; this.own = null;
    this.avant = []; this.apres = []; this.gen = 0;
    this.ro = new ResizeObserver(() => this.taille()); this.ro.observe(cv);
  }
  async taille() {
    const r = this.cv.getBoundingClientRect(); if (!r.width || !r.height) return;
    const dpr = Math.min(2, devicePixelRatio || 1);
    this.w = r.width; this.h = r.height;
    this.cv.width = Math.round(r.width * dpr); this.cv.height = Math.round(r.height * dpr);
    this.ctx = this.cv.getContext('2d'); this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.fs = this.o.fs(this.w); this.cw = this.fs * 0.6; this.lh = this.fs * 1.12;
    this.cols = Math.floor(this.w / this.cw); this.rows = Math.floor(this.h / this.lh);
    this.refondre();
    const gen = ++this.gen;
    const liste = [...this.plantes].sort((a, b) => a.t0 - b.t0);
    liste.forEach(p => { p.place = false; });
    for (const p of liste) { if (gen !== this.gen) return; await this.preparer(p, false); }
  }
  refondre() { this.fond = this.o.fond && this.cols ? this.o.fond(this.cols, this.rows) : []; this.lancer(); }
  // cherche une place libre la plus proche de la position souhaitée : les fleurs ne se cachent jamais
  placer(p) {
    const g = p.g, marge = this.o.marge ?? 0, ecart = this.o.ecart ?? 0;
    const larg = p.cmax - p.cmin + 1;
    const lo = marge - p.cmin, hi = this.cols - marge - 1 - p.cmax;   // bornes de c0
    if (hi < lo) return Math.round((this.cols - g.cols) / 2);
    const pris = this.plantes.filter(q => q !== p && q.place && q.g).map(q => [q.c0 + q.cmin - ecart, q.c0 + q.cmax + ecart]).sort((a, b) => a[0] - b[0]);
    const voulu = Math.round(p.xf * this.cols - (p.cmin + p.cmax) / 2);
    let best = null, bd = Infinity;
    // intervalles libres pour la partie visible [c0+cmin, c0+cmax]
    let debut = marge;
    const essayer = (a, b) => {           // zone libre [a, b] en colonnes absolues
      if (b - a + 1 < larg) return;
      const cmin0 = a - p.cmin, cmax0 = b - p.cmax;
      const c = Math.max(cmin0, Math.min(cmax0, voulu));
      const d = Math.abs(c - voulu);
      if (d < bd) { bd = d; best = c; }
    };
    for (const [a, b] of pris) { essayer(debut, a - 1); debut = Math.max(debut, b + 1); }
    essayer(debut, this.cols - marge - 1);
    return best;
  }
  async preparer(p, neuf) {
    if (!this.cols) return;
    const [cols, rows] = this.o.dims(this, p);
    const g = await ascii(p.svg, Math.max(4, cols), Math.max(4, rows));
    if (!this.plantes.includes(p)) return;
    p.g = g;
    let cmin = g.cols, cmax = 0;
    for (let k = 0; k < g.ch.length; k++) if (g.ch[k]) { const c = k % g.cols; if (c < cmin) cmin = c; if (c > cmax) cmax = c; }
    p.cmin = Math.min(cmin, cmax); p.cmax = cmax;
    if (this.o.placer) {
      let c0 = this.placer(p);
      while (c0 === null && neuf && this.plantes.length > 1) {        // jardin plein : la plus ancienne laisse sa place
        const vieille = this.plantes.filter(q => q !== p).reduce((a, b) => a.t0 < b.t0 ? a : b);
        this.retirer(vieille);
        c0 = this.placer(p);
      }
      if (c0 === null) { this.retirer(p); return; }
      p.c0 = c0;
    } else p.c0 = Math.round(p.xf * this.cols - g.cols / 2);
    p.place = true;
    p.xf = (p.c0 + (p.cmin + p.cmax) / 2) / this.cols;
    p.r0 = this.rows - g.rows - Math.round(p.yb * this.rows);
    p.br = -1; let sc = 0, nc = 0;
    for (let r = g.rows - 1; r >= 0 && p.br < 0; r--) for (let c = 0; c < g.cols; c++) if (g.ch[r * g.cols + c]) { p.br = r; sc += c; nc++; }
    p.bc = nc ? Math.round(sc / nc) : g.cols >> 1;
    if (neuf || !p.ord || p.ord.length !== g.ch.length) {
      const dur = this.o.duree * (p.vit || 1);
      p.ord = new Float32Array(g.ch.length);
      for (let k = 0; k < p.ord.length; k++) p.ord[k] = ((g.rows - 1 - Math.floor(k / g.cols)) / g.rows) * dur + Math.random() * dur * 0.18;
      if (neuf) p.t0 = performance.now() + p.delai;
    }
    if (this.o.change) this.o.change();
    this.lancer();
  }
  ajouter(f, v, xf, prof, delai, vit) {
    const p = {f, v, svg: f.svg[v] || f.svg[0], xf, prof, yb: prof * (this.o.haut || 0), delai: CALME ? -1e6 : delai, vit, t0: performance.now() + 1e7 + this.plantes.length, phase: Math.random() * 6};
    this.plantes.push(p);
    this.plantes.sort((a, b) => b.prof - a.prof);
    this.preparer(p, true);
    return p;
  }
  retirer(p) { const i = this.plantes.indexOf(p); if (i >= 0) this.plantes.splice(i, 1); if (this.o.change) this.o.change(); this.lancer(); }
  vider() { this.plantes = []; this.gen++; if (this.o.change) this.o.change(); this.lancer(); }
  lancer() { if (!this.anim) this.anim = requestAnimationFrame(() => { this.anim = 0; if (this.dessiner(performance.now()) || this.vent) this.lancer(); }); }
  dessiner(now) {
    if (!this.ctx) return false;
    const {ctx, cols, rows, cw, lh} = this, N = cols * rows;
    const ch = new Array(N), co = new Array(N), own = new Int16Array(N).fill(-1);
    for (const e of this.fond) { ch[e[0]] = e[1]; co[e[0]] = e[2]; }
    const poser = (c, r, s, col) => { if (c >= 0 && c < cols && r >= 0 && r < rows) { const K = r * cols + c; ch[K] = s; co[K] = col; } };
    let occupe = false;
    for (const f of this.avant) occupe = f(now, poser, this) || occupe;
    this.plantes.forEach((p, i) => {
      const g = p.g; if (!g || !p.place) { occupe = true; return; }
      const el = now - p.t0; if (el < 0) { occupe = true; return; }
      if (this.o.touffe && p.br >= 0) {
        const r = p.r0 + p.br + 1, c = p.c0 + p.bc, w = Math.max(2, Math.round(g.cols * .1));
        for (let d = -w - 1; d <= w + 1; d++) poser(c + d, r, d % 3 ? '_' : '.', '#5a4630');
        for (let d = -w; d <= w; d++) poser(c + d, r - (Math.abs(d) < w / 2 ? 1 : 0), Math.abs(d) < 1 ? '|' : d < 0 ? (d % 2 ? '\\' : ',') : (d % 2 ? '/' : ','), Math.abs(d) < w / 2 ? '#3fae5a' : '#2c8a45');
      }
      for (let r = 0; r < g.rows; r++) {
        const gr = p.r0 + r; if (gr < 0 || gr >= rows) continue;
        const sw = this.vent ? Math.round(Math.sin(now / 700 + p.phase) * 2.4 * ((g.rows - r) / g.rows) ** 1.6) : 0;
        for (let c = 0; c < g.cols; c++) {
          const k = r * g.cols + c, s = g.ch[k]; if (!s) continue;
          const gc = p.c0 + c + sw; if (gc < 0 || gc >= cols) continue;
          const dt = el - p.ord[k]; if (dt < 0) { occupe = true; continue; }
          const K = gr * cols + gc;
          if (dt < 220) { occupe = true; ch[K] = BRUIT[(Math.random() * BRUIT.length) | 0]; co[K] = '#3fb950'; }
          else { ch[K] = s; co[K] = g.co[k]; }
          own[K] = i;
        }
      }
    });
    for (const f of this.apres) occupe = f(now, poser, this) || occupe;
    ctx.clearRect(0, 0, this.w, this.h);
    ctx.font = `${this.fs}px "JetBrains Mono", ui-monospace, Menlo, monospace`;
    ctx.textBaseline = 'top';
    let last = '';
    for (let K = 0; K < N; K++) {
      if (!ch[K]) continue;
      if (co[K] !== last) ctx.fillStyle = last = co[K];
      ctx.fillText(ch[K], (K % cols) * cw, Math.floor(K / cols) * lh);
    }
    this.own = own;
    return occupe;
  }
  touche(x, y) {
    if (!this.own) return null;
    const c = Math.floor(x / this.cw), r = Math.floor(y / this.lh);
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      const K = (r + dr) * this.cols + c + dc;
      if (c + dc >= 0 && c + dc < this.cols && K >= 0 && K < this.own.length && this.own[K] >= 0) return this.plantes[this.own[K]];
    }
    return null;
  }
}

/* ---------- Le jardin ---------- */
const HAUT = 0.2;
let sauveId = 0;
const taillePx = e => Math.min(Math.max(e.w < 600 ? e.w * 0.42 : 165, e.w * 0.2), 290);
const jardinEcran = new Ecran($('#ecran'), {
  fs: w => w < 600 ? 6 : w < 1000 ? 7 : w < 1400 ? 8 : w < 1800 ? 9 : w < 2200 ? 10 : w < 2800 ? 12 : 14,
  haut: HAUT, duree: 1600, touffe: true, marge: 2, ecart: 2, placer: true,
  change() { compte(); clearTimeout(sauveId); sauveId = setTimeout(sauverAuto, 700); },
  dims(e, p) {
    const px = (1.05 - p.prof * 0.4) * taillePx(e);
    let cols = Math.round(px / e.cw), rows = Math.round(cols * e.cw * 1.3 / e.lh);
    const lim = Math.floor(e.rows * (1 - p.prof * HAUT) - 4);
    if (rows > lim) { cols = Math.round(cols * lim / rows); rows = lim; }
    return [cols, rows];
  },
  fond(cols, rows) {
    const t = [], herbe = "\\|/,;'`.w", sol = Math.round(rows * (1 - HAUT - 0.1));
    const P = (r, c, s, col) => t.push([r * cols + c, s, col]);
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const h = (c * 7 + r * 13 + ((c * r) % 5)) % 97;
      if (r >= sol) {
        const k = (r - sol) / (rows - sol);
        if (r === sol) { if (h % 2) P(r, c, h % 3 ? '_' : '.', '#244a2c'); }
        else if (h % 100 < 22 + 50 * k) P(r, c, herbe[h % herbe.length], k > .5 ? (h % 2 ? '#22783a' : '#1c5f2e') : (h % 2 ? '#1a5229' : '#143d20'));
      } else if (ambiance === 'nuit' && r < sol - 3 && r > 3 && h < 3) P(r, c, h ? '.' : '*', '#4a5466');
      else if (ambiance === 'jour' && r < sol - 3 && h === 0 && r < rows * .5) P(r, c, '.', '#3e6a8c');
    }
    const R0 = Math.min(rows, cols / 2);
    if (ambiance === 'jour') {
      const sc = Math.round(cols * .84), sr = Math.max(6, Math.round(rows * .16)), R = Math.max(3, Math.round(R0 * .06));
      for (let r = -R * 2; r <= R * 2; r++) for (let c = -R * 4; c <= R * 4; c++) {
        const d = Math.hypot(c / 2, r);
        if (d <= R) P(sr + r, sc + c, d < R * .5 ? '@' : d < R * .8 ? '#' : 'o', d < R * .6 ? '#ffe27a' : '#ffc94a');
        else if (d < R * 1.9 && Math.abs(Math.round(Math.atan2(r, c / 2) / (Math.PI / 6)) * (Math.PI / 6) - Math.atan2(r, c / 2)) < .07) P(sr + r, sc + c, '·', '#e8b84a');
      }
      for (const [fx, fy, l] of [[.3, .14, 9], [.52, .08, 12], [.66, .24, 7]]) {
        const c0 = Math.round(cols * fx), r0 = Math.round(rows * fy) + 3, L = Math.round(l * cols / 120) + 4;
        for (let i = 0; i < L; i++) { P(r0, c0 + i + 2, i % 2 ? '~' : '-', '#8fb3cc'); P(r0 + 1, c0 + i, i % 3 ? '~' : '=', '#a9c6da'); }
      }
    } else {
      const mc = Math.round(cols * .86), mr = Math.max(6, Math.round(rows * .14)), R = Math.max(3, Math.round(R0 * .07));
      for (let r = -R; r <= R; r++) for (let c = -R * 2; c <= R * 2; c++) {
        const d = Math.hypot(c / 2, r), d2 = Math.hypot(c / 2 - R * .55, r + R * .15);
        if (d <= R && d2 > R * .78) P(mr + r, mc + c, d > R * .8 ? '(' : d2 < R * .95 ? ')' : '@', d > R * .8 ? '#bdb7a0' : '#f1ead0');
      }
    }
    return t;
  },
});

// lucioles la nuit
const lucioles = Array.from({length: 14}, () => ({x: Math.random(), y: hasard(.35, .85), p: Math.random() * 6, v: hasard(.4, 1)}));
jardinEcran.avant.push((now, poser, e) => {
  if (ambiance !== 'nuit' || CALME) return false;
  for (const l of lucioles) {
    const x = (l.x + Math.sin(now / 2600 * l.v + l.p) * .04 + 1) % 1, y = l.y + Math.sin(now / 1700 * l.v + l.p * 2) * .03;
    const b = (Math.sin(now / 500 * l.v + l.p) + 1) / 2;
    if (b > .25) poser(Math.round(x * e.cols), Math.round(y * e.rows), b > .7 ? '*' : '·', b > .7 ? '#f6f08a' : '#b8b24a');
  }
  return true;
});
// pluie
const gouttes = [];
jardinEcran.apres.push((now, poser, e) => {
  if (etat.pluie && gouttes.length < e.cols * 0.9) for (let i = 0; i < 3; i++) gouttes.push({x: Math.random() * e.cols, y: -Math.random() * 8, v: hasard(.5, .9)});
  if (!gouttes.length) return false;
  const vx = e.vent ? .25 : .08;
  for (let i = gouttes.length - 1; i >= 0; i--) {
    const g = gouttes[i]; g.y += g.v; g.x += vx;
    const sol = e.rows * (1 - HAUT * .5) + (i % 7) * 2;
    if (g.y > sol) { poser(Math.round(g.x), Math.round(sol), '.', '#79c0ff'); gouttes.splice(i, 1); continue; }
    poser(Math.round(g.x), Math.round(g.y), e.vent ? '/' : '|', '#4f86c6');
  }
  return true;
});
// automne : des pétales tombent des fleurs
const feuilles = [];
jardinEcran.apres.push((now, poser, e) => {
  if (etat.automne && feuilles.length < 70 && Math.random() < .5) {
    const p = choix(e.plantes.filter(q => q.g && q.place && now - q.t0 > 1800));
    if (p) for (let t = 0; t < 30; t++) {
      const r = Math.floor(Math.random() * p.g.rows * .55), c = Math.floor(Math.random() * p.g.cols), k = r * p.g.cols + c;
      if (p.g.ch[k]) { feuilles.push({x: p.c0 + c, y: p.r0 + r, vx: hasard(-.15, .15), v: hasard(.12, .3), ch: choix(['*', 'o', '.', '`', ',']), co: p.g.co[k], ph: Math.random() * 6}); break; }
    }
  }
  if (!feuilles.length) return etat.automne;
  for (let i = feuilles.length - 1; i >= 0; i--) {
    const f = feuilles[i]; f.y += f.v; f.x += f.vx + Math.sin(now / 400 + f.ph) * .15 + (e.vent ? .2 : 0);
    if (f.y > e.rows - 1) { feuilles.splice(i, 1); continue; }
    poser(Math.round(f.x), Math.round(f.y), f.ch, f.co);
  }
  return true;
});

/* ---------- Annuler, sauvegarde automatique ---------- */
const pile = [];
function memo() { pile.push(jardinEcran.plantes.slice()); if (pile.length > 25) pile.shift(); }
function annuler() {
  if (!pile.length) return ecrire('<span class="c"># rien à annuler</span>');
  const avant = pile.pop(), now = performance.now();
  jardinEcran.gen++;
  jardinEcran.plantes = avant;
  avant.forEach(p => { if (p.t0 > now) p.t0 = now - 1e6; });
  jardinEcran.o.change(); jardinEcran.lancer();
  ecrire('<span class="ok">[OK]</span> annulé · <span class="o">' + avant.length + '</span> fleurs');
}
function sauverAuto() {
  const plantes = jardinEcran.plantes.filter(p => p.place).map(p => ({id: p.f.id, v: p.v, x: +p.xf.toFixed(3), p: +p.prof.toFixed(3)}));
  garder('jardin-sauve', {plantes, quand: Date.now()});
}
/* ---------- Partager un jardin par lien ---------- */
const b36 = (n, l) => Math.max(0, n).toString(36).padStart(l, '0').slice(-l);
const plantesActuelles = () => jardinEcran.plantes.filter(p => p.place).map(p => ({id: p.f.id, v: p.v, x: +p.xf.toFixed(3), p: +p.prof.toFixed(3)}));
function coder(pl) {
  return pl.map(q => [FLEURS.findIndex(f => f.id === q.id), q]).filter(([i]) => i >= 0)
    .map(([i, q]) => b36(i, 2) + b36(Math.min(35, q.v || 0), 1) + b36(Math.round(q.x * 1000), 2) + b36(Math.round(q.p * 35), 1)).join('');
}
function decoder(s) {
  const out = [];
  for (let k = 0; k + 6 <= s.length && out.length < 30; k += 6) {
    const f = FLEURS[parseInt(s.slice(k, k + 2), 36)]; if (!f) continue;
    out.push({id: f.id, v: Math.min(f.svg.length - 1, parseInt(s[k + 2], 36) || 0), x: Math.min(1, (parseInt(s.slice(k + 3, k + 5), 36) || 0) / 1000), p: (parseInt(s[k + 5], 36) || 0) / 35});
  }
  return out;
}
function poser(pl) {
  memo(); jardinEcran.vider();
  pl.forEach((q, i) => { const f = tout().find(x => x.id === q.id); if (f) jardinEcran.ajouter(f, q.v || 0, q.x, q.p, i * 120, 1); });
}
function copier(url, quoi) {
  const ok = () => ecrire('<span class="ok">[OK]</span> ' + quoi + ' copié');
  const non = () => ecrire('<span class="c"># ' + esc(url) + '</span>');
  try { navigator.clipboard.writeText(url).then(ok, non); } catch (e) { non(); }
}
function partager() {
  const code = coder(plantesActuelles());
  if (!code) return ecrire('<span class="c"># le jardin est vide : plantez d’abord quelques fleurs</span>');
  const url = location.href.split('#')[0] + '#j=' + code;
  if (navigator.share) navigator.share({title: 'Mon jardin Flower World', text: 'Regarde mon jardin de fleurs du monde', url}).then(() => ecrire('<span class="ok">[OK]</span> jardin partagé'), () => {});
  else copier(url, 'lien du jardin');
}
function routeJardin() {
  const m = location.hash.match(/^#j=([0-9a-z]+)$/); if (!m) return false;
  const pl = decoder(m[1]); if (!pl.length) return false;
  poser(pl);
  toast('Jardin partagé · ' + pl.length + ' fleurs');
  try { history.replaceState(null, '', location.pathname + location.search); } catch (e) {}
  return true;
}
addEventListener('hashchange', routeJardin);

/* ---------- Mes jardins ---------- */
let collection = lire('jardin-collection', []);
const quand = t => new Date(t).toLocaleDateString('fr-FR', {day: 'numeric', month: 'short'});
function jardinsUI() {
  $('#j-compte').textContent = collection.length + ' / 8 enregistrés';
  $('#j-liste').innerHTML = collection.length ? collection.map((c, i) => {
    const noms = [...new Set(c.plantes.map(q => (tout().find(f => f.id === q.id) || {}).nom).filter(Boolean))].slice(0, 3).join(', ');
    return `<div class="jl"><div class="jt"><b>${esc(c.nom)}</b><span>${c.plantes.length} fleurs · ${quand(c.quand)} · ${esc(noms)}</span></div>` +
      `<button class="btn" data-ouvrir="${i}">ouvrir</button><button class="ib" data-suppr="${i}" aria-label="Supprimer ${esc(c.nom)}">${ic('x')}</button></div>`;
  }).join('') : '<div class="j-vide">Aucun jardin enregistré.<br>Donnez un nom au jardin actuel pour le garder.</div>';
}
function enregistrer(nom) {
  const plantes = plantesActuelles();
  if (!plantes.length) return ecrire('<span class="c"># le jardin est vide</span>');
  nom = (nom || 'Jardin ' + (collection.length + 1)).trim().slice(0, 24);
  collection = [{nom, quand: Date.now(), plantes}, ...collection.filter(c => c.nom !== nom)].slice(0, 8);
  garder('jardin-collection', collection); jardinsUI();
  ecrire('<span class="ok">[OK]</span> « ' + esc(nom) + ' » enregistré · jardins() pour le rouvrir');
}
$('#j-form').onsubmit = e => { e.preventDefault(); enregistrer($('#j-nom').value); $('#j-nom').value = ''; };
$('#j-liste').onclick = e => {
  const o = e.target.closest('[data-ouvrir]'), s = e.target.closest('[data-suppr]');
  if (o) { const c = collection[+o.dataset.ouvrir]; poser(c.plantes); panneau('jardins', false); toast('« ' + esc(c.nom) + ' »'); }
  if (s) { collection.splice(+s.dataset.suppr, 1); garder('jardin-collection', collection); jardinsUI(); }
};
$('#j-partager').onclick = () => partager();

function restaurer() {
  const s = lire('jardin-sauve', null);
  if (!s || !Array.isArray(s.plantes) || !s.plantes.length) return false;
  jardinEcran.vider();
  s.plantes.forEach((q, i) => { const f = tout().find(x => x.id === q.id); if (f) jardinEcran.ajouter(f, q.v || 0, q.x, q.p, i * 120, 1); });
  ecrire('<span class="c"># votre jardin est de retour · ' + s.plantes.length + ' fleurs</span>');
  return true;
}

function compte() {
  const n = jardinEcran.plantes.length;
  vide.hidden = n > 0;
  $('#indice').hidden = n > 2;
}
function planter(f, v, x, delai, prof) {
  jardinEcran.ajouter(f, v ?? Math.floor(Math.random() * f.svg.length), (x ?? hasard(4, 96)) / 100, prof ?? hasard(0, 1), (delai || 0) * 1000, etat.pluie ? .45 : 1);
}

function montrerBulle(p, px, py) {
  const f = p.f;
  if (montrerBulle.p === p) { montrerBulle.p = null; bulle.style.opacity = 0; ouvrir(f, p.v, p); return; }
  bulle.innerHTML = '<b>' + esc(f.nom) + '</b> <span class="s">' + esc(f.pays) + '</span><br><span class="c">toucher encore : la fiche</span>';
  const w = $('#scene').clientWidth;
  bulle.style.left = Math.min(Math.max(px, 110), w - 110) + 'px';
  bulle.style.top = Math.max(py - 8, 60) + 'px';
  bulle.style.opacity = 1;
  clearTimeout(montrerBulle.t);
  montrerBulle.p = p;
  montrerBulle.t = setTimeout(() => { bulle.style.opacity = 0; montrerBulle.p = null; }, 2600);
}
$('#ecran').addEventListener('click', e => {
  $('#pop').classList.remove('ouvert');
  const r = e.currentTarget.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  const p = jardinEcran.touche(x, y);
  if (p) return montrerBulle(p, x, y);
  bulle.style.opacity = 0; montrerBulle.p = null;
  if (y > r.height * (1 - HAUT - 0.16)) {           // on touche le sol : on sème ici
    memo();
    const f = choix(filtre());
    planter(f, null, x / r.width * 100, 0, Math.min(1, Math.max(0, (r.height - y) / r.height / HAUT)));
    toast(esc(f.nom) + ' <span class="s">' + esc(f.pays) + '</span>');
  }
});

function combien() {
  const e = jardinEcran; if (!e.cols) return 6;
  const larg = taillePx(e) * .8 * .62 / e.cw + (e.o.ecart || 0) * 2;
  return Math.max(3, Math.min(12, Math.floor((e.cols - 4) / larg)));
}
function jardin(nb) {
  memo();
  jardinEcran.vider();
  const liste = melange(filtre());
  nb = nb || combien();
  for (let i = 0; i < nb; i++) planter(liste[i % liste.length], null, (i + .5) * 100 / nb + hasard(-3, 3), i * .18);
  return nb;
}

function mettreAmbiance(a, dire) {
  ambiance = a; garder('jardin-ambiance', a);
  $('#scene').classList.toggle('jour', a === 'jour');
  presser('b-jour', a === 'jour'); presser('b-nuit', a === 'nuit');
  $('#b-ambiance').innerHTML = ic(a === 'jour' ? 'soleil' : 'lune');
  jardinEcran.refondre();
  if (dire) ecrire(a === 'jour' ? '<span class="c"># ☼ le soleil se lève sur le jardin</span>' : '<span class="c"># ☾ la nuit tombe, les lucioles s’allument</span>');
}

function puces() {
  const b = (r, cls) => `<button ${cls || ''} data-c='region("${esc(r)}")' aria-pressed="${r === region}">${r === 'Tout' ? 'Tout le monde' : esc(r)}</button>`;
  $('#pop').innerHTML = ['Tout', ...REGIONS].map(r => b(r, 'role="menuitem"')).join('');
  $('#b-region').innerHTML = ic('globe') + '<span>' + (region === 'Tout' ? 'Tout le monde' : esc(region)) + '</span>' + ic('chev').replace('class="ic"', 'class="ic chev"');
}
$('#b-region').onclick = e => { e.stopPropagation(); $('#pop').classList.toggle('ouvert'); };
document.addEventListener('click', e => { if (!e.target.closest('#pop, #b-region')) $('#pop').classList.remove('ouvert'); });

/* ---------- Fleur du jour, favoris ---------- */
const aujourdhui = () => { const d = new Date(); return d.getFullYear() * 1000 + (d.getMonth() + 1) * 40 + d.getDate(); };
const fleurDuJour = () => FLEURS[(aujourdhui() * 2654435761 >>> 0) % FLEURS.length];
let favoris = new Set(lire('jardin-favoris', []));
const garderFavoris = () => garder('jardin-favoris', [...favoris]);

/* ---------- Carnet de découvertes ---------- */
let vus = new Set(lire('jardin-vus', []).filter(id => FLEURS.some(f => f.id === id)));
function majCarnet() {
  $('#t-carnet').textContent = vus.size + '/' + FLEURS.length;
}
function decouvrir(f) {
  if (!f || !FLEURS.includes(f) || vus.has(f.id)) return;
  vus.add(f.id); garder('jardin-vus', [...vus]); majCarnet();
  if (vus.size === FLEURS.length) setTimeout(() => ecrire('<span class="ok">✿ carnet complet !</span> vous avez découvert les ' + FLEURS.length + ' fleurs'), 600);
}
function carnet() {
  ecrire('▤ carnet : <span class="o">' + vus.size + '</span>/' + FLEURS.length + ' fleurs découvertes', !$('.app').classList.contains('console-ouverte'));
  REGIONS.forEach(r => {
    const l = FLEURS.filter(f => f.region === r), k = l.filter(f => vus.has(f.id)).length;
    const barre = '█'.repeat(Math.round(10 * k / l.length)) + '░'.repeat(10 - Math.round(10 * k / l.length));
    ecrire('  <span class="s">' + esc(r.padEnd(10)) + '</span> <span class="ok">' + barre + '</span> ' + k + '/' + l.length, true);
  });
  hFiltre = vus.size < FLEURS.length ? '○ À découvrir' : 'Tout';
  COMMANDES.herbier();
}

/* ---------- Le saviez-vous ? ---------- */
let savoirF = null;
function savoir() {
  savoirF = choix(FLEURS.filter(f => f !== savoirF));
  const el = $('#savoir-txt'), t = $('#savoir .titre'); el.style.opacity = t.style.opacity = 0;
  setTimeout(() => {
    $('#savoir-nom').textContent = savoirF.nom + ' · ' + savoirF.pays;
    el.textContent = savoirF.fait; el.style.opacity = t.style.opacity = 1;
  }, 260);
}
$('#savoir').onclick = () => { if (savoirF) ouvrir(savoirF); };
setInterval(() => { if (!document.hidden && !$('.app').classList.contains('zen')) savoir(); }, 15000);

/* ---------- Musique d'ambiance (générée, sans fichier) ---------- */
const musique = {
  ctx: null, maitre: null, ids: [], k: 0,
  demarrer() {
    const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return;
    this.arreter(true);
    const ctx = this.ctx = new AC();
    if (ctx.state === 'suspended') ctx.resume();
    const m = this.maitre = ctx.createGain(); m.gain.value = 0; m.connect(ctx.destination);
    m.gain.linearRampToValueAtTime(.5, ctx.currentTime + 4);
    // écho doux
    const d = ctx.createDelay(2), fb = ctx.createGain(), lp = ctx.createBiquadFilter();
    d.delayTime.value = .48; fb.gain.value = .42; lp.type = 'lowpass'; lp.frequency.value = 1800;
    d.connect(lp); lp.connect(fb); fb.connect(d); lp.connect(m);
    this.echo = d;
    const f = n => 440 * Math.pow(2, (n - 69) / 12);
    const accords = [[48, 55, 64, 71], [45, 52, 60, 67], [41, 48, 57, 64], [43, 50, 59, 66]];
    const gamme = [72, 74, 76, 79, 81, 84, 86, 88];
    const nappe = () => {
      const t = ctx.currentTime, ac = accords[this.k++ % accords.length];
      ac.forEach(n => [-4, 4].forEach(det => {
        const o = ctx.createOscillator(), g = ctx.createGain(), fl = ctx.createBiquadFilter();
        o.type = 'triangle'; o.frequency.value = f(n); o.detune.value = det;
        fl.type = 'lowpass'; fl.frequency.value = 700;
        g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(.035, t + 3); g.gain.linearRampToValueAtTime(0, t + 10);
        o.connect(fl); fl.connect(g); g.connect(m); o.start(t); o.stop(t + 10.2);
      }));
    };
    const goutte = () => {
      const t = ctx.currentTime, o = ctx.createOscillator(), g = ctx.createGain();
      o.type = 'sine'; o.frequency.value = f(gamme[Math.floor(Math.random() * gamme.length)]);
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(.05, t + .02); g.gain.exponentialRampToValueAtTime(.0005, t + 2.6);
      o.connect(g); g.connect(m); g.connect(d); o.start(t); o.stop(t + 2.7);
      this.ids.push(setTimeout(goutte, 900 + Math.random() * 2600));
    };
    nappe(); this.ids.push(setInterval(nappe, 8000)); this.ids.push(setTimeout(goutte, 1500));
  },
  arreter(vite) {
    this.ids.forEach(i => { clearTimeout(i); clearInterval(i); }); this.ids = [];
    const ctx = this.ctx; if (!ctx) return;
    this.ctx = null;
    try { this.maitre.gain.cancelScheduledValues(ctx.currentTime); this.maitre.gain.setValueAtTime(this.maitre.gain.value, ctx.currentTime); this.maitre.gain.linearRampToValueAtTime(0, ctx.currentTime + (vite ? .05 : 1.2)); } catch (e) {}
    setTimeout(() => ctx.close().catch(() => {}), vite ? 100 : 1400);
  },
};
document.addEventListener('visibilitychange', () => { const c = musique.ctx; if (c) document.hidden ? c.suspend() : c.resume(); });

/* ---------- Mode zen ---------- */
let zenId = null, sonZen = lire('jardin-zen-son', true);
function majSon() { $('#zen-son').innerHTML = ic(sonZen ? 'note' : 'muet'); $('#zen-son').setAttribute('aria-label', sonZen ? 'Couper la musique' : 'Remettre la musique'); }
function reveil() {
  const c = $('#zen-ctl'), s = $('#scene'); c.classList.add('reveil'); s.classList.remove('calme');
  clearTimeout(reveil.t); reveil.t = setTimeout(() => { c.classList.remove('reveil'); s.classList.add('calme'); }, 2500);
}
/* plein écran + écran qui ne s'éteint pas pendant le zen */
let veille = null;
function pleinEcran(on) {
  const d = document, el = d.documentElement;
  try {
    if (on && !(d.fullscreenElement || d.webkitFullscreenElement)) {
      const f = el.requestFullscreen || el.webkitRequestFullscreen;
      if (f) { const r = f.call(el, {navigationUI: 'hide'}); if (r && r.catch) r.catch(() => {}); }
    } else if (!on && (d.fullscreenElement || d.webkitFullscreenElement)) {
      const f = d.exitFullscreen || d.webkitExitFullscreen; if (f) { const r = f.call(d); if (r && r.catch) r.catch(() => {}); }
    }
  } catch (e) {}
  try {
    if (on && navigator.wakeLock && !veille) navigator.wakeLock.request('screen').then(v => { veille = v; v.addEventListener('release', () => { veille = null; }); }, () => {});
    if (!on && veille) { veille.release(); veille = null; }
  } catch (e) {}
}
const quitteEcran = () => { if (!(document.fullscreenElement || document.webkitFullscreenElement) && $('.app').classList.contains('zen')) zen(false); };
document.addEventListener('fullscreenchange', quitteEcran);
document.addEventListener('webkitfullscreenchange', quitteEcran);
document.addEventListener('visibilitychange', () => { if (!document.hidden && $('.app').classList.contains('zen') && navigator.wakeLock && !veille) pleinEcran(true); });
function zen(on) {
  on = on ?? !$('.app').classList.contains('zen');
  $('.app').classList.toggle('zen', on);
  document.body.classList.toggle('zen-on', on);
  $('#zen-ctl').hidden = !on;
  pleinEcran(on);
  clearInterval(zenId); zenId = null;
  if (on) {
    $$('.panneau.ouvert').forEach(p => panneau(p.id, false)); menu(false);
    if (!jardinEcran.vent) { jardinEcran.vent = true; jardinEcran.lancer(); presser('b-vent', true); }
    if (!jardinEcran.plantes.length) jardin();
    zenId = setInterval(() => { if (!document.hidden) planter(choix(filtre()), null, null, 0); }, 4200);
    if (sonZen) musique.demarrer();
    majSon(); reveil();
  } else { musique.arreter(); ecrire('<span class="c"># fin du mode zen</span>', true); }
}
$('#zen-sortie').onclick = e => { e.stopPropagation(); zen(false); };
$('#zen-son').onclick = e => {
  e.stopPropagation(); sonZen = !sonZen; garder('jardin-zen-son', sonZen); majSon(); reveil();
  if (sonZen) musique.demarrer(); else musique.arreter();
};
$('#scene').addEventListener('pointerdown', () => { if ($('.app').classList.contains('zen')) reveil(); });
$('#scene').addEventListener('mousemove', () => { if ($('.app').classList.contains('zen')) reveil(); });

/* ---------- Accueil (3 étapes) ---------- */
const accueilEcran = new Ecran($('#a-img'), {fs: w => w < 320 ? 5 : 6, duree: 2400, dims: e => [e.cols, e.rows]});
let aPage = 0;
function accueilPage(p) {
  aPage = p;
  $$('.a-page').forEach((s, i) => s.hidden = i !== p);
  $$('.points i').forEach((d, i) => d.classList.toggle('on', i === p));
  $('#a-suiv').textContent = p === 2 ? 'commencer' : 'suivant';
  $('#a-passer').hidden = p === 2;
}
function accueil() {
  const f = fleurDuJour();
  $('#a-jour').innerHTML = ic('soleil') + 'Fleur du jour : <span class="s">' + esc(f.nom) + '</span> · ' + esc(f.pays);
  $('#a-regions').innerHTML = REGIONS.map(r => '<span>' + esc(r) + ' <b>' + FLEURS.filter(x => x.region === r).length + '</b></span>').join('');
  const rec = lire('jardin-quiz-record', 0);
  $('#a-vus').textContent = vus.size; $('#a-fav').textContent = favoris.size; $('#a-rec').textContent = rec;
  $('#a-barre').style.width = Math.max(2, 100 * vus.size / FLEURS.length) + '%';
  $('#a-carnet-txt').textContent = vus.size ? vus.size + ' fleurs découvertes sur ' + FLEURS.length + '. Il en reste ' + (FLEURS.length - vus.size) + ' !'
    : 'Chaque fiche ouverte ajoute une fleur à votre carnet. Saurez-vous trouver les ' + FLEURS.length + ' ?';
  accueilPage(0);
  panneau('accueil', true);
  garder('jardin-bienvenue', 1);
  accueilEcran.taille().then(() => { accueilEcran.vider(); accueilEcran.ajouter(f, 0, .5, 0, 200); });
}
$('#a-suiv').onclick = () => aPage < 2 ? accueilPage(aPage + 1) : panneau('accueil', false);
$('#a-passer').onclick = () => panneau('accueil', false);


/* ---------- Menu ---------- */
function menu(on) {
  on = on ?? !$('#menu').classList.contains('ouvert');
  $('#menu').classList.toggle('ouvert', on); $('#voile').classList.toggle('ouvert', on);
  $('#menu').setAttribute('aria-hidden', !on);
  const rec = lire('jardin-quiz-record', 0);
  $('#m-record').textContent = rec ? 'record du quiz : ' + rec : '';
  if (on) $('#menu').focus({preventScroll: true});
}
$('#voile').onclick = () => menu(false);
$('#fermer-menu').onclick = () => menu(false);
let couleurChoisie = 'rose';
$('#c-couleurs').innerHTML = Object.keys(COULEURS).map(k => {
  const c = COULEURS[k], fond = c ? `hsl(${c[0]} ${c[1]}% ${c[2]}%)` : 'conic-gradient(red,orange,yellow,lime,cyan,blue,magenta,red)';
  return `<button type="button" data-couleur="${k}" aria-label="${k}" aria-pressed="${k === couleurChoisie}" style="background:${fond}"></button>`;
}).join('');
$('#c-couleurs').onclick = e => { const b = e.target.closest('[data-couleur]'); if (!b) return; couleurChoisie = b.dataset.couleur; $$('#c-couleurs button').forEach(x => x.setAttribute('aria-pressed', x === b)); };
$('#c-petales').oninput = e => { $('#c-nb').textContent = e.target.value; };
$('#c-go').onclick = () => {
  const nom = $('#c-nom').value.trim().replace(/"/g, '');
  executer(`creer(couleur="${couleurChoisie}", petales=${$('#c-petales').value}, forme="${$('#c-forme').value}"${nom ? `, nom="${nom}"` : ''})`);
  menu(false);
};

/* ---------- Panneaux ---------- */
function panneau(id, on) { if (id === 'fiche' && !on && window.speechSynthesis) speechSynthesis.cancel(); $('#' + id).classList.toggle('ouvert', on); if (on) $('#' + id + ' .feuille').focus({preventScroll: true}); }
$$('.feuille, #menu').forEach(f => f.tabIndex = -1);
$$('.panneau').forEach(p => {
  p.addEventListener('click', e => { if (e.target === p || e.target.closest('.fermer')) panneau(p.id, false); });
});

/* L'herbier : recherche, filtres, cartes dessinées quand elles apparaissent */
const optCarte = {fs: () => 5, duree: 1400, dims: e => [e.cols, e.rows]};
let grilleGen = 0, hFiltre = 'Tout';
function filtres() {
  const groupes = ['Tout', '♥\uFE0E Favoris', '○ À découvrir', ...REGIONS, ...(creations.length ? ['Mes créations'] : [])];
  $('#h-filtres').innerHTML = groupes.map(g => `<button data-g="${esc(g)}" aria-pressed="${g === hFiltre}">${esc(g)}</button>`).join('');
}
$('#h-filtres').onclick = e => { const b = e.target.closest('[data-g]'); if (!b) return; hFiltre = b.dataset.g; filtres(); grille(); };
$('#h-recherche').oninput = () => grille();
function grille() {
  const q = norm($('#h-recherche').value.trim());
  const ok = f => (!q || norm(f.nom + ' ' + f.pays + ' ' + f.latin + ' ' + f.region).includes(q)) &&
    (hFiltre === 'Tout' || (hFiltre.startsWith('♥') ? favoris.has(f.id) : hFiltre.startsWith('○') ? !vus.has(f.id) && FLEURS.includes(f) : f.region === hFiltre));
  const groupes = [...REGIONS, 'Mes créations'];
  let n = 0;
  $('#grille').innerHTML = groupes.map(r => {
    const l = tout().filter(f => f.region === r && ok(f)); n += l.length;
    if (!l.length) return '';
    return `<h3 class="region-titre">${esc(r)}</h3>` + l.map(f =>
      `<button class="carte" data-id="${esc(f.id)}"><canvas aria-hidden="true"></canvas><b>${esc(f.nom)}</b><span>${esc(f.pays)}</span>${favoris.has(f.id) ? '<i class="coeur">♥&#xFE0E;</i>' : ''}${vus.has(f.id) ? '<i class="vu" title="découverte">✓</i>' : ''}</button>`).join('');
  }).join('');
  $('#h-rien').hidden = n > 0;
  $('#h-compte').textContent = n + ' / ' + tout().length + ' · carnet ' + vus.size + '/' + FLEURS.length;
  const vague = ++grilleGen, toiles = $$('.carte canvas');
  let i = 0;
  const suivante = () => {
    if (vague !== grilleGen || !$('#herbier').classList.contains('ouvert')) return;
    const c = toiles[i++]; if (!c) return;
    const f = tout().find(x => x.id === c.closest('.carte').dataset.id);
    const e = new Ecran(c, optCarte);
    e.taille().then(() => { e.ajouter(f, 0, .5, 0, 0); setTimeout(suivante, 40); });
  };
  suivante();
}
$('#grille').onclick = e => { const c = e.target.closest('.carte'); if (c) { panneau('herbier', false); executer('fiche("' + c.dataset.id + '")'); } };

/* La fiche */
const ficheEcran = new Ecran($('#f-img'), {fs: w => w < 320 ? 5 : 6, duree: 2200, dims: e => [e.cols, e.rows]});
let ficheP = null;
function ouvrir(f, v, plante) {
  ficheF = f; ficheV = v ?? 0; ficheP = plante || null;
  decouvrir(f);
  $('#f-titre').textContent = f.nom;
  $('#f-sortie').innerHTML =
    '<span class="ok">&gt;&gt;&gt;</span> <span class="f">fiche</span>(' + str(f.id) + ')\n' +
    '<span class="f">Fleur</span>(\n' +
    '  <span class="v">nom</span>=' + str(f.nom) + ',\n' +
    '  <span class="v">latin</span>=' + str(f.latin) + ',\n' +
    '  <span class="v">pays</span>=' + str(f.pays) + ',\n' +
    '  <span class="v">region</span>=' + str(f.region) + ',\n' +
    '  <span class="v">variante</span>=<span class="o">' + (ficheV + 1) + '</span>/<span class="o">' + f.svg.length + '</span>,\n)\n' +
    '<span class="c"># ' + esc(f.fait) + '</span>';
  const fav = favoris.has(f.id);
  $('#f-fav').setAttribute('aria-pressed', fav); $('#f-fav').textContent = fav ? '♥\uFE0E favori' : '♡ favori';
  $('#f-arracher').hidden = !ficheP;
  const vois = melange(FLEURS.filter(x => x.region === f.region && x !== f)).sort((x, y) => vus.has(x.id) - vus.has(y.id)).slice(0, 4);
  $('#f-voisines').innerHTML = vois.length ? 'Aussi en ' + esc(f.region) + '<div>' + vois.map(x => `<button data-id="${esc(x.id)}">${esc(x.nom)}${vus.has(x.id) ? '<i>✓</i>' : ''}</button>`).join('') + '</div>' : '';
  if (window.speechSynthesis) speechSynthesis.cancel();
  $('#f-planter').hidden = !!ficheP;
  panneau('fiche', true);
  ficheEcran.taille().then(() => { ficheEcran.vider(); ficheEcran.ajouter(f, ficheV, .5, 0, 150); });
}
$('#f-voisines').onclick = e => { const b = e.target.closest('[data-id]'); if (b) ouvrir(FLEURS.find(x => x.id === b.dataset.id)); };
$('#f-ecouter').hidden = !window.speechSynthesis;
$('#f-ecouter').onclick = () => {
  const s = window.speechSynthesis; if (!s || !ficheF) return;
  if (s.speaking) { s.cancel(); return; }
  const u = new SpeechSynthesisUtterance(ficheF.nom + ', ' + ficheF.pays + '. ' + ficheF.fait);
  u.lang = 'fr-FR'; const v = s.getVoices().find(x => /^fr/i.test(x.lang)); if (v) u.voice = v;
  u.rate = 1; s.speak(u);
};
$('#f-autre').onclick = () => ouvrir(ficheF, (ficheV + 1) % ficheF.svg.length);
$('#f-planter').onclick = () => { memo(); planter(ficheF, ficheV, null, 0); panneau('fiche', false); toast(esc(ficheF.nom) + ' plantée'); };
$('#f-arracher').onclick = () => { if (!ficheP) return; memo(); jardinEcran.retirer(ficheP); panneau('fiche', false); ecrire('<span class="ok">[OK]</span> ' + esc(ficheF.nom) + ' arrachée <span class="c"># annuler() pour la remettre</span>'); };
$('#f-fav').onclick = () => {
  if (favoris.has(ficheF.id)) favoris.delete(ficheF.id); else favoris.add(ficheF.id);
  garderFavoris();
  const fav = favoris.has(ficheF.id);
  $('#f-fav').setAttribute('aria-pressed', fav); $('#f-fav').textContent = fav ? '♥\uFE0E favori' : '♡ favori';
  ecrire(fav ? '<span class="ok">[OK]</span> ' + esc(ficheF.nom) + ' ajoutée aux favoris' : '<span class="c"># retirée des favoris</span>');
};
$('#f-lien').onclick = () => {
  const url = location.href.split('#')[0] + '#fiche-' + ficheF.id;
  const ok = () => ecrire('<span class="ok">[OK]</span> lien copié : ' + esc(url));
  try { navigator.clipboard.writeText(url).then(ok, () => ecrire('<span class="c"># lien : ' + esc(url) + '</span>')); }
  catch (e) { ecrire('<span class="c"># lien : ' + esc(url) + '</span>'); }
};

/* Le quiz */
const quizEcran = new Ecran($('#q-img'), {fs: w => w < 320 ? 5 : 6, duree: 2600, dims: e => [e.cols, e.rows]});
let quizF = null, serie = 0;
let quizMode = lire('jardin-quiz-mode', 'fleur');
const question = () => quizMode === 'pays'
  ? '<span class="c"># quelle fleur vient de</span> <span class="s">' + esc(quizF.pays) + '</span> <span class="c">?</span>'
  : '<span class="c"># touchez le bon pays</span>';
function quizSortie(msg) {
  const rec = lire('jardin-quiz-record', 0);
  $('#q-sortie').innerHTML = '<span class="v">serie</span>=<span class="o">' + serie + '</span>  <span class="v">record</span>=<span class="o">' + rec + '</span>\n' + (msg || question());
}
function majSegment() {
  $$('#q-mode button').forEach(b => b.setAttribute('aria-pressed', b.dataset.m === quizMode));
  $('#quiz').classList.toggle('inverse', quizMode === 'pays');
  $('#q-sous').textContent = quizMode === 'pays' ? 'quelle fleur vient de ce pays ?' : 'd’où vient cette fleur ?';
}
$('#q-mode').onclick = e => { const b = e.target.closest('[data-m]'); if (!b || b.dataset.m === quizMode) return; quizMode = b.dataset.m; garder('jardin-quiz-mode', quizMode); serie = 0; quiz(); };
const estBon = x => quizMode === 'pays' ? x.dataset.id === quizF.id : x.dataset.pays === quizF.pays;
function quiz() {
  majSegment();
  quizF = choix(FLEURS.filter(f => f !== quizF));
  if (quizMode === 'pays') {
    const vus_ = new Set([quizF.pays]), autres = [];
    for (const f of melange(FLEURS)) { if (autres.length === 3) break; if (!vus_.has(f.pays)) { vus_.add(f.pays); autres.push(f); } }
    const opts = melange([quizF, ...autres]);
    $('#q-choix').innerHTML = opts.map(f => `<button class="mini" data-id="${esc(f.id)}"><canvas aria-hidden="true"></canvas><span>${esc(f.nom)}</span></button>`).join('');
    quizSortie('');
    panneau('quiz', true);
    const toiles = $$('#q-choix canvas');
    let i = 0;
    const suite = () => { const c = toiles[i]; if (!c || !c.isConnected) return; const f = opts[i++]; const e = new Ecran(c, optCarte); e.taille().then(() => { e.ajouter(f, 0, .5, 0, 0); setTimeout(suite, 60); }); };
    setTimeout(suite, 30);
  } else {
    const autres = melange([...new Set(FLEURS.map(f => f.pays))].filter(p => p !== quizF.pays)).slice(0, 3);
    $('#q-choix').innerHTML = melange([quizF.pays, ...autres]).map(p => `<button data-pays="${esc(p)}">${esc(p)}</button>`).join('');
    quizSortie('');
    panneau('quiz', true);
    quizEcran.taille().then(() => { quizEcran.vider(); quizEcran.ajouter(quizF, Math.floor(Math.random() * quizF.svg.length), .5, 0, 150); });
  }
}
$('#q-choix').onclick = e => {
  const b = e.target.closest('button'); if (!b || b.disabled) return;
  const bon = estBon(b);
  decouvrir(quizF);
  $$('#q-choix button').forEach(x => { x.disabled = true; if (estBon(x)) x.classList.add('bon'); });
  const rappel = quizMode === 'pays' ? esc(quizF.nom) + ', ' + esc(quizF.pays) : esc(quizF.nom);
  if (bon) {
    serie++;
    if (serie > lire('jardin-quiz-record', 0)) garder('jardin-quiz-record', serie);
    quizSortie('<span class="ok">[OK]</span> Bravo ! ' + rappel + '\n<span class="c"># ' + esc(quizF.fait) + '</span>');
  } else {
    b.classList.add('faux'); serie = 0;
    quizSortie('<span class="k">Raté</span> : c’était ' + (quizMode === 'pays' ? esc(quizF.nom) : str(quizF.pays) + ' · ' + esc(quizF.nom)) + '\n<span class="c"># ' + esc(quizF.fait) + '</span>');
  }
};
$('#q-suivante').onclick = quiz;

/* ---------- Console et notifications ---------- */
const toastEl = $('#toast');
function toast(html) {
  if ($('.app').classList.contains('zen')) return;
  toastEl.innerHTML = html; toastEl.classList.add('vu');
  clearTimeout(toast.t); toast.t = setTimeout(() => toastEl.classList.remove('vu'), 3200);
}
function ecrire(html, discret) {
  const d = document.createElement('div');
  d.innerHTML = html;
  con.appendChild(d);
  while (con.children.length > 150) con.firstElementChild.remove();
  con.scrollTop = con.scrollHeight;
  if (!discret && !document.querySelector('.app.console-ouverte')) toast(html);
}
function echo(c) {
  ecrire('<span class="ok">&gt;&gt;&gt;</span> ' + esc(c).replace(/^(\w+)/, '<span class="f">$1</span>').replace(/(&quot;[^&]*&quot;)/g, '<span class="s">$1</span>'), true);
}
function args(brut) {
  const pos = [], kw = {};
  const re = /(?:(\w+)\s*=\s*)?(?:"([^"]*)"|'([^']*)'|([^,\s][^,]*))/g;
  let m;
  while ((m = re.exec(brut))) {
    const v = (m[2] ?? m[3] ?? m[4] ?? '').trim();
    if (m[1]) kw[m[1]] = v; else if (v) pos.push(v);
  }
  return {pos, kw};
}
const trouver = a => {
  const q = norm(a);
  return tout().find(f => f.id === q) || tout().find(f => norm(f.nom).includes(q) || norm(f.pays).includes(q));
};

function tour() {
  const on = !tourId;
  presser('b-tour', on);
  if (!on) { clearInterval(tourId); tourId = null; ecrire('<span class="c"># tour du monde arrêté</span>'); return; }
  memo();
  const liste = melange(filtre());
  let i = 0;
  jardinEcran.vider();
  const pas = () => {
    const f = liste[i % liste.length];
    planter(f, null, null, 0);
    ecrire('✿ ' + esc(f.nom) + ' <span class="s">' + esc(f.pays) + '</span>');
    i++;
  };
  pas();
  tourId = setInterval(pas, 2600);
}

function photo() {
  try {
    const src = $('#ecran'), c = document.createElement('canvas');
    c.width = src.width; c.height = src.height;
    const x = c.getContext('2d');
    const g = x.createLinearGradient(0, 0, 0, c.height);
    if (ambiance === 'jour') { g.addColorStop(0, '#0b2a4a'); g.addColorStop(.55, '#123f5c'); g.addColorStop(1, '#0f2a17'); }
    else { g.addColorStop(0, '#010409'); g.addColorStop(1, '#0c2414'); }
    x.fillStyle = g; x.fillRect(0, 0, c.width, c.height);
    x.drawImage(src, 0, 0);
    const k = c.width / src.clientWidth;
    x.font = `600 ${13 * k}px "JetBrains Mono", monospace`; x.fillStyle = '#f778ba';
    x.fillText('✿ Flower World', 12 * k, c.height - 14 * k);
    const url = c.toDataURL('image/png'), bin = atob(url.split(',')[1]), u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    const fichier = new File([u8], 'flower-world.png', {type: 'image/png'});
    if (navigator.canShare && navigator.canShare({files: [fichier]})) {
      navigator.share({files: [fichier], title: 'Flower World'}).then(() => ecrire('<span class="ok">[OK]</span> photo partagée'), () => ecrire('<span class="c"># partage annulé</span>'));
    } else {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([u8], {type: 'image/png'})); a.download = 'flower-world.png';
      document.body.appendChild(a); a.click(); a.remove();
      ecrire('<span class="ok">[OK]</span> flower-world.png enregistrée');
    }
  } catch (e) { ecrire('<span class="k">Erreur</span> : photo impossible ici <span class="c"># essayez depuis le site</span>'); }
}

const COMMANDES = {
  aide() {
    if (!$('.app').classList.contains('console-ouverte')) console_(true);
    [['planter(n)', 'un nouveau jardin (n fleurs)'], ['hasard()', 'ajoute une fleur'], ['bouquet("sakura", "lotus")', 'un bouquet de votre choix'],
     ['favoris()', 'un jardin de vos fleurs préférées'], ['fleur_du_jour()', 'la fleur du jour'], ['annuler()', 'revient en arrière'],
     ['vent() pluie() automne()', 'la météo du jardin'], ['jour() nuit() ambiance()', 'l’ambiance'], ['tour()', 'tour du monde, une fleur après l’autre'],
     ['region("Asie")', 'Europe, Asie, Afrique, Amériques, Océanie, Tout'], ['fiche("sakura")', 'la fiche d’une fleur'], ['quiz()', 'devinez le pays'],
     ['creer(couleur="bleu", petales=7)', 'inventez une fleur'], ['herbier()', 'toutes les fleurs, avec recherche'], ['photo()', 'une image du jardin'],
     ['carnet()', 'vos découvertes, région par région'], ['partager()', 'envoie un lien vers votre jardin'],
     ['enregistrer("Printemps")', 'garde le jardin sous un nom'], ['jardins()', 'vos jardins enregistrés'], ['quiz_pays()', 'un pays, trouvez sa fleur'], ['zen()', 'plein écran, musique douce, le jardin pousse tout seul'], ['accueil()', 'l’écran de bienvenue'],
     ['vider() effacer()', 'vide le jardin / la console']]
      .forEach(([c, d]) => ecrire('  <span class="f">' + esc(c).replace(/(&quot;[^&]*&quot;)/g, '<span class="s">$1</span>') + '</span>  <span class="c"># ' + esc(d) + '</span>', true));
    ecrire('<span class="c"># astuce : touchez le sol pour semer, touchez une fleur deux fois pour sa fiche</span>', true);
  },
  planter(a) {
    const n = parseInt(args(a).pos[0] || args(a).kw.n);
    const k = jardin(n ? Math.max(1, Math.min(20, n)) : 0);
    ecrire('<span class="ok">[OK]</span> <span class="o">' + k + '</span> fleurs en train de pousser' + (region !== 'Tout' ? ' · ' + esc(region) : ''));
  },
  hasard() { memo(); const f = choix(filtre()); planter(f, null, null, 0); ecrire('✿ ' + esc(f.nom) + ' <span class="s">' + esc(f.pays) + '</span>'); },
  bouquet(a) {
    const {pos} = args(a);
    let liste = pos.map(trouver).filter(Boolean);
    const inconnus = pos.filter(x => !trouver(x));
    if (inconnus.length) ecrire('<span class="k">Inconnue(s)</span> : ' + inconnus.map(str).join(', '), true);
    if (!liste.length) liste = melange(filtre()).slice(0, 5);
    liste = liste.slice(0, combien());
    memo();
    jardinEcran.vider();
    liste.forEach((f, i) => planter(f, null, 50 + (i - (liste.length - 1) / 2) * 6, i * .15, hasard(0, .2)));
    ecrire('<span class="ok">[OK]</span> bouquet : ' + liste.map(f => esc(f.nom)).join(', '));
  },
  favoris() {
    const l = tout().filter(f => favoris.has(f.id));
    if (!l.length) return ecrire('<span class="c"># pas encore de favoris : ouvrez une fiche et touchez ♡ favori</span>');
    memo(); jardinEcran.vider();
    const nb = Math.min(combien(), Math.max(l.length, 3));
    for (let i = 0; i < nb; i++) planter(l[i % l.length], null, (i + .5) * 100 / nb, i * .18);
    ecrire('<span class="ok">[OK]</span> jardin des favoris · <span class="o">' + l.length + '</span> fleurs');
  },
  fleur_du_jour() { const f = fleurDuJour(); ouvrir(f); ecrire('☼ fleur du jour : ' + esc(f.nom) + ' <span class="s">' + esc(f.pays) + '</span>'); },
  annuler,
  vent() {
    jardinEcran.vent = !jardinEcran.vent;
    jardinEcran.lancer();
    presser('b-vent', jardinEcran.vent);
    ecrire(jardinEcran.vent ? '~ le vent se lève' : '<span class="c"># le vent tombe</span>');
  },
  jour() { mettreAmbiance('jour', true); },
  nuit() { mettreAmbiance('nuit', true); },
  ambiance() { mettreAmbiance(ambiance === 'jour' ? 'nuit' : 'jour', true); },
  pluie() {
    etat.pluie = !etat.pluie; presser('b-pluie', etat.pluie); jardinEcran.lancer();
    clearInterval(pluieId); pluieId = null;
    if (etat.pluie) {
      pluieId = setInterval(() => { if (jardinEcran.plantes.length < combien()) planter(choix(filtre()), null, null, 0); }, 2800);
      ecrire('il pleut : les fleurs poussent deux fois plus vite');
    } else ecrire('<span class="c"># la pluie s’arrête</span>');
  },
  automne() {
    etat.automne = !etat.automne; presser('b-automne', etat.automne); jardinEcran.lancer();
    ecrire(etat.automne ? 'les pétales s’envolent' : '<span class="c"># fin de l’automne</span>');
  },
  tour,
  vider() { memo(); jardinEcran.vider(); ecrire('<span class="c"># jardin vidé · annuler() pour revenir</span>'); },
  region(a) {
    const v = args(a).pos[0] || 'Tout';
    const r = ['Tout', ...REGIONS].find(x => norm(x) === norm(v) || (x === 'Tout' && norm(v) === 'tout le monde'));
    if (!r) return ecrire('<span class="k">Région inconnue</span> ' + str(v) + ' · choix : ' + ['Tout', ...REGIONS].map(str).join(', '));
    region = r; garder('jardin-region', region);
    puces(); $('#pop').classList.remove('ouvert');
    COMMANDES.planter('');
  },
  fiche(a) {
    const v = args(a).pos[0];
    const f = v ? trouver(v) : choix(FLEURS);
    if (!f) return ecrire('<span class="k">Introuvable</span> : ' + str(v) + ' <span class="c"># essayez herbier()</span>');
    ouvrir(f);
    ecrire('<span class="f">Fleur</span>(' + str(f.nom) + ', ' + str(f.pays) + ')', true);
  },
  quiz() { quiz(); },
  creer(a) {
    const {pos, kw} = args(a);
    const couleur = norm(kw.couleur || pos[0] || choix(Object.keys(COULEURS))).replace(/\s+/g, '-');
    if (!(couleur in COULEURS)) return ecrire('<span class="k">Couleur inconnue</span> ' + str(couleur) + ' · choix : ' + Object.keys(COULEURS).map(str).join(', '));
    const petales = Math.max(3, Math.min(16, parseInt(kw.petales || pos[1]) || 6));
    const forme = ['rond', 'pointu', 'encoche', 'fin'].includes(norm(kw.forme || '')) ? norm(kw.forme) : 'rond';
    const nom = (kw.nom || pos[2] || 'Fleur ' + couleur).slice(0, 24);
    const p = {id: 'creation-' + Date.now().toString(36), couleur, petales, forme, nom, graine: (Math.random() * 1e9) | 0};
    const f = fleurCreee(p);
    creations.push(f);
    garder('jardin-creations', creations.map(c => c.p));
    memo();
    planter(f, 0, null, 0, hasard(0, .3));
    filtres();
    ecrire('<span class="ok">[OK]</span> ' + esc(nom) + ' est née · elle est dans l’herbier');
  },
  photo,
  sauver() { sauverAuto(); ecrire('<span class="ok">[OK]</span> jardin sauvegardé <span class="c"># c’est aussi automatique</span>'); },
  nouveau() {
    try { localStorage.removeItem('jardin-sauve'); } catch (e) {}
    COMMANDES.planter('');
  },
  oublier() { COMMANDES.nouveau(); },
  herbier() { panneau('herbier', true); filtres(); grille(); },
  liste() { COMMANDES.herbier(); },
  menu() { menu(); },
  carnet,
  partager,
  jardins() { jardinsUI(); panneau('jardins', true); },
  enregistrer(a) { enregistrer(args(a).pos[0] || args(a).kw.nom); },
  quiz_pays() { quizMode = 'pays'; garder('jardin-quiz-mode', quizMode); quiz(); },
  zen() { zen(); },
  accueil,
  effacer() { con.innerHTML = ''; },
};
COMMANDES.help = COMMANDES.aide; COMMANDES.clear = COMMANDES.effacer; COMMANDES.créer = COMMANDES.creer; COMMANDES.undo = COMMANDES.annuler;

function executer(c) {
  c = c.trim(); if (!c) return;
  const m = c.match(/^([A-Za-zéè_][\wéè]*)\s*(?:\(([\s\S]*)\))?$/);
  if (m && m[1] === 'menu') return COMMANDES.menu();
  echo(c);
  if (!m) return ecrire('<span class="k">SyntaxError</span>: invalid syntax <span class="c"># essayez aide()</span>');
  const fn = COMMANDES[m[1]];
  if (!fn) return ecrire('<span class="k">NameError</span>: ' + str(m[1]) + ' n’existe pas <span class="c"># essayez aide()</span>');
  fn(m[2] || '');
}

$('#invite').onsubmit = e => {
  e.preventDefault();
  const c = cmd.value; cmd.value = '';
  if (c.trim()) { histo.push(c); hi = histo.length; }
  executer(c);
};
cmd.addEventListener('keydown', e => {
  if (e.key === 'ArrowUp' && hi > 0) { cmd.value = histo[--hi]; e.preventDefault(); }
  if (e.key === 'ArrowDown') { hi = Math.min(histo.length, hi + 1); cmd.value = histo[hi] || ''; e.preventDefault(); }
});
document.addEventListener('click', e => {
  const b = e.target.closest('[data-c]'); if (!b) return;
  const dansMenu = b.closest('#menu');
  if (b.closest('#accueil')) panneau('accueil', false);
  executer(b.dataset.c);
  if (dansMenu && !/^menu/.test(b.dataset.c)) menu(false);
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  $$('.panneau.ouvert').forEach(p => panneau(p.id, false));
  menu(false); $('#pop').classList.remove('ouvert');
  if ($('.app').classList.contains('zen')) zen(false);
});
function console_(on) {
  $('.app').classList.toggle('console-ouverte', on);
  $('#b-console').setAttribute('aria-pressed', on);
  garder('jardin-console', on);
  if (on) { con.scrollTop = con.scrollHeight; toastEl.classList.remove('vu'); }
}
$('#b-console').onclick = () => console_(!$('.app').classList.contains('console-ouverte'));
console_(lire('jardin-console', false));

const fj = fleurDuJour();
$('#b-jour-fleur').innerHTML = ic('soleil') + '<span><span class="lbl">Du jour · </span>' + esc(fj.nom) + '</span>';
majCarnet(); savoir();
ecrire('<span class="c"># Flower World · ' + FLEURS.length + ' fleurs · aide() pour toutes les commandes</span>', true);
puces();
mettreAmbiance(ambiance, false);
const routeFiche = () => { const m = location.hash.match(/^#fiche-([\w-]+)$/); const f = m && tout().find(x => x.id === m[1]); if (f) ouvrir(f); };
addEventListener('hashchange', routeFiche);
const demarrer = async () => {
  await jardinEcran.taille();
  if (!routeJardin() && !restaurer()) executer('planter()');
  if (!lire('jardin-bienvenue', 0) && !location.hash) accueil();
  routeFiche();
};
(document.fonts ? document.fonts.ready : Promise.resolve()).then(demarrer, demarrer);

if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
  let rechargee = false;
  navigator.serviceWorker.addEventListener('controllerchange', () => { if (!rechargee && navigator.serviceWorker.controller) { rechargee = true; location.reload(); } });
  navigator.serviceWorker.register('sw.js', {updateViaCache: 'none'}).then(reg => reg.update()).catch(() => {});
}
}

</script>
</body>
</html>
"""

SW = """// Service worker du Jardin du monde : garde les fichiers pour le hors-ligne.
const CACHE = 'jardin-du-monde-__CLE__';
const FICHIERS = ['./', 'index.html', 'manifest.webmanifest', 'icone-180.png', 'icone-512.png'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FICHIERS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n !== CACHE).map(n => caches.delete(n))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  if (url.origin !== location.origin) return;
  // Réseau d'abord : on a toujours la dernière version quand on est en ligne,
  // et la copie gardée en mémoire quand on est hors ligne.
  e.respondWith(fetch(e.request, {cache: 'no-cache'}).then(rep => {
    if (rep.ok) { const copie = rep.clone(); caches.open(CACHE).then(c => c.put(e.request, copie)); }
    return rep;
  }).catch(() => caches.match(e.request, {ignoreSearch: true})
    .then(r => r || (e.request.mode === 'navigate' ? caches.match('index.html') : undefined))));
});
"""


def manifeste():
    return json.dumps({
        "name": "Flower World",
        "short_name": "Flower World",
        "description": "Des fleurs du monde entier, dessinées par un script Python.",
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "background_color": "#06090d",
        "theme_color": "#06090d",
        "lang": "fr",
        "icons": [
            {"src": "icone-180.png", "sizes": "180x180", "type": "image/png"},
            {"src": "icone-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        ],
    }, ensure_ascii=False, indent=2)


def construire(sortie, variantes, graine, bavard=True):
    os.makedirs(os.path.join(sortie, "svg"), exist_ok=True)
    donnees = []
    for e in CATALOGUE:
        svgs = []
        for v in range(variantes):
            svg = dessiner(e, graine + v)
            svgs.append(svg)
            with open(os.path.join(sortie, "svg", f"{e['id']}-{v + 1}.svg"), "w", encoding="utf-8") as fh:
                fh.write(svg)
        donnees.append({k: e[k] for k in ("id", "nom", "latin", "pays", "region", "fait")} | {"svg": svgs})
        if bavard:
            print(f"  {e['nom']:<26} {e['pays']:<22} {variantes} variante(s)")

    js = json.dumps(donnees, ensure_ascii=False).replace("</", "<\\/")
    page = (PAGE.replace("__DONNEES__", js)
                .replace("__REGIONS__", json.dumps(REGIONS, ensure_ascii=False))
                .replace("__NBPAYS__", str(len({e["pays"] for e in CATALOGUE})))
                .replace("__NB__", str(len(CATALOGUE))))
    with open(os.path.join(sortie, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(page)
    cle = f"{VERSION}-{graine}-{variantes}-{zlib.crc32(page.encode()) & 0xffffff:06x}"
    with open(os.path.join(sortie, "sw.js"), "w", encoding="utf-8") as fh:
        fh.write(SW.replace("__CLE__", cle))
    with open(os.path.join(sortie, "manifest.webmanifest"), "w", encoding="utf-8") as fh:
        fh.write(manifeste())
    for t in (180, 512):
        with open(os.path.join(sortie, f"icone-{t}.png"), "wb") as fh:
            fh.write(icone_png(t))
    return os.path.join(sortie, "index.html")


def servir(dossier, port):
    import http.server
    import functools
    import socket

    gestion = functools.partial(http.server.SimpleHTTPRequestHandler, directory=dossier)
    gestion.extensions_map[".webmanifest"] = "application/manifest+json"
    with http.server.ThreadingHTTPServer(("0.0.0.0", port), gestion) as srv:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
        except OSError:
            ip = "adresse-de-l-ordinateur"
        print(f"\nLe jardin pousse sur http://localhost:{port}")
        print(f"Depuis un téléphone sur le même Wi-Fi : http://{ip}:{port}")
        print("Ctrl+C pour arrêter.")
        webbrowser.open(f"http://localhost:{port}")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\nAu revoir !")


def main():
    p = argparse.ArgumentParser(description="Génère un jardin de fleurs du monde (SVG + page Web hors ligne).")
    p.add_argument("--sortie", default="jardin", help="dossier de sortie (défaut : jardin)")
    p.add_argument("--variantes", type=int, default=4, help="nombre de variantes par fleur (défaut : 4)")
    p.add_argument("--graine", type=int, default=1, help="graine du hasard (même graine = mêmes fleurs)")
    p.add_argument("--fleur", help="ne dessiner qu'une fleur (identifiant, voir --liste) dans un fichier SVG")
    p.add_argument("--liste", action="store_true", help="afficher les fleurs disponibles")
    p.add_argument("--ouvrir", action="store_true", help="ouvrir la page dans le navigateur")
    p.add_argument("--servir", action="store_true", help="servir la page sur le réseau local")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()

    if a.liste:
        for r in REGIONS:
            print(f"\n{r}")
            for e in CATALOGUE:
                if e["region"] == r:
                    print(f"  {e['id']:<14} {e['nom']:<26} {e['pays']}")
        return

    if a.fleur:
        e = next((e for e in CATALOGUE if e["id"] == a.fleur), None)
        if not e:
            sys.exit(f"Fleur inconnue : {a.fleur}. Essayez --liste.")
        nom = f"{e['id']}-{a.graine}.svg"
        with open(nom, "w", encoding="utf-8") as fh:
            fh.write(dessiner(e, a.graine))
        print(f"{e['nom']} ({e['pays']}) dessinée dans {nom}")
        return

    print(f"Jardin du monde {VERSION} — {len(CATALOGUE)} fleurs, graine {a.graine}\n")
    page = construire(a.sortie, max(1, a.variantes), a.graine)
    print(f"\nC'est prêt : {os.path.abspath(page)}")
    if a.servir:
        servir(os.path.abspath(a.sortie), a.port)
    elif a.ouvrir:
        webbrowser.open("file://" + os.path.abspath(page))


if __name__ == "__main__":
    main()
