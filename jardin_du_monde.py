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

VERSION = "3.0"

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


def f_tulipe(rng):
    h, sa, l = rng.choice([(355, 80, 50), (48, 95, 55), (285, 50, 45), (20, 90, 58), (330, 70, 70)])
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


def f_rose_damas(rng):
    x, y = 100 + rng.uniform(-10, 10), 88
    s = tige(rng, x, y, sorte="ronde", nb=3, largeur=4.5, vert="#356f3a")
    h = 335 + rng.uniform(-8, 8)
    t = '<g transform="scale(1 .86)">'
    tours = 6
    for k in range(tours):
        frac = k / (tours - 1)
        nb = 5 + (k % 2)
        t += anneau(rng, nb, 44 - 30 * frac, 22 - 9 * frac, "rond",
                    hsl(h, 70 + 10 * frac, 82 - 32 * frac), rng.uniform(0, 72), jit=8,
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


def f_protea(rng):
    x, y = 100 + rng.uniform(-8, 8), 96
    s = tige(rng, x, y + 10, sorte="ronde", nb=3, largeur=6, vert="#5d7a45", clair="#b56d6d")
    h = 345 + rng.uniform(-10, 8)
    t = '<g transform="scale(1 .8)">'
    t += anneau(rng, 14, 58, 12, "pointu", lambda r: teinte(r, h, 55, 72, 4, 5), 0,
                interieur=hsl(h, 40, 86), jit=6)
    t += anneau(rng, 12, 44, 10, "pointu", lambda r: teinte(r, h, 60, 64, 4, 5), 15, jit=6)
    t += f'<circle r="26" fill="{hsl(40,35,90)}"/>'
    for i in range(70):
        a = rng.uniform(0, 2 * math.pi)
        rr = 25 * math.sqrt(rng.random())
        t += f'<circle cx="{n(rr*math.cos(a))}" cy="{n(rr*math.sin(a))}" r="1.6" fill="{hsl(h,30,70)}"/>'
    t += anneau(rng, 30, 8, 1.6, "pointu", "hsl(0 0% 98%)", 0, jit=6, decale=0)
    t += "</g>"
    return dict(tige=s, tete=t, x=x, y=y)


def f_hibiscus(rng):
    x, y = 100 + rng.uniform(-10, 10), 92
    s = tige(rng, x, y, sorte="large", nb=2, largeur=4.5, vert="#2f7a3a")
    h, sa, l = rng.choice([(355, 85, 50), (340, 80, 58), (20, 95, 58), (48, 95, 55)])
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


def f_cattleya(rng):
    x, y = 100 + rng.uniform(-8, 8), 92
    s = tige(rng, x, y + 14, sorte="grande", nb=2, largeur=4.5, vert="#4f8a4b")
    h = 300 + rng.uniform(-14, 10)
    pale, moyen, fort = hsl(h, 55, 84), hsl(h, 55, 74), hsl(h, 70, 42)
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


def f_coquelicot(rng):
    x, y = 100 + rng.uniform(-14, 14), 90
    s = tige(rng, x, y, sorte="etroite", nb=2, largeur=3, vert="#5c8f3c")
    rouge = lambda r: teinte(r, 2, 88, 50, 3, 3)
    rot = rng.uniform(0, 90)
    t = '<g transform="scale(1 .9)">'
    t += anneau(rng, 2, 50, 34, "ondule", rouge, rot, onde=.1, jit=6, trait="hsl(2 80% 40%)")
    t += anneau(rng, 2, 48, 33, "ondule", lambda r: teinte(r, 4, 90, 55, 3, 3), rot + 90, onde=.1,
                jit=6, trait="hsl(2 80% 42%)")
    for i in range(4):
        a = rot + 90 * i
        t += f'<g transform="rotate({n(a)})"><ellipse cx="0" cy="-9" rx="7" ry="8" fill="#1d1414"/></g>'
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


def f_lotus_bleu(rng):
    sol = ('<ellipse cx="100" cy="238" rx="98" ry="22" fill="hsl(195 55% 55%)"/>'
           '<ellipse cx="100" cy="236" rx="80" ry="15" fill="hsl(195 60% 64%)"/>')
    s = (f'<path d="M40,232a34,11 0 1,0 68,0a34,11 0 1,0 -68,0Z" fill="#3f8a4a"/>'
         f'<path d="M74,232L108,226L106,236Z" fill="hsl(195 60% 64%)"/>'
         f'<path d="M118,246a22,7 0 1,0 44,0a22,7 0 1,0 -44,0Z" fill="#4f9a55"/>')
    x, y = 112 + rng.uniform(-6, 6), 196
    h = 215 + rng.uniform(-10, 10)
    t = '<g transform="scale(1 .55)">'
    t += anneau(rng, 12, 52, 10, "pointu", lambda r: teinte(r, h, 70, 72, 5, 4), 0, jit=5,
                trait=hsl(h, 60, 62))
    t += anneau(rng, 10, 42, 9, "pointu", lambda r: teinte(r, h, 75, 80, 5, 3), 18, jit=5,
                interieur=hsl(h, 70, 90))
    t += '</g>'
    for a in (-50, -25, 0, 25, 50):
        t += f'<g transform="translate(0,4) rotate({n(a + rng.uniform(-5,5))})"><path d="{petale(34, 8, "pointu")}" fill="{hsl(h,70,76)}" stroke="{hsl(h,60,64)}" stroke-width=".7"/></g>'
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
<title>Jardin du monde</title>
<meta name="claude:search" content="Un jardin de 22 fleurs de 22 pays présenté comme un terminal Python : on tape ou on clique des commandes comme planter(), vent() ou fiche(&quot;sakura&quot;) et chaque fleur se construit caractère par caractère en art ASCII coloré sur l’écran noir. Herbier affiché comme une sortie de console, fiches de chaque fleur, filtres par région. Ressemble à une console REPL Python ou à un terminal de développeur.">
<meta name="theme-color" content="#0d1117">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Jardin">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icone-180.png">
<link rel="icon" href="icone-180.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700;800&display=swap">
<style>
:root{color-scheme:dark;--bg:#0d1117;--noir:#010409;--ink:#c9d1d9;--gris:#8b949e;--ligne:#30363d;
--vert:#3fb950;--jaune:#e3b341;--bleu:#79c0ff;--violet:#d2a8ff;--rose:#ff7b72;--orange:#ffa657}
*{box-sizing:border-box;min-width:0}
html,body{margin:0;background:var(--bg)}
body{color:var(--ink);font:15px/1.6 "JetBrains Mono",ui-monospace,Menlo,Consolas,"Courier New",monospace;overflow-x:clip;
 padding:max(12px,env(safe-area-inset-top,0px)) max(12px,env(safe-area-inset-right,0px)) max(12px,env(safe-area-inset-bottom,0px)) max(12px,env(safe-area-inset-left,0px))}
button,input{font:inherit;color:inherit}
.wrap{max-width:1240px;margin:0 auto}
.k{color:var(--rose)}.f{color:var(--bleu)}.s{color:var(--jaune)}.c{color:var(--gris)}.v{color:var(--violet)}.o{color:var(--orange)}.ok{color:var(--vert)}
.term{background:var(--noir);border:1px solid var(--ligne);border-radius:12px;overflow:hidden;box-shadow:0 20px 60px #0008}
.titre{display:flex;align-items:center;gap:8px;padding:10px 14px;background:#161b22;border-bottom:1px solid var(--ligne);color:var(--gris);font-size:13px}
.titre i{width:12px;height:12px;border-radius:50%;background:#ff5f57;flex:none}.titre i+i{background:#febc2e}.titre i+i+i{background:#28c840}
.titre span{margin-left:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ecran{padding:14px clamp(12px,2.5vw,24px)}
h1{font-size:clamp(26px,5vw,44px);line-height:1.05;margin:4px 0 6px;color:var(--vert);font-weight:800;letter-spacing:-.02em}
h1::before{content:"$ ";color:var(--gris)}
.banniere{margin:0;color:var(--gris);white-space:pre-wrap}
/* scène */
#scene{position:relative;height:min(62vh,600px);min-height:400px;margin:12px 0;border:1px dashed var(--ligne);border-radius:8px;overflow:hidden;
 background:radial-gradient(ellipse at 50% 120%,#0f2a17 0,#010409 70%)}
#ecran{position:absolute;inset:0;width:100%;height:100%;display:block;cursor:pointer;touch-action:manipulation}
#bulle{position:absolute;z-index:600;background:#161b22;border:1px solid var(--vert);color:var(--ink);padding:6px 10px;border-radius:6px;
 pointer-events:none;transform:translate(-50%,-100%);white-space:nowrap;font-size:13px;transition:opacity .2s}
#vide{position:absolute;left:0;right:0;top:40%;text-align:center;color:var(--gris);padding:0 12px}
/* console */
#console{height:9.6em;overflow-y:auto;margin:0;padding:8px 10px;background:#0a0d12;border:1px solid var(--ligne);border-radius:8px;white-space:pre-wrap;font-size:14px}
#console div{min-height:1.6em}
form{display:flex;align-items:center;gap:8px;margin-top:8px;border:1px solid var(--ligne);border-radius:8px;padding:0 10px;background:#0a0d12}
form:focus-within{border-color:var(--vert)}
form label{color:var(--vert);font-weight:800;flex:none}
#cmd{flex:1;min-height:44px;background:none;border:0;outline:0;font-size:16px;color:var(--ink);caret-color:var(--vert)}
#cmd::placeholder{color:#555e69}
.curseur{display:inline-block;width:.6em;height:1.1em;background:var(--vert);vertical-align:-2px;animation:clign 1s steps(1) infinite}
@keyframes clign{50%{opacity:0}}
/* boutons-commandes */
.cmds{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.cmds button{min-height:44px;padding:0 14px;border-radius:6px;border:1px solid var(--ligne);background:#161b22;color:var(--bleu);cursor:pointer}
.cmds button:hover{border-color:var(--bleu)}
.cmds button.go{background:var(--vert);border-color:var(--vert);color:#04140a;font-weight:800}
.cmds button[aria-pressed=true]{border-color:var(--vert);box-shadow:inset 0 0 0 1px var(--vert)}
.cmds button[aria-pressed=true]::after{content:" ●";color:var(--vert)}
.cmds button:focus-visible,.carte:focus-visible,#fiche button:focus-visible{outline:2px solid var(--jaune);outline-offset:2px}
#regions button{color:var(--jaune)}
#regions .lbl{align-self:center;color:var(--gris)}
/* herbier */
section.term{margin-top:16px}
.cmdline{margin:0 0 12px}
.cmdline::before{content:">>> ";color:var(--vert);font-weight:800}
#grille{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,200px),1fr));gap:10px}
.region-titre{grid-column:1/-1;margin:14px 0 2px;color:var(--gris);font-weight:400;font-size:15px}
.region-titre:first-child{margin-top:0}
.carte{display:flex;flex-direction:column;text-align:left;border:1px solid var(--ligne);background:#0d1117;border-radius:8px;padding:8px 10px 10px;cursor:pointer}
.carte:hover{border-color:var(--vert)}
.carte canvas{display:block;width:100%;aspect-ratio:200/260;border-bottom:1px dashed var(--ligne);margin-bottom:8px}
.carte b{color:var(--vert);font-size:15px}
.carte span{font-size:13px}
/* fiche */
#fiche{position:fixed;inset:0;z-index:1000;display:none;place-items:center;background:#000b;padding:14px}
#fiche.ouvert{display:grid}
#fiche .term{max-width:780px;width:100%;max-height:calc(100% - 10px);overflow:auto}
#fiche .corps{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:18px;padding:16px}
#f-img{display:block;width:100%;aspect-ratio:200/260;border:1px dashed var(--ligne);border-radius:8px;background:#010409;align-self:start}
#f-sortie{margin:0;white-space:pre-wrap;font-size:14px}
#fiche .cmds{margin-top:14px}
#fermer{margin-left:auto;min-width:44px;min-height:32px;border:1px solid var(--ligne);background:none;border-radius:6px;cursor:pointer;color:var(--gris)}
@media(max-width:600px){#fiche .corps{grid-template-columns:1fr}#f-img{max-width:240px;width:100%;justify-self:center}body{font-size:14px}}
footer{color:var(--gris);font-size:14px;padding:18px 4px 6px}
footer p{margin:0 0 6px}
#etat{color:var(--vert)}
@media (prefers-reduced-motion:reduce){.curseur{animation:none!important}}
</style>
</head>
<body>
<div class="wrap">
<main class="term">
 <div class="titre"><i></i><i></i><i></i><span>python3 jardin_du_monde.py</span></div>
 <div class="ecran">
  <h1>jardin du monde</h1>
  <p class="banniere">Python 3 · __NB__ fleurs · __NB__ pays · 5 régions
<span class="c"># Tapez une commande ou touchez un bouton. Essayez </span><span class="f">aide</span>()</p>
  <div id="scene">
   <canvas id="ecran" role="img" aria-label="Le jardin, dessiné en caractères ASCII"></canvas>
   <div id="vide" hidden><span class="c"># le jardin est vide :</span> <span class="f">planter</span>()</div>
   <div id="bulle" style="opacity:0"></div>
  </div>
  <div id="console" aria-live="polite"></div>
  <form id="invite" autocomplete="off"><label for="cmd">&gt;&gt;&gt;</label><input id="cmd" type="text" enterkeyhint="go" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder='planter()  ·  fiche("sakura")  ·  aide()'></form>
  <div class="cmds">
   <button class="go" data-c="planter()">planter()</button>
   <button data-c="hasard()">hasard()</button>
   <button id="b-vent" data-c="vent()" aria-pressed="false">vent()</button>
   <button id="b-tour" data-c="tour()" aria-pressed="false">tour()</button>
   <button data-c="vider()">vider()</button>
   <button data-c="aide()">aide()</button>
  </div>
  <div class="cmds" id="regions"></div>
 </div>
</main>

<section class="term" aria-labelledby="h-herbier">
 <div class="titre"><i></i><i></i><i></i><span id="h-herbier">herbier.py</span></div>
 <div class="ecran">
  <p class="cmdline"><span class="k">for</span> fleur <span class="k">in</span> <span class="f">herbier</span>(): <span class="f">print</span>(fleur)</p>
  <div id="grille"></div>
 </div>
</section>

<footer>
 <p><span class="c"># Ordinateur :</span> <span class="f">python3</span> jardin_du_monde.py <span class="o">--ouvrir</span>, puis jardin/index.html marche sans connexion.</p>
 <p><span class="c"># iPhone :</span> Safari, Partager, « Sur l’écran d’accueil ». L’icône s’ouvre ensuite même en mode avion.</p>
 <p><span class="c"># Nouvelles fleurs :</span> <span class="f">python3</span> jardin_du_monde.py <span class="o">--graine</span> <span class="v">2027</span> <span class="o">--variantes</span> <span class="v">8</span></p>
 <p id="etat"></p>
</footer>
</div>

<div id="fiche" role="dialog" aria-modal="true" aria-labelledby="f-titre"><div class="term">
 <div class="titre"><i></i><i></i><i></i><span id="f-titre"></span><button id="fermer" aria-label="Fermer">esc</button></div>
 <div class="corps">
  <canvas id="f-img" role="img" aria-label="La fleur en art ASCII"></canvas>
  <div>
   <pre id="f-sortie"></pre>
   <div class="cmds">
    <button id="f-autre">variante()</button>
    <button class="go" id="f-planter">planter_ici()</button>
   </div>
  </div>
 </div>
</div></div>

<script>
{
const FLEURS = __DONNEES__;
const REGIONS = __REGIONS__;
const $ = s => document.querySelector(s);
const bulle = $('#bulle'), vide = $('#vide'), con = $('#console'), cmd = $('#cmd');
const CALME = matchMedia('(prefers-reduced-motion: reduce)').matches;
let region = 'Tout', tourId = null, ficheF = null, ficheV = 0, histo = [], hi = 0;
try { region = localStorage.getItem('jardin-region') || 'Tout'; } catch (e) {}
if (region !== 'Tout' && !REGIONS.includes(region)) region = 'Tout';

const hasard = (a, b) => a + Math.random() * (b - a);
const choix = t => t[Math.floor(Math.random() * t.length)];
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const str = s => '<span class="s">"' + esc(s) + '"</span>';
const filtre = () => region === 'Tout' ? FLEURS : FLEURS.filter(f => f.region === region);
const norm = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/* ---------- Conversion d'une fleur SVG en art ASCII ---------- */
const RAMPE = " .'`^\",:;Il!i~+_-?][}{1)(|tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$";
const BRUIT = "01<>/\\|#$%&*+=?@XYZ";
const images = new Map(), asciis = new Map();

function image(svg) {
  if (!images.has(svg)) images.set(svg, new Promise((ok, ko) => {
    const im = new Image();
    im.onload = () => ok(im);
    im.onerror = ko;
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
    if (A[k] < 0.22) continue;
    const gx = v(r-1,c+1) + 2*v(r,c+1) + v(r+1,c+1) - v(r-1,c-1) - 2*v(r,c-1) - v(r+1,c-1);
    const gy = v(r+1,c-1) + 2*v(r+1,c) + v(r+1,c+1) - v(r-1,c-1) - 2*v(r-1,c) - v(r-1,c+1);
    const mag = Math.hypot(gx, gy);
    if (mag > 1.5 && A[k] < 0.85) {
      const ang = ((Math.atan2(gy, gx) * 180 / Math.PI) + 90 + 180) % 180;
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

/* ---------- Un écran de caractères qui se remplit petit à petit ---------- */
class Ecran {
  constructor(cv, o) {
    this.cv = cv; this.o = o; this.plantes = []; this.vent = false; this.anim = 0; this.own = null;
    this.ro = new ResizeObserver(() => this.taille()); this.ro.observe(cv);
  }
  taille() {
    const r = this.cv.getBoundingClientRect(); if (!r.width) return;
    const dpr = Math.min(2, devicePixelRatio || 1);
    this.w = r.width; this.h = r.height;
    this.cv.width = Math.round(r.width * dpr); this.cv.height = Math.round(r.height * dpr);
    this.ctx = this.cv.getContext('2d'); this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.fs = this.o.fs(this.w); this.cw = this.fs * 0.6; this.lh = this.fs * 1.12;
    this.cols = Math.floor(this.w / this.cw); this.rows = Math.floor(this.h / this.lh);
    this.fond = this.o.fond ? this.o.fond(this.cols, this.rows) : [];
    this.plantes.forEach(p => this.preparer(p, false));
    this.lancer();
  }
  async preparer(p, neuf) {
    if (!this.cols) return;
    const [cols, rows] = this.o.dims(this, p);
    const g = await ascii(p.svg, Math.max(4, cols), Math.max(4, rows));
    p.g = g;
    p.c0 = Math.round(p.xf * this.cols - g.cols / 2);
    p.r0 = this.rows - g.rows - Math.round(p.yb * this.rows);
    if (neuf || !p.ord || p.ord.length !== g.ch.length) {
      const dur = this.o.duree;
      p.ord = new Float32Array(g.ch.length);
      for (let k = 0; k < p.ord.length; k++) {
        const r = Math.floor(k / g.cols);
        p.ord[k] = ((g.rows - 1 - r) / g.rows) * dur + Math.random() * dur * 0.18;
      }
      if (neuf) p.t0 = performance.now() + p.delai;
    }
    this.lancer();
  }
  ajouter(f, v, xf, prof, delai) {
    if (this.plantes.length > 40) this.plantes.shift();
    const p = {f, svg: f.svg[v], xf, prof, yb: prof * (this.o.haut || 0), delai: CALME ? -1e6 : delai, t0: Infinity, phase: Math.random() * 6};
    this.plantes.push(p);
    this.plantes.sort((a, b) => b.prof - a.prof);
    this.preparer(p, true);
    return p;
  }
  vider() { this.plantes = []; this.lancer(); }
  lancer() { if (!this.anim) this.anim = requestAnimationFrame(() => { this.anim = 0; if (this.dessiner(performance.now()) || this.vent) this.lancer(); }); }
  dessiner(now) {
    if (!this.ctx) return false;
    const {ctx, cols, rows, cw, lh} = this, N = cols * rows;
    const ch = new Array(N), co = new Array(N), own = new Int16Array(N).fill(-1);
    for (const e of this.fond) { ch[e[0]] = e[1]; co[e[0]] = e[2]; }
    let occupe = false;
    this.plantes.forEach((p, i) => {
      const g = p.g; if (!g) { occupe = true; return; }
      const el = now - p.t0; if (el < 0) { occupe = true; return; }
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
    ctx.clearRect(0, 0, this.w, this.h);
    ctx.font = `${this.fs}px "JetBrains Mono", ui-monospace, Menlo, monospace`;
    ctx.textBaseline = 'top';
    let last = '';
    for (let K = 0; K < N; K++) {
      if (!ch[K]) continue;
      if (co[K] !== last) { ctx.fillStyle = last = co[K]; }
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
      if (K >= 0 && K < this.own.length && this.own[K] >= 0) return this.plantes[this.own[K]];
    }
    return null;
  }
}

/* ---------- Le jardin ---------- */
const jardinEcran = new Ecran($('#ecran'), {
  fs: w => w < 600 ? 6 : 8,
  haut: 0.3,
  duree: 1600,
  dims(e, p) {
    const px = (1.05 - p.prof * 0.45) * Math.min(Math.max(165, innerWidth * 0.22), 300);
    const cols = Math.round(px / e.cw);
    return [cols, Math.round(cols * e.cw * 1.3 / e.lh)];
  },
  fond(cols, rows) {
    const t = [], herbe = "\\|/,;'`.w", hb = Math.max(4, Math.round(rows * 0.2));
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const h = (c * 7 + r * 13 + ((c * r) % 5)) % 97;
      if (r >= rows - hb) {
        if (h % 3 === 0) t.push([r * cols + c, herbe[h % herbe.length], h % 2 ? '#1c5f2e' : '#164a25']);
      } else if (r < rows * 0.45 && h < 3) t.push([r * cols + c, h ? '.' : '*', '#39424f']);
    }
    return t;
  },
});
jardinEcran.taille();

function compte() { vide.hidden = jardinEcran.plantes.length > 0; }
function planter(f, v, x, delai) {
  jardinEcran.ajouter(f, v ?? Math.floor(Math.random() * f.svg.length), (x ?? hasard(4, 96)) / 100, hasard(0, 1), (delai || 0) * 1000);
  compte();
}

function montrerBulle(p, px, py) {
  const f = p.f;
  if (montrerBulle.f === f) { montrerBulle.f = null; bulle.style.opacity = 0; executer('fiche("' + f.id + '")'); return; }
  bulle.innerHTML = '<span class="ok">' + esc(f.nom) + '</span> <span class="s">"' + esc(f.pays) + '"</span><br><span class="c"># toucher encore : fiche</span>';
  const w = $('#scene').clientWidth;
  bulle.style.left = Math.min(Math.max(px, 120), w - 120) + 'px';
  bulle.style.top = Math.max(py - 8, 50) + 'px';
  bulle.style.opacity = 1;
  clearTimeout(montrerBulle.t);
  montrerBulle.f = f;
  montrerBulle.t = setTimeout(() => { bulle.style.opacity = 0; montrerBulle.f = null; }, 2600);
}
$('#ecran').addEventListener('click', e => {
  const r = e.currentTarget.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  const p = jardinEcran.touche(x, y);
  if (p) montrerBulle(p, x, y); else { bulle.style.opacity = 0; montrerBulle.f = null; }
});

function jardin(nb) {
  jardinEcran.vider();
  const liste = [...filtre()].sort(() => Math.random() - .5);
  nb = nb || Math.max(5, Math.min(10, Math.round(innerWidth / 125)));
  for (let i = 0; i < nb; i++) planter(liste[i % liste.length], null, (i + hasard(.2, .8)) * 100 / nb, i * .18);
  compte();
  return nb;
}

function puces() {
  $('#regions').innerHTML = '<span class="lbl">region(</span>' + ['Tout', ...REGIONS].map(r =>
    `<button data-c='region("${esc(r)}")' aria-pressed="${r === region}">"${esc(r)}"</button>`).join('') + '<span class="lbl">)</span>';
}

/* ---------- L'herbier : chaque carte se dessine quand elle apparaît ---------- */
const optCarte = {fs: () => 5, duree: 1400, dims: e => [e.cols, e.rows]};
function grille() {
  $('#grille').innerHTML = REGIONS.map(r =>
    `<h3 class="region-titre"># ── ${esc(r)} ${'─'.repeat(24)}</h3>` + FLEURS.filter(f => f.region === r).map(f =>
      `<button class="carte" data-id="${esc(f.id)}"><canvas aria-hidden="true"></canvas><b>${esc(f.nom)}</b><span><span class="v">pays</span>=${str(f.pays)}</span></button>`).join('')
  ).join('');
  const io = new IntersectionObserver(es => es.forEach(en => {
    if (!en.isIntersecting) return;
    io.unobserve(en.target);
    const f = FLEURS.find(x => x.id === en.target.closest('.carte').dataset.id);
    const e = new Ecran(en.target, optCarte);
    e.taille();
    e.ajouter(f, 0, .5, 0, 0);
  }), {rootMargin: '0px 0px -10% 0px'});
  document.querySelectorAll('.carte canvas').forEach(c => io.observe(c));
}

/* ---------- La fiche ---------- */
const ficheEcran = new Ecran($('#f-img'), {fs: w => w < 320 ? 5 : 6, duree: 2200, dims: e => [e.cols, e.rows]});
function ouvrir(f, v) {
  ficheF = f; ficheV = v ?? 0;
  $('#f-titre').textContent = 'fiche("' + f.id + '")';
  $('#f-sortie').innerHTML =
    '<span class="ok">&gt;&gt;&gt;</span> <span class="f">fiche</span>(' + str(f.id) + ')\n' +
    '<span class="f">Fleur</span>(\n' +
    '  <span class="v">nom</span>=' + str(f.nom) + ',\n' +
    '  <span class="v">latin</span>=' + str(f.latin) + ',\n' +
    '  <span class="v">pays</span>=' + str(f.pays) + ',\n' +
    '  <span class="v">region</span>=' + str(f.region) + ',\n' +
    '  <span class="v">variante</span>=<span class="o">' + (ficheV + 1) + '</span>/<span class="o">' + f.svg.length + '</span>,\n)\n' +
    '<span class="c"># ' + esc(f.fait) + '</span>';
  $('#fiche').classList.add('ouvert');
  ficheEcran.taille();
  ficheEcran.vider();
  ficheEcran.ajouter(f, ficheV, .5, 0, 150);
  $('#fermer').focus();
}
function fermer() { $('#fiche').classList.remove('ouvert'); }

/* ---------- Console ---------- */
function ecrire(html) {
  const d = document.createElement('div');
  d.innerHTML = html;
  con.appendChild(d);
  while (con.children.length > 120) con.firstElementChild.remove();
  con.scrollTop = con.scrollHeight;
}
function echo(c) {
  ecrire('<span class="ok">&gt;&gt;&gt;</span> ' + esc(c).replace(/^(\w+)/, '<span class="f">$1</span>').replace(/(&quot;[^&]*&quot;)/g, '<span class="s">$1</span>'));
}

function tour() {
  const on = !tourId;
  $('#b-tour').setAttribute('aria-pressed', on);
  if (!on) { clearInterval(tourId); tourId = null; ecrire('<span class="c"># tour du monde arrêté</span>'); return; }
  const liste = [...filtre()].sort(() => Math.random() - .5);
  let i = 0;
  jardinEcran.vider();
  const pas = () => {
    const f = liste[i % liste.length];
    planter(f, null, null, 0);
    ecrire('<span class="c">  ✿</span> ' + str(f.pays) + ' <span class="c">→</span> ' + esc(f.nom));
    i++;
  };
  pas();
  tourId = setInterval(pas, 2400);
}

const trouver = a => {
  const q = norm(a);
  return FLEURS.find(f => f.id === q) || FLEURS.find(f => norm(f.nom).includes(q) || norm(f.pays).includes(q));
};

const COMMANDES = {
  aide() {
    [['planter(n)', 'plante un jardin (n fleurs)'], ['hasard()', 'ajoute une fleur au hasard'], ['vent()', 'fait souffler le vent'],
     ['tour()', 'tour du monde, une fleur après l’autre'], ['vider()', 'vide le jardin'], ['region("Asie")', 'Europe, Asie, Afrique, Amériques, Océanie, Tout'],
     ['fiche("sakura")', 'ouvre la fiche d’une fleur (nom, id ou pays)'], ['liste()', 'toutes les fleurs'], ['effacer()', 'efface la console']]
      .forEach(([c, d]) => ecrire('  <span class="f">' + esc(c).replace(/(&quot;.*&quot;)/, '<span class="s">$1</span>') + '</span>' + ' '.repeat(Math.max(1, 17 - c.length)) + '<span class="c"># ' + esc(d) + '</span>'));
  },
  planter(a) {
    const n = parseInt(a);
    const k = jardin(n ? Math.max(1, Math.min(30, n)) : 0);
    ecrire('<span class="ok">[OK]</span> <span class="o">' + k + '</span> fleurs en construction' + (region !== 'Tout' ? ' · region=' + str(region) : ''));
  },
  hasard() { const f = choix(filtre()); planter(f, null, null, 0); ecrire('<span class="ok">[OK]</span> ' + esc(f.nom) + ' <span class="c">#</span> ' + str(f.pays)); },
  vent() {
    jardinEcran.vent = !jardinEcran.vent;
    jardinEcran.lancer();
    $('#b-vent').setAttribute('aria-pressed', jardinEcran.vent);
    ecrire(jardinEcran.vent ? '<span class="c"># ~ ~ ~ le vent se lève</span>' : '<span class="c"># le vent tombe</span>');
  },
  tour,
  vider() { jardinEcran.vider(); compte(); ecrire('<span class="v">None</span>'); },
  region(a) {
    const r = ['Tout', ...REGIONS].find(x => norm(x) === norm(a || 'Tout'));
    if (!r) return ecrire('<span class="k">ValueError</span>: région inconnue ' + str(a) + '. Choix : ' + ['Tout', ...REGIONS].map(str).join(', '));
    region = r;
    try { localStorage.setItem('jardin-region', region); } catch (e) {}
    puces();
    COMMANDES.planter();
  },
  fiche(a) {
    const f = a ? trouver(a) : choix(FLEURS);
    if (!f) return ecrire('<span class="k">KeyError</span>: ' + str(a) + ' <span class="c"># essayez liste()</span>');
    ouvrir(f);
    ecrire('<span class="f">Fleur</span>(' + str(f.nom) + ', ' + str(f.pays) + ')');
  },
  liste() {
    REGIONS.forEach(r => {
      ecrire('<span class="c"># ' + esc(r) + '</span>');
      FLEURS.filter(f => f.region === r).forEach(f => ecrire('  ' + str(f.id) + ' '.repeat(Math.max(1, 15 - f.id.length)) + esc(f.nom) + ' <span class="c">·</span> ' + esc(f.pays)));
    });
  },
  effacer() { con.innerHTML = ''; },
};
COMMANDES.help = COMMANDES.aide; COMMANDES.clear = COMMANDES.effacer;

function executer(c) {
  c = c.trim(); if (!c) return;
  echo(c);
  const m = c.match(/^([A-Za-z_]\w*)\s*(?:\((.*)\))?$/);
  if (!m) return ecrire('<span class="k">SyntaxError</span>: invalid syntax <span class="c"># essayez aide()</span>');
  const fn = COMMANDES[m[1]];
  if (!fn) return ecrire('<span class="k">NameError</span>: name ' + str(m[1]) + ' is not defined <span class="c"># essayez aide()</span>');
  if (m[2] === undefined) return ecrire('<span class="c">&lt;function ' + esc(m[1]) + '&gt; # ajoutez () pour l’appeler</span>');
  fn((m[2] || '').trim().replace(/^["']|["']$/g, '').replace(/^n\s*=\s*/, ''));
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
  const b = e.target.closest('[data-c]'); if (b) executer(b.dataset.c);
  const c = e.target.closest('.carte'); if (c) executer('fiche("' + c.dataset.id + '")');
});
$('#fermer').onclick = fermer;
$('#fiche').onclick = e => { if (e.target.id === 'fiche') fermer(); };
$('#f-autre').onclick = () => ouvrir(ficheF, (ficheV + 1) % ficheF.svg.length);
$('#f-planter').onclick = () => { planter(ficheF, ficheV, null, 0); fermer(); ecrire('<span class="ok">[OK]</span> ' + esc(ficheF.nom) + ' plantée'); $('#scene').scrollIntoView({behavior: 'smooth', block: 'center'}); };
document.addEventListener('keydown', e => { if (e.key === 'Escape') fermer(); });

ecrire('<span class="c"># Jardin du monde · __NB__ fleurs prêtes à pousser</span>');
puces(); grille();
const routeFiche = () => { const m = location.hash.match(/^#fiche-([\w-]+)$/); const f = m && FLEURS.find(x => x.id === m[1]); if (f) ouvrir(f); };
addEventListener('hashchange', routeFiche);
const demarrer = () => { jardinEcran.taille(); executer('planter()'); routeFiche(); };
(document.fonts ? document.fonts.ready : Promise.resolve()).then(demarrer, demarrer);

const etat = $('#etat');
if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
  let rechargee = false;
  navigator.serviceWorker.addEventListener('controllerchange', () => { if (!rechargee && navigator.serviceWorker.controller) { rechargee = true; location.reload(); } });
  navigator.serviceWorker.register('sw.js', {updateViaCache: 'none'}).then(reg => { reg.update(); { etat.textContent = '# [OK] hors ligne : la page est gardée sur cet appareil'; }).catch(() => {});
} else if (location.protocol === 'file:') {
  etat.textContent = '# [OK] ouvert depuis un fichier : tout marche déjà sans connexion';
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
        "name": "Jardin du monde",
        "short_name": "Jardin",
        "description": "Des fleurs du monde entier, dessinées par un script Python.",
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "background_color": "#0d1117",
        "theme_color": "#0d1117",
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
