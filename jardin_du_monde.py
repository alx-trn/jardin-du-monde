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

VERSION = "5.0"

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
<meta name="claude:search" content="Un jardin de fleurs de 30 pays présenté comme un terminal Python : on tape ou on clique des commandes comme planter(), pluie(), quiz() ou fiche(&quot;sakura&quot;) et chaque fleur se construit caractère par caractère en art ASCII coloré sur l’écran noir. Menu discret avec ambiance jour et nuit, pluie, automne, quiz des pays, création de fleur, bouquet, sauvegarde et photo. Ressemble à une console REPL Python ou à un terminal de développeur.">
<meta name="theme-color" content="#010409">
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
html,body{margin:0;background:var(--bg);height:100%}
body{color:var(--ink);font:15px/1.6 "JetBrains Mono",ui-monospace,Menlo,Consolas,"Courier New",monospace;overflow:hidden}
.app{display:flex;flex-direction:column;height:100vh;height:100dvh;max-width:1400px;margin:0 auto;background:var(--noir);
 padding:env(safe-area-inset-top,0px) env(safe-area-inset-right,0px) env(safe-area-inset-bottom,0px) env(safe-area-inset-left,0px)}
@media(min-width:760px){body{padding:16px}.app{height:calc(100vh - 32px);height:calc(100dvh - 32px);border:1px solid var(--ligne);border-radius:12px;overflow:hidden;box-shadow:0 20px 60px #0008;padding:0}}
button,input,select{font:inherit;color:inherit}
.wrap{max-width:1240px;margin:0 auto}
.k{color:var(--rose)}.f{color:var(--bleu)}.s{color:var(--jaune)}.c{color:var(--gris)}.v{color:var(--violet)}.o{color:var(--orange)}.ok{color:var(--vert)}
.term{background:var(--noir);border:1px solid var(--ligne);border-radius:12px;overflow:hidden;box-shadow:0 20px 60px #0008}
.titre{display:flex;align-items:center;gap:8px;padding:8px 10px 8px 14px;background:#161b22;border-bottom:1px solid var(--ligne);color:var(--gris);font-size:13px;min-height:44px}
.titre i{width:12px;height:12px;border-radius:50%;background:#ff5f57;flex:none}.titre i+i{background:#febc2e}.titre i+i+i{background:#28c840}
.titre span{margin-left:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.titre .btn-t{margin-left:auto;min-height:34px;min-width:44px;padding:0 10px;border:1px solid var(--ligne);background:none;border-radius:6px;color:var(--gris);cursor:pointer;flex:none}
.titre .btn-t:hover{color:var(--ink);border-color:var(--gris)}
.ecran{padding:14px clamp(12px,2.5vw,24px)}
h1{position:absolute;z-index:5;left:clamp(14px,3vw,28px);top:clamp(10px,2.5vh,22px);margin:0;font-size:clamp(22px,4.2vw,40px);line-height:1.05;color:var(--vert);font-weight:800;letter-spacing:-.02em;pointer-events:none;text-shadow:0 2px 12px #000}
h1::before{content:"$ ";color:var(--gris)}
h1 small{display:block;margin-top:6px;font-size:13px;font-weight:400;color:var(--gris);letter-spacing:0}
/* scène */
#scene{position:relative;flex:1;min-height:200px;overflow:hidden;
 background:radial-gradient(ellipse at 50% 130%,#12331c 0,#071209 45%,#010409 80%);transition:background .8s}
#scene.jour{background:linear-gradient(#0b2a4a 0,#123f5c 55%,#163a26 80%,#0f2a17 100%)}
#ecran{position:absolute;inset:0;width:100%;height:100%;display:block;cursor:pointer;touch-action:manipulation}
#bulle{position:absolute;z-index:600;background:#161b22;border:1px solid var(--vert);color:var(--ink);padding:6px 10px;border-radius:6px;
 pointer-events:none;transform:translate(-50%,-100%);white-space:nowrap;font-size:13px;transition:opacity .2s}
#vide{position:absolute;left:0;right:0;top:40%;text-align:center;color:var(--gris);padding:0 12px}
/* console */
#console{height:5.2em;overflow-y:auto;margin:0;padding:8px 10px;background:#0a0d12;border:1px solid var(--ligne);border-radius:8px;white-space:pre-wrap;font-size:14px}
#console div{min-height:1.6em}
form#invite{display:flex;align-items:center;gap:8px;margin-top:8px;border:1px solid var(--ligne);border-radius:8px;padding:0 10px;background:#0a0d12}
form#invite:focus-within{border-color:var(--vert)}
form#invite label{color:var(--vert);font-weight:800;flex:none}
#cmd{flex:1;min-height:44px;background:none;border:0;outline:0;font-size:16px;color:var(--ink);caret-color:var(--vert)}
#cmd::placeholder{color:#555e69}
/* boutons-commandes */
.cmds{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.cmds button{min-height:44px;padding:0 14px;border-radius:6px;border:1px solid var(--ligne);background:#161b22;color:var(--bleu);cursor:pointer}
.cmds button:hover{border-color:var(--bleu)}
.cmds button.go{background:var(--vert);border-color:var(--vert);color:#04140a;font-weight:800}
.cmds button.fant{background:none;color:var(--gris);margin-left:auto}
.dock{flex:none;border-top:1px solid var(--ligne);background:#070a0f;padding:10px clamp(12px,2.5vw,24px) 12px}
.dock .cmds{margin-top:10px;gap:6px}
.dock .cmds button{min-height:42px;padding:0 12px}
.replie #console{display:none}
.replie form#invite{margin-top:0}
@media(max-width:600px){.dock .cmds button{padding:0 10px;font-size:13px}}
@media(max-height:520px){#console{display:none}.dock{padding-block:6px}.dock .cmds{margin-top:6px}h1{display:none}}
.cmds button[aria-pressed=true]{border-color:var(--vert);box-shadow:inset 0 0 0 1px var(--vert)}
.cmds button[aria-pressed=true]::after{content:" ●";color:var(--vert)}
button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--jaune);outline-offset:2px}
.reg button{color:var(--jaune)}
/* menu */
#voile{position:fixed;inset:0;background:#000a;z-index:900;opacity:0;pointer-events:none;transition:opacity .25s}
#voile.ouvert{opacity:1;pointer-events:auto}
#menu{position:fixed;top:0;right:0;bottom:0;width:min(400px,94vw);z-index:950;background:var(--noir);border-left:1px solid var(--ligne);
 transform:translateX(105%);transition:transform .25s ease;overflow-y:auto;overscroll-behavior:contain;
 padding:0 0 max(16px,env(safe-area-inset-bottom,0px))}
#menu.ouvert{transform:none}
#menu .corps{padding:6px 16px 16px}
#menu h4{margin:18px 0 0;color:var(--gris);font-weight:400;font-size:14px}
#menu .cmds{margin-top:8px}
#menu .cmds button{min-height:42px;padding:0 12px}
.creer{display:grid;gap:10px;margin-top:8px;padding:12px;border:1px dashed var(--ligne);border-radius:8px}
.creer label{display:grid;gap:4px;font-size:13px;color:var(--gris)}
.creer select,.creer input[type=text]{min-height:44px;font-size:16px;background:#0a0d12;border:1px solid var(--ligne);border-radius:6px;padding:0 10px;color:var(--ink)}
.creer input[type=range]{accent-color:var(--vert);min-height:32px}
.creer .pastilles{display:flex;flex-wrap:wrap;gap:6px}
.creer .pastilles button{width:36px;height:36px;border-radius:50%;border:2px solid var(--ligne);cursor:pointer;padding:0}
.creer .pastilles button[aria-pressed=true]{border-color:#fff;box-shadow:0 0 0 2px var(--vert)}
/* panneaux plein écran */
.panneau{position:fixed;inset:0;z-index:1000;display:none;place-items:center;background:#000c;padding:14px}
.panneau.ouvert{display:grid}
.panneau>.term{max-width:780px;width:100%;max-height:calc(100% - 10px);overflow:auto}
.panneau .corps{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:18px;padding:16px}
.toile{display:block;width:100%;aspect-ratio:200/260;border:1px dashed var(--ligne);border-radius:8px;background:#010409;align-self:start}
#f-sortie,#q-sortie{margin:0;white-space:pre-wrap;font-size:14px}
#herbier>.term{max-width:1240px;height:calc(100% - 10px)}
#herbier .ecran{padding-top:10px}
#grille{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,170px),1fr));gap:10px}
.region-titre{grid-column:1/-1;margin:14px 0 2px;color:var(--gris);font-weight:400;font-size:15px}
.region-titre:first-child{margin-top:0}
.carte{display:flex;flex-direction:column;text-align:left;border:1px solid var(--ligne);background:#0d1117;border-radius:8px;padding:8px 10px 10px;cursor:pointer}
.carte:hover{border-color:var(--vert)}
.carte canvas{display:block;width:100%;aspect-ratio:200/260;border-bottom:1px dashed var(--ligne);margin-bottom:8px}
.carte b{color:var(--vert);font-size:15px}
.carte span{font-size:13px}
.choix{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}
.choix button{min-height:48px;border-radius:6px;border:1px solid var(--ligne);background:#161b22;color:var(--jaune);cursor:pointer;padding:4px 8px}
.choix button.bon{border-color:var(--vert);color:var(--vert)}
.choix button.faux{border-color:var(--rose);color:var(--rose);text-decoration:line-through}
.choix button:disabled{cursor:default}
@media(max-width:600px){.panneau .corps{grid-template-columns:1fr}.panneau .toile{max-width:240px;justify-self:center}body{font-size:14px}}
</style>
</head>
<body>
<main class="app">
 <div class="titre"><i></i><i></i><i></i><span>python3 jardin_du_monde.py</span><button class="btn-t" data-c="menu()" aria-label="Ouvrir le menu" aria-controls="menu">≡ menu</button></div>
  <div id="scene">
   <h1>jardin du monde<small>__NB__ fleurs · __NBPAYS__ pays · aide()</small></h1>
   <canvas id="ecran" role="img" aria-label="Le jardin, dessiné en caractères ASCII"></canvas>
   <div id="vide" hidden><span class="c"># le jardin est vide :</span> <span class="f">planter</span>()</div>
   <div id="bulle" style="opacity:0"></div>
  </div>
 <div class="dock">
  <div id="console" aria-live="polite"></div>
  <form id="invite" autocomplete="off"><label for="cmd">&gt;&gt;&gt;</label><input id="cmd" type="text" enterkeyhint="go" autocapitalize="off" autocorrect="off" spellcheck="false" placeholder='planter()  ·  quiz()  ·  aide()'></form>
  <div class="cmds">
   <button class="go" data-c="planter()">planter()</button>
   <button data-c="hasard()">hasard()</button>
   <button class="b-vent" data-c="vent()" aria-pressed="false">vent()</button>
   <button data-c="quiz()">quiz()</button>
   <button class="fant" id="b-console" aria-expanded="true">▾ console</button>
  </div>
 </div>
</main>

<div id="voile"></div>
<aside id="menu" aria-label="Menu" aria-hidden="true">
 <div class="titre"><i></i><i></i><i></i><span>menu.py</span><button class="btn-t" id="fermer-menu" aria-label="Fermer le menu">esc</button></div>
 <div class="corps">
  <h4># jardin</h4>
  <div class="cmds">
   <button class="go" data-c="planter()">planter()</button>
   <button data-c="hasard()">hasard()</button>
   <button data-c="bouquet()">bouquet()</button>
   <button class="b-tour" data-c="tour()" aria-pressed="false">tour()</button>
   <button data-c="vider()">vider()</button>
  </div>
  <h4># ambiance</h4>
  <div class="cmds">
   <button class="b-jour" data-c="jour()" aria-pressed="false">jour()</button>
   <button class="b-nuit" data-c="nuit()" aria-pressed="false">nuit()</button>
   <button class="b-vent" data-c="vent()" aria-pressed="false">vent()</button>
   <button class="b-pluie" data-c="pluie()" aria-pressed="false">pluie()</button>
   <button class="b-automne" data-c="automne()" aria-pressed="false">automne()</button>
  </div>
  <h4># régions</h4>
  <div class="cmds reg" id="regions"></div>
  <h4># jeux</h4>
  <div class="cmds"><button data-c="quiz()">quiz()</button><span class="c" id="m-record" style="align-self:center"></span></div>
  <h4># créer une fleur</h4>
  <div class="creer">
   <label>couleur<span class="pastilles" id="c-couleurs"></span></label>
   <label for="c-petales">pétales = <span class="o" id="c-nb">7</span><input type="range" id="c-petales" min="3" max="16" value="7"></label>
   <label for="c-forme">forme<select id="c-forme"><option value="rond">rond</option><option value="pointu">pointu</option><option value="encoche">encoche</option><option value="fin">fin</option></select></label>
   <label for="c-nom">nom<input type="text" id="c-nom" maxlength="24" placeholder="Ma fleur"></label>
   <div class="cmds" style="margin-top:0"><button class="go" id="c-go">creer()</button></div>
  </div>
  <h4># mon jardin</h4>
  <div class="cmds">
   <button data-c="sauver()">sauver()</button>
   <button data-c="oublier()">oublier()</button>
   <button data-c="photo()">photo()</button>
  </div>
  <h4># toutes les fleurs</h4>
  <div class="cmds">
   <button data-c="herbier()">herbier()</button>
   <button data-c="liste()">liste()</button>
   <button data-c="aide()">aide()</button>
  </div>
 </div>
</aside>

<div id="herbier" class="panneau" role="dialog" aria-modal="true" aria-label="Herbier"><div class="term">
 <div class="titre"><i></i><i></i><i></i><span>herbier.py</span><button class="btn-t fermer" aria-label="Fermer">esc</button></div>
 <div class="ecran">
  <p style="margin:0 0 12px"><span class="ok">&gt;&gt;&gt;</span> <span class="k">for</span> fleur <span class="k">in</span> <span class="f">herbier</span>(): <span class="f">print</span>(fleur)</p>
  <div id="grille"></div>
 </div>
</div></div>

<div id="fiche" class="panneau" role="dialog" aria-modal="true" aria-labelledby="f-titre"><div class="term">
 <div class="titre"><i></i><i></i><i></i><span id="f-titre"></span><button class="btn-t fermer" aria-label="Fermer">esc</button></div>
 <div class="corps">
  <canvas id="f-img" class="toile" role="img" aria-label="La fleur en art ASCII"></canvas>
  <div>
   <pre id="f-sortie"></pre>
   <div class="cmds">
    <button id="f-autre">variante()</button>
    <button class="go" id="f-planter">planter_ici()</button>
   </div>
  </div>
 </div>
</div></div>

<div id="quiz" class="panneau" role="dialog" aria-modal="true" aria-label="Quiz"><div class="term">
 <div class="titre"><i></i><i></i><i></i><span>quiz.py</span><button class="btn-t fermer" aria-label="Fermer">esc</button></div>
 <div class="corps">
  <canvas id="q-img" class="toile" role="img" aria-label="Fleur mystère en art ASCII"></canvas>
  <div>
   <pre id="q-sortie"></pre>
   <div class="choix" id="q-choix"></div>
   <div class="cmds"><button class="go" id="q-suivante">suivante()</button></div>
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

/* ---------- Un écran de caractères qui se remplit petit à petit ---------- */
class Ecran {
  constructor(cv, o) {
    this.cv = cv; this.o = o; this.plantes = []; this.vent = false; this.anim = 0; this.own = null;
    this.avant = []; this.apres = [];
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
    this.refondre();
    this.plantes.forEach(p => this.preparer(p, false));
  }
  refondre() { this.fond = this.o.fond && this.cols ? this.o.fond(this.cols, this.rows) : []; this.lancer(); }
  async preparer(p, neuf) {
    if (!this.cols) return;
    const [cols, rows] = this.o.dims(this, p);
    const g = await ascii(p.svg, Math.max(4, cols), Math.max(4, rows));
    p.g = g;
    const marge = this.o.marge ?? 0;
    p.c0 = Math.round(p.xf * this.cols - g.cols / 2);
    p.c0 = g.cols + 2 * marge >= this.cols ? Math.round((this.cols - g.cols) / 2) : Math.max(marge, Math.min(this.cols - g.cols - marge, p.c0));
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
    this.lancer();
  }
  ajouter(f, v, xf, prof, delai, vit) {
    if (this.plantes.length > 40) this.plantes.splice(this.plantes.findIndex(q => q === this.plantes.reduce((a, b) => a.t0 < b.t0 ? a : b)), 1);
    const p = {f, v, svg: f.svg[v] || f.svg[0], xf, prof, yb: prof * (this.o.haut || 0), delai: CALME ? -1e6 : delai, vit, t0: Infinity, phase: Math.random() * 6};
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
    const poser = (c, r, s, col) => { if (c >= 0 && c < cols && r >= 0 && r < rows) { const K = r * cols + c; ch[K] = s; co[K] = col; } };
    let occupe = false;
    for (const f of this.avant) occupe = f(now, poser, this) || occupe;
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
      // touffe d'herbe au pied : la fleur est bien plantée
      if (this.o.touffe && p.br >= 0) {
        const r = p.r0 + p.br + 1, c = p.c0 + p.bc, w = Math.max(2, Math.round(g.cols * .12));
        for (let d = -w; d <= w; d++) poser(c + d, r - (Math.abs(d) < w / 2 ? 1 : 0), Math.abs(d) < 1 ? '|' : d < 0 ? (d % 2 ? '\\' : ',') : (d % 2 ? '/' : ','), Math.abs(d) < w / 2 ? '#3fae5a' : '#2c8a45');
        for (let d = -w - 1; d <= w + 1; d++) poser(c + d, r, d % 3 ? '_' : '.', '#5a4630');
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
const jardinEcran = new Ecran($('#ecran'), {
  fs: w => w < 600 ? 6 : w < 1000 ? 7 : 8,
  haut: HAUT, duree: 1600, touffe: true, marge: 4,
  dims(e, p) {
    const px = (1.05 - p.prof * 0.45) * Math.min(Math.max(e.w < 600 ? e.w * 0.52 : 165, e.w * 0.22), 300);
    let cols = Math.round(px / e.cw), rows = Math.round(cols * e.cw * 1.3 / e.lh);
    const lim = Math.floor(e.rows * (1 - p.prof * HAUT) - 3);   // jamais coupée en haut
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
      } else if (ambiance === 'nuit' && r < sol - 3 && h < 3) P(r, c, h ? '.' : '*', '#4a5466');
      else if (ambiance === 'jour' && r < sol - 3 && h === 0 && r < rows * .5) P(r, c, '.', '#3e6a8c');
    }
    if (ambiance === 'jour') {
      const sc = Math.round(cols * .82), sr = Math.max(4, Math.round(rows * .14)), R = Math.max(3, Math.round(Math.min(rows, cols / 2) * .06));
      for (let r = -R * 2; r <= R * 2; r++) for (let c = -R * 4; c <= R * 4; c++) {
        const d = Math.hypot(c / 2, r);
        if (d <= R) P(sr + r, sc + c, d < R * .5 ? '@' : d < R * .8 ? '#' : 'o', d < R * .6 ? '#ffe27a' : '#ffc94a');
        else if (d < R * 1.9 && Math.abs(Math.round(Math.atan2(r, c / 2) / (Math.PI / 6)) * (Math.PI / 6) - Math.atan2(r, c / 2)) < .07) P(sr + r, sc + c, '·', '#e8b84a');
      }
      for (const [fx, fy, l] of [[.12, .12, 9], [.42, .07, 12], [.6, .2, 7]]) {
        const c0 = Math.round(cols * fx), r0 = Math.round(rows * fy), L = Math.round(l * cols / 120) + 4;
        for (let i = 0; i < L; i++) { P(r0, c0 + i + 2, i % 2 ? '~' : '-', '#8fb3cc'); P(r0 + 1, c0 + i, i % 3 ? '~' : '=', '#a9c6da'); }
      }
    } else {
      const mc = Math.round(cols * .84), mr = Math.max(4, Math.round(rows * .1)), R = Math.max(3, Math.round(Math.min(rows, cols / 2) * .07));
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
    const p = choix(e.plantes.filter(q => q.g && now - q.t0 > 1800) || []);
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

function compte() { vide.hidden = jardinEcran.plantes.length > 0; }
function planter(f, v, x, delai, prof) {
  jardinEcran.ajouter(f, v ?? Math.floor(Math.random() * f.svg.length), (x ?? hasard(4, 96)) / 100, prof ?? hasard(0, 1), (delai || 0) * 1000, etat.pluie ? .45 : 1);
  compte();
}

function montrerBulle(p, px, py) {
  const f = p.f;
  if (montrerBulle.f === f) { montrerBulle.f = null; bulle.style.opacity = 0; ouvrir(f, p.v); ecrire('<span class="f">Fleur</span>(' + str(f.nom) + ', ' + str(f.pays) + ')'); return; }
  bulle.innerHTML = '<span class="ok">' + esc(f.nom) + '</span> <span class="s">"' + esc(f.pays) + '"</span><br><span class="c"># toucher encore : fiche</span>';
  const w = $('#scene').clientWidth;
  bulle.style.left = Math.min(Math.max(px, 110), w - 110) + 'px';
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
  const liste = melange(filtre());
  nb = nb || Math.max(5, Math.min(10, Math.round(innerWidth / 125)));
  for (let i = 0; i < nb; i++) planter(liste[i % liste.length], null, (i + hasard(.2, .8)) * 100 / nb, i * .18);
  compte();
  return nb;
}

function mettreAmbiance(a, dire) {
  ambiance = a; garder('jardin-ambiance', a);
  $('#scene').classList.toggle('jour', a === 'jour');
  presser('b-jour', a === 'jour'); presser('b-nuit', a === 'nuit');
  jardinEcran.refondre();
  if (dire) ecrire(a === 'jour' ? '<span class="c"># ☼ le soleil se lève sur le jardin</span>' : '<span class="c"># ☾ la nuit tombe, les lucioles s’allument</span>');
}

function puces() {
  $('#regions').innerHTML = ['Tout', ...REGIONS].map(r =>
    `<button data-c='region("${esc(r)}")' aria-pressed="${r === region}">"${esc(r)}"</button>`).join('');
}

/* ---------- Menu ---------- */
function menu(on) {
  on = on ?? !$('#menu').classList.contains('ouvert');
  $('#menu').classList.toggle('ouvert', on); $('#voile').classList.toggle('ouvert', on);
  $('#menu').setAttribute('aria-hidden', !on);
  const rec = lire('jardin-quiz-record', 0);
  $('#m-record').textContent = rec ? '# record : ' + rec : '';
  if (on) $('#fermer-menu').focus();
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
function panneau(id, on) { $('#' + id).classList.toggle('ouvert', on); if (on) $('#' + id + ' .fermer').focus(); }
$$('.panneau').forEach(p => {
  p.addEventListener('click', e => { if (e.target === p || e.target.closest('.fermer')) panneau(p.id, false); });
});

/* L'herbier : chaque carte se dessine quand elle apparaît */
const optCarte = {fs: () => 5, duree: 1400, dims: e => [e.cols, e.rows]};
let io = null;
function grille() {
  const groupes = [...REGIONS, ...(creations.length ? ['Mes créations'] : [])];
  $('#grille').innerHTML = groupes.map(r =>
    `<h3 class="region-titre"># ── ${esc(r)} ${'─'.repeat(20)}</h3>` + tout().filter(f => f.region === r).map(f =>
      `<button class="carte" data-id="${esc(f.id)}"><canvas aria-hidden="true"></canvas><b>${esc(f.nom)}</b><span><span class="v">pays</span>=${str(f.pays)}</span></button>`).join('')
  ).join('');
  if (io) io.disconnect();
  io = new IntersectionObserver(es => es.forEach(en => {
    if (!en.isIntersecting) return;
    io.unobserve(en.target);
    const f = tout().find(x => x.id === en.target.closest('.carte').dataset.id);
    const e = new Ecran(en.target, optCarte);
    e.taille(); e.ajouter(f, 0, .5, 0, 0);
  }), {rootMargin: '0px 0px -5% 0px'});
  $$('.carte canvas').forEach(c => io.observe(c));
}
$('#grille').onclick = e => { const c = e.target.closest('.carte'); if (c) { panneau('herbier', false); executer('fiche("' + c.dataset.id + '")'); } };

/* La fiche */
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
  panneau('fiche', true);
  ficheEcran.taille(); ficheEcran.vider(); ficheEcran.ajouter(f, ficheV, .5, 0, 150);
}
$('#f-autre').onclick = () => ouvrir(ficheF, (ficheV + 1) % ficheF.svg.length);
$('#f-planter').onclick = () => { planter(ficheF, ficheV, null, 0); panneau('fiche', false); ecrire('<span class="ok">[OK]</span> ' + esc(ficheF.nom) + ' plantée'); $('#scene').scrollIntoView({behavior: 'smooth', block: 'center'}); };

/* Le quiz */
const quizEcran = new Ecran($('#q-img'), {fs: w => w < 320 ? 5 : 6, duree: 2600, dims: e => [e.cols, e.rows]});
let quizF = null, serie = 0;
function quizSortie(msg) {
  const rec = lire('jardin-quiz-record', 0);
  $('#q-sortie').innerHTML = '<span class="ok">&gt;&gt;&gt;</span> <span class="f">quiz</span>()\n<span class="c"># D’où vient cette fleur ?</span>\n' +
    '<span class="v">serie</span>=<span class="o">' + serie + '</span>  <span class="v">record</span>=<span class="o">' + rec + '</span>' + (msg ? '\n' + msg : '');
}
function quiz() {
  const pool = FLEURS.filter(f => f !== quizF);
  quizF = choix(pool);
  const autres = melange([...new Set(FLEURS.map(f => f.pays))].filter(p => p !== quizF.pays)).slice(0, 3);
  $('#q-choix').innerHTML = melange([quizF.pays, ...autres]).map(p => `<button data-pays="${esc(p)}">"${esc(p)}"</button>`).join('');
  quizSortie('');
  panneau('quiz', true);
  quizEcran.taille(); quizEcran.vider(); quizEcran.ajouter(quizF, Math.floor(Math.random() * quizF.svg.length), .5, 0, 150);
}
$('#q-choix').onclick = e => {
  const b = e.target.closest('button'); if (!b || b.disabled) return;
  const bon = b.dataset.pays === quizF.pays;
  $$('#q-choix button').forEach(x => { x.disabled = true; if (x.dataset.pays === quizF.pays) x.classList.add('bon'); });
  if (bon) {
    serie++;
    if (serie > lire('jardin-quiz-record', 0)) garder('jardin-quiz-record', serie);
    quizSortie('<span class="ok">[OK]</span> Bravo ! ' + esc(quizF.nom) + ' · ' + str(quizF.pays) + '\n<span class="c"># ' + esc(quizF.fait) + '</span>');
  } else {
    b.classList.add('faux'); serie = 0;
    quizSortie('<span class="k">AssertionError</span>: c’était ' + str(quizF.pays) + ' · ' + esc(quizF.nom) + '\n<span class="c"># ' + esc(quizF.fait) + '</span>');
  }
};
$('#q-suivante').onclick = quiz;

/* ---------- Console ---------- */
function ecrire(html) {
  const d = document.createElement('div');
  d.innerHTML = html;
  con.appendChild(d);
  while (con.children.length > 150) con.firstElementChild.remove();
  con.scrollTop = con.scrollHeight;
}
function echo(c) {
  ecrire('<span class="ok">&gt;&gt;&gt;</span> ' + esc(c).replace(/^(\w+)/, '<span class="f">$1</span>').replace(/(&quot;[^&]*&quot;)/g, '<span class="s">$1</span>'));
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
  const liste = melange(filtre());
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
    x.font = `${12 * k}px "JetBrains Mono", monospace`; x.fillStyle = '#3fb950';
    x.fillText('$ jardin du monde', 10 * k, c.height - 12 * k);
    const url = c.toDataURL('image/png'), bin = atob(url.split(',')[1]), u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    const fichier = new File([u8], 'jardin-du-monde.png', {type: 'image/png'});
    if (navigator.canShare && navigator.canShare({files: [fichier]})) {
      navigator.share({files: [fichier], title: 'Jardin du monde'}).then(() => ecrire('<span class="ok">[OK]</span> photo partagée'), () => ecrire('<span class="c"># partage annulé</span>'));
    } else {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([u8], {type: 'image/png'})); a.download = 'jardin-du-monde.png';
      document.body.appendChild(a); a.click(); a.remove();
      ecrire('<span class="ok">[OK]</span> jardin-du-monde.png enregistrée');
    }
  } catch (e) { ecrire('<span class="k">PermissionError</span>: photo impossible ici <span class="c"># essayez depuis le site</span>'); }
}

function sauver() {
  const plantes = jardinEcran.plantes.map(p => ({id: p.f.id, v: p.v, x: +p.xf.toFixed(3), p: +p.prof.toFixed(3)}));
  if (!garder('jardin-sauve', {plantes, quand: Date.now()})) return ecrire('<span class="k">OSError</span>: impossible de sauver sur cet appareil');
  ecrire('<span class="ok">[OK]</span> jardin sauvé · <span class="o">' + plantes.length + '</span> fleurs <span class="c"># il reviendra à la prochaine ouverture</span>');
}
function restaurer() {
  const s = lire('jardin-sauve', null);
  if (!s || !Array.isArray(s.plantes) || !s.plantes.length) return false;
  jardinEcran.vider();
  s.plantes.forEach((q, i) => { const f = tout().find(x => x.id === q.id); if (f) jardinEcran.ajouter(f, q.v || 0, q.x, q.p, i * 120, 1); });
  compte();
  const d = new Date(s.quand || Date.now());
  ecrire('<span class="c"># jardin restauré (sauvé le ' + d.toLocaleDateString('fr-FR') + ' à ' + d.toLocaleTimeString('fr-FR', {hour: '2-digit', minute: '2-digit'}) + ')</span>');
  return true;
}

const COMMANDES = {
  aide() {
    [['planter(n)', 'plante un jardin (n fleurs)'], ['hasard()', 'ajoute une fleur au hasard'], ['bouquet("sakura", "lotus")', 'un bouquet de votre choix'],
     ['vent()', 'fait souffler le vent'], ['jour() / nuit()', 'change l’ambiance'], ['pluie()', 'la pluie fait pousser plus vite'], ['automne()', 'les pétales tombent'],
     ['tour()', 'tour du monde, une fleur après l’autre'], ['region("Asie")', 'Europe, Asie, Afrique, Amériques, Océanie, Tout'],
     ['fiche("sakura")', 'la fiche d’une fleur'], ['quiz()', 'devinez le pays'], ['creer(couleur="bleu", petales=7)', 'inventez une fleur'],
     ['sauver() / oublier()', 'garder le jardin sur l’appareil'], ['photo()', 'enregistre une image du jardin'],
     ['herbier() / liste()', 'toutes les fleurs'], ['menu()', 'le menu'], ['vider() / effacer()', 'vide le jardin / la console']]
      .forEach(([c, d]) => ecrire('  <span class="f">' + esc(c).replace(/(&quot;[^&]*&quot;)/g, '<span class="s">$1</span>') + '</span>\n      <span class="c"># ' + esc(d) + '</span>'));
  },
  planter(a) {
    const n = parseInt(args(a).pos[0] || args(a).kw.n);
    const k = jardin(n ? Math.max(1, Math.min(30, n)) : 0);
    ecrire('<span class="ok">[OK]</span> <span class="o">' + k + '</span> fleurs en construction' + (region !== 'Tout' ? ' · region=' + str(region) : ''));
  },
  hasard() { const f = choix(filtre()); planter(f, null, null, 0); ecrire('<span class="ok">[OK]</span> ' + esc(f.nom) + ' <span class="c">#</span> ' + str(f.pays)); },
  bouquet(a) {
    const {pos} = args(a);
    let liste = pos.map(trouver).filter(Boolean);
    const inconnus = pos.filter(x => !trouver(x));
    if (inconnus.length) ecrire('<span class="k">KeyError</span>: ' + inconnus.map(str).join(', ') + ' <span class="c"># ignorées</span>');
    if (!liste.length) liste = melange(filtre()).slice(0, 5);
    jardinEcran.vider();
    liste.slice(0, 12).forEach((f, i) => planter(f, null, 50 + (i - (liste.length - 1) / 2) * Math.min(9, 60 / liste.length) + hasard(-2, 2), i * .15, hasard(0, .25)));
    ecrire('<span class="ok">[OK]</span> bouquet de <span class="o">' + Math.min(12, liste.length) + '</span> : ' + liste.slice(0, 12).map(f => esc(f.nom)).join(', '));
  },
  vent() {
    jardinEcran.vent = !jardinEcran.vent;
    jardinEcran.lancer();
    presser('b-vent', jardinEcran.vent);
    ecrire(jardinEcran.vent ? '<span class="c"># ~ ~ ~ le vent se lève</span>' : '<span class="c"># le vent tombe</span>');
  },
  jour() { mettreAmbiance('jour', true); },
  nuit() { mettreAmbiance('nuit', true); },
  pluie() {
    etat.pluie = !etat.pluie; presser('b-pluie', etat.pluie); jardinEcran.lancer();
    clearInterval(pluieId); pluieId = null;
    if (etat.pluie) {
      pluieId = setInterval(() => { if (jardinEcran.plantes.length < 14) planter(choix(filtre()), null, null, 0); }, 2600);
      ecrire('<span class="c"># \' , \' , il pleut : les fleurs poussent deux fois plus vite</span>');
    } else ecrire('<span class="c"># la pluie s’arrête</span>');
  },
  automne() {
    etat.automne = !etat.automne; presser('b-automne', etat.automne); jardinEcran.lancer();
    ecrire(etat.automne ? '<span class="c"># les pétales s’envolent</span>' : '<span class="c"># fin de l’automne</span>');
  },
  tour,
  vider() { jardinEcran.vider(); compte(); ecrire('<span class="v">None</span>'); },
  region(a) {
    const v = args(a).pos[0] || 'Tout';
    const r = ['Tout', ...REGIONS].find(x => norm(x) === norm(v));
    if (!r) return ecrire('<span class="k">ValueError</span>: région inconnue ' + str(v) + '. Choix : ' + ['Tout', ...REGIONS].map(str).join(', '));
    region = r; garder('jardin-region', region);
    puces();
    COMMANDES.planter('');
  },
  fiche(a) {
    const v = args(a).pos[0];
    const f = v ? trouver(v) : choix(FLEURS);
    if (!f) return ecrire('<span class="k">KeyError</span>: ' + str(v) + ' <span class="c"># essayez liste()</span>');
    ouvrir(f);
    ecrire('<span class="f">Fleur</span>(' + str(f.nom) + ', ' + str(f.pays) + ')');
  },
  quiz() { quiz(); ecrire('<span class="c"># quiz lancé · série en cours : ' + serie + '</span>'); },
  creer(a) {
    const {pos, kw} = args(a);
    const couleur = norm(kw.couleur || pos[0] || choix(Object.keys(COULEURS))).replace(/\s+/g, '-');
    if (!(couleur in COULEURS)) return ecrire('<span class="k">ValueError</span>: couleur ' + str(couleur) + '. Choix : ' + Object.keys(COULEURS).map(str).join(', '));
    const petales = Math.max(3, Math.min(16, parseInt(kw.petales || pos[1]) || 6));
    const forme = ['rond', 'pointu', 'encoche', 'fin'].includes(norm(kw.forme || '')) ? norm(kw.forme) : 'rond';
    const nom = (kw.nom || pos[2] || 'Fleur ' + couleur).slice(0, 24);
    const p = {id: 'creation-' + Date.now().toString(36), couleur, petales, forme, nom, graine: (Math.random() * 1e9) | 0};
    const f = fleurCreee(p);
    creations.push(f);
    garder('jardin-creations', creations.map(c => c.p));
    planter(f, 0, null, 0, hasard(0, .3));
    grille();
    ecrire('<span class="ok">[OK]</span> ' + esc(nom) + ' est née <span class="c"># elle est aussi dans l’herbier</span>');
  },
  sauver, photo,
  oublier() {
    try { localStorage.removeItem('jardin-sauve'); } catch (e) {}
    ecrire('<span class="ok">[OK]</span> sauvegarde effacée <span class="c"># le jardin repartira de zéro</span>');
  },
  herbier() { grille(); panneau('herbier', true); ecrire('<span class="c"># herbier : ' + tout().length + ' fleurs</span>'); },
  liste() {
    [...REGIONS, 'Mes créations'].forEach(r => {
      const l = tout().filter(f => f.region === r); if (!l.length) return;
      ecrire('<span class="c"># ' + esc(r) + '</span>');
      l.forEach(f => ecrire('  ' + str(f.id) + ' '.repeat(Math.max(1, 15 - f.id.length)) + esc(f.nom) + ' <span class="c">·</span> ' + esc(f.pays)));
    });
  },
  menu() { menu(); },
  effacer() { con.innerHTML = ''; },
};
COMMANDES.help = COMMANDES.aide; COMMANDES.clear = COMMANDES.effacer; COMMANDES.créer = COMMANDES.creer;

function executer(c) {
  c = c.trim(); if (!c) return;
  const m = c.match(/^([A-Za-zéè_][\wéè]*)\s*(?:\(([\s\S]*)\))?$/);
  if (m && m[1] === 'menu') return COMMANDES.menu();
  echo(c);
  if (!m) return ecrire('<span class="k">SyntaxError</span>: invalid syntax <span class="c"># essayez aide()</span>');
  const fn = COMMANDES[m[1]];
  if (!fn) return ecrire('<span class="k">NameError</span>: name ' + str(m[1]) + ' is not defined <span class="c"># essayez aide()</span>');
  if (m[2] === undefined) return ecrire('<span class="c">&lt;function ' + esc(m[1]) + '&gt; # ajoutez () pour l’appeler</span>');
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
  executer(b.dataset.c);
  if (dansMenu && !/^menu/.test(b.dataset.c)) menu(false);
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  $$('.panneau.ouvert').forEach(p => panneau(p.id, false));
  menu(false);
});

const replier = on => { $('.app').classList.toggle('replie', on); $('#b-console').setAttribute('aria-expanded', !on); $('#b-console').textContent = on ? '▴ console' : '▾ console'; garder('jardin-console-repliee', on); };
$('#b-console').onclick = () => replier(!$('.app').classList.contains('replie'));
replier(lire('jardin-console-repliee', false));
ecrire('<span class="c"># Jardin du monde · ' + FLEURS.length + ' fleurs prêtes à pousser · aide() pour les commandes</span>');
puces();
mettreAmbiance(ambiance, false);
const routeFiche = () => { const m = location.hash.match(/^#fiche-([\w-]+)$/); const f = m && tout().find(x => x.id === m[1]); if (f) ouvrir(f); };
addEventListener('hashchange', routeFiche);
const demarrer = () => { jardinEcran.taille(); if (!restaurer()) executer('planter()'); routeFiche(); };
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
                .replace("__NBPAYS__", str(len({e["pays"] for e in CATALOGUE})))
                .replace("__NBPAYS__", str(len({e["pays"] for e in CATALOGUE})))
                .replace("__NBPAYS__", str(len({e["pays"] for e in CATALOGUE})))
                .replace("__NBPAYS__", str(len({e["pays"] for e in CATALOGUE})))
                .replace("__NBPAYS__", str(len({e["pays"] for e in CATALOGUE})))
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
