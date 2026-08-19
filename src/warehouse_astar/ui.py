"""
ui.py
=====
Futuristic pygame interface for the Autonomous Warehouse AI.

This module is PURELY presentational.  It never decides anything about the
search -- it only draws the state produced by :mod:`astar`, :mod:`warehouse`
and :mod:`forklift`.  That separation is deliberate: the algorithm can be
explained and tested without ever opening a window.
"""

from __future__ import annotations

import math
import random
from collections import deque
from typing import Dict, List, Optional, Sequence, Tuple

import pygame

from config import *          # noqa: F401,F403  (layout + palette constants)
from warehouse import SHELF


# ======================================================================
#  SMALL HELPERS
# ======================================================================
def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def mix(c1, c2, t: float):
    t = max(0.0, min(1.0, t))
    return (int(lerp(c1[0], c2[0], t)),
            int(lerp(c1[1], c2[1], t)),
            int(lerp(c1[2], c2[2], t)))


def pulse(t: float, speed: float = 3.0, low: float = 0.35, high: float = 1.0) -> float:
    return low + (high - low) * (0.5 + 0.5 * math.sin(t * speed))


class Fonts:
    """All fonts used by the interface (digital / monospace look)."""

    def __init__(self) -> None:
        def f(size, bold=False):
            return pygame.font.SysFont(FONT_CANDIDATES, size, bold=bold)

        self.title = f(22, True)
        self.subtitle = f(12, False)
        self.panel = f(13, True)
        self.body = f(13, False)
        self.body_b = f(13, True)
        self.small = f(11, False)
        self.small_b = f(11, True)
        self.tiny = f(10, False)
        self.table = f(12, False)
        self.table_b = f(12, True)
        self.metric = f(26, True)
        self.big = f(34, True)
        self.huge = f(44, True)
        self.grid_label = f(11, True)


# ======================================================================
#  NEON DRAWING PRIMITIVES
# ======================================================================
_glow_cache: Dict[tuple, pygame.Surface] = {}


def neon_rect(surface, rect, color, radius=6, width=1, glow=6, glow_alpha=44):
    """Rounded rectangle outline with a soft neon halo around it."""
    rect = pygame.Rect(rect)
    key = (rect.w, rect.h, color, radius, width, glow, glow_alpha)
    surf = _glow_cache.get(key)
    if surf is None:
        pad = glow + 2
        surf = pygame.Surface((rect.w + pad * 2, rect.h + pad * 2), pygame.SRCALPHA)
        for i in range(glow, 0, -1):
            a = int(glow_alpha * (1.0 - i / (glow + 1.0)))
            pygame.draw.rect(surf, (*color, a),
                             pygame.Rect(pad - i, pad - i, rect.w + i * 2, rect.h + i * 2),
                             width=1, border_radius=radius + i)
        pygame.draw.rect(surf, (*color, 235),
                         pygame.Rect(pad, pad, rect.w, rect.h),
                         width=width, border_radius=radius)
        _glow_cache[key] = surf
    surface.blit(surf, (rect.x - glow - 2, rect.y - glow - 2))


def fill_rect_alpha(surface, rect, color, alpha, radius=0):
    rect = pygame.Rect(rect)
    key = ("fill", rect.w, rect.h, color, alpha, radius)
    surf = _glow_cache.get(key)
    if surf is None:
        surf = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
        pygame.draw.rect(surf, (*color, alpha), surf.get_rect(), border_radius=radius)
        _glow_cache[key] = surf
    surface.blit(surf, rect.topleft)


def text(surface, font, string, pos, color=TEXT, center=False, right=False):
    img = font.render(str(string), True, color)
    r = img.get_rect()
    if center:
        r.center = pos
    elif right:
        r.midright = pos
    else:
        r.topleft = pos
    surface.blit(img, r)
    return r


def wrap_text(string: str, font, max_w: int) -> List[str]:
    words = string.split(" ")
    lines, line = [], ""
    for w in words:
        trial = (line + " " + w).strip()
        if font.size(trial)[0] <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def draw_panel(surface, fonts: Fonts, rect, title: str, accent=NEON_CYAN,
               subtitle: str = "") -> pygame.Rect:
    """Standard HUD panel.  Returns the inner content rect."""
    rect = pygame.Rect(rect)
    fill_rect_alpha(surface, rect, PANEL, 235, radius=8)
    neon_rect(surface, rect, accent, radius=8, width=1, glow=7, glow_alpha=40)

    # header bar
    header = pygame.Rect(rect.x + 1, rect.y + 1, rect.w - 2, 26)
    fill_rect_alpha(surface, header, accent, 22, radius=8)
    pygame.draw.line(surface, mix(accent, PANEL, 0.45),
                     (rect.x + 10, rect.y + 27), (rect.right - 10, rect.y + 27))
    # corner tick
    pygame.draw.line(surface, accent, (rect.x + 8, rect.y + 8), (rect.x + 8, rect.y + 20), 2)
    text(surface, fonts.panel, title.upper(), (rect.x + 16, rect.y + 7), accent)
    if subtitle:
        text(surface, fonts.tiny, subtitle.upper(),
             (rect.right - 12, rect.y + 14), TEXT_DIM, right=True)

    return pygame.Rect(rect.x + 12, rect.y + 34, rect.w - 24, rect.h - 46)


# ======================================================================
#  BUTTONS
# ======================================================================
class Button:
    """A futuristic control.  ``toggle`` buttons stay lit while active."""

    def __init__(self, name, label, rect, accent=NEON_CYAN, toggle=False,
                 active=False, hint=""):
        self.name = name
        self.label = label
        self.rect = pygame.Rect(rect)
        self.accent = accent
        self.toggle = toggle
        self.active = active
        self.enabled = True
        self.hint = hint
        self.hover = False
        self.flash = 0.0

    def hit(self, pos) -> bool:
        return self.enabled and self.rect.collidepoint(pos)

    def draw(self, surface, fonts: Fonts, t: float) -> None:
        accent = self.accent if self.enabled else TEXT_DIM
        lit = self.active or self.flash > 0

        if lit:
            fill_rect_alpha(surface, self.rect, accent, 60, radius=6)
            neon_rect(surface, self.rect, accent, radius=6, width=1,
                      glow=8, glow_alpha=70)
            label_col = WHITE
        else:
            fill_rect_alpha(surface, self.rect, PANEL_LIGHT, 230, radius=6)
            neon_rect(surface, self.rect, accent, radius=6, width=1,
                      glow=5 if self.hover else 3,
                      glow_alpha=55 if self.hover else 26)
            label_col = mix(accent, WHITE, 0.35) if self.enabled else TEXT_DIM

        if self.hover and self.enabled and not lit:
            fill_rect_alpha(surface, self.rect, accent, 24, radius=6)

        text(surface, fonts.small_b, self.label, self.rect.center, label_col, center=True)

        if self.toggle:
            dot = (self.rect.right - 9, self.rect.y + 8)
            col = accent if self.active else (40, 52, 76)
            pygame.draw.circle(surface, col, dot, 3)

        self.flash = max(0.0, self.flash - 0.05)


# ======================================================================
#  DECISION LOG CONSOLE
# ======================================================================
TAG_COLORS = {
    "AI": NEON_CYAN,
    "A*": NEON_PURPLE,
    "AGENT": NEON_ORANGE,
    "SYSTEM": NEON_GREEN,
    "WARN": NEON_RED,
    "GAME": NEON_YELLOW,
}


class Console:
    """The live AI decision log."""

    def __init__(self, max_lines: int = MAX_LOG_LINES) -> None:
        self.lines: deque = deque(maxlen=max_lines)

    def log(self, tag: str, message: str) -> None:
        self.lines.append((tag, message))

    def clear(self) -> None:
        self.lines.clear()

    def draw(self, surface, fonts: Fonts, inner: pygame.Rect) -> None:
        line_h = 15
        max_rows = inner.h // line_h
        rendered: List[Tuple[str, str]] = []

        for tag, msg in list(self.lines)[-max_rows - 8:]:
            prefix = f"[{tag}] "
            avail = inner.w - fonts.small.size(prefix)[0] - 6
            parts = wrap_text(msg, fonts.small, max(40, avail))
            for i, part in enumerate(parts):
                rendered.append((tag if i == 0 else "", part))

        rendered = rendered[-max_rows:]
        y = inner.y
        for i, (tag, msg) in enumerate(rendered):
            fade = 1.0 if i > len(rendered) - 12 else 0.55
            if tag:
                col = TAG_COLORS.get(tag, TEXT)
                r = text(surface, fonts.small, f"[{tag}]", (inner.x, y),
                         mix(PANEL, col, fade))
                text(surface, fonts.small, msg, (r.right + 5, y),
                     mix(PANEL, TEXT_BRIGHT, fade))
            else:
                text(surface, fonts.small, msg, (inner.x + 22, y),
                     mix(PANEL, TEXT, fade * 0.9))
            y += line_h


# ======================================================================
#  PARTICLES
# ======================================================================
class Particles:
    """Cheap neon sparks for pickup / delivery / level events."""

    def __init__(self) -> None:
        self.items: List[list] = []

    def burst(self, x: float, y: float, color, count: int = 22,
              speed: float = 150.0, life: float = 0.8) -> None:
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(speed * 0.3, speed)
            self.items.append([x, y,
                               math.cos(ang) * spd, math.sin(ang) * spd,
                               life * random.uniform(0.6, 1.2), life, color,
                               random.uniform(1.5, 3.5)])

    def ring(self, x: float, y: float, color, count: int = 26, speed: float = 110.0):
        for i in range(count):
            ang = math.tau * i / count
            self.items.append([x, y,
                               math.cos(ang) * speed, math.sin(ang) * speed,
                               0.7, 0.7, color, 2.0])

    def update(self, dt: float) -> None:
        for p in self.items[:]:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[2] *= 0.94
            p[3] *= 0.94
            p[4] -= dt
            if p[4] <= 0:
                self.items.remove(p)

    def draw(self, surface, clip: Optional[pygame.Rect] = None) -> None:
        for x, y, _vx, _vy, life, life0, color, size in self.items:
            if clip and not clip.collidepoint(x, y):
                continue
            a = max(0.0, min(1.0, life / life0))
            r = max(1, int(size * a))
            s = pygame.Surface((r * 4, r * 4), pygame.SRCALPHA)
            pygame.draw.circle(s, (*color, int(70 * a)), (r * 2, r * 2), r * 2)
            pygame.draw.circle(s, (*color, int(230 * a)), (r * 2, r * 2), r)
            surface.blit(s, (x - r * 2, y - r * 2))

    def clear(self) -> None:
        self.items.clear()


# ======================================================================
#  SCANLINE / VIGNETTE OVERLAY
# ======================================================================
def build_scanlines(w: int, h: int) -> pygame.Surface:
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    for y in range(0, h, 3):
        pygame.draw.line(surf, (0, 0, 0, 26), (0, y), (w, y))
    return surf


def build_backdrop(w: int, h: int) -> pygame.Surface:
    """Dark gradient background with a faint tech grid."""
    surf = pygame.Surface((w, h))
    for y in range(h):
        t = y / float(h)
        surf.fill(mix(BG, BG_DEEP, t), pygame.Rect(0, y, w, 1))
    for x in range(0, w, 40):
        pygame.draw.line(surf, (11, 15, 26), (x, 0), (x, h))
    for y in range(0, h, 40):
        pygame.draw.line(surf, (11, 15, 26), (0, y), (w, y))
    return surf


# ======================================================================
#  CONTROL BAR
# ======================================================================
def build_controls(fonts: Fonts) -> Dict[str, Button]:
    """Create every control button, laid out left to right."""
    specs = [
        ("start",       "> START MISSION", NEON_GREEN,  False),
        ("new",         "// GENERATE NEW LEVEL", NEON_CYAN, False),
        ("pause",       "|| PAUSE",        NEON_YELLOW, True),
        ("reset",       "<> RESET",        NEON_ORANGE, False),
        ("speed1",      "1x",              NEON_BLUE,   True),
        ("speed2",      "2x",              NEON_BLUE,   True),
        ("speed4",      "4x",              NEON_BLUE,   True),
        ("show_search", "SHOW SEARCH",     NEON_PURPLE, True),
        ("show_table",  "HEURISTIC",       NEON_PURPLE, True),
        ("explain",     "EXPLAIN MODE",    NEON_PINK,   True),
        ("peas",        "i AI DETAILS",    NEON_BLUE,   True),
        ("algo",        "A* ALGORITHM",    NEON_BLUE,   True),
        ("demo",        "DEMO MODE",       NEON_ORANGE, True),
    ]

    bar = pygame.Rect(CONTROL_RECT)
    x = bar.x + 8
    gap = 7
    buttons: Dict[str, Button] = {}
    for name, label, accent, toggle in specs:
        w = fonts.small_b.size(label)[0] + 24
        rect = pygame.Rect(x, bar.y + 7, w, bar.h - 14)
        buttons[name] = Button(name, label, rect, accent, toggle)
        x += w + gap

    buttons["speed1"].active = True
    buttons["show_search"].active = True
    buttons["show_table"].active = True
    return buttons


def draw_control_bar(surface, fonts: Fonts, buttons: Dict[str, Button], t: float):
    bar = pygame.Rect(CONTROL_RECT)
    fill_rect_alpha(surface, bar, PANEL, 225, radius=8)
    neon_rect(surface, bar, PANEL_EDGE, radius=8, width=1, glow=4, glow_alpha=30)
    for b in buttons.values():
        b.draw(surface, fonts, t)


# ======================================================================
#  HEADER
# ======================================================================
def draw_header(surface, fonts: Fonts, level: int, score: int, xp: int,
                status: str, status_color, t: float) -> None:
    rect = pygame.Rect(HEADER_RECT)
    fill_rect_alpha(surface, rect, PANEL, 240)
    pygame.draw.line(surface, NEON_CYAN, (0, rect.bottom - 1),
                     (rect.right, rect.bottom - 1))
    fill_rect_alpha(surface, pygame.Rect(0, rect.bottom - 4, rect.w, 4),
                    NEON_CYAN, 40)

    # animated logo block
    p = pulse(t, 2.2, 0.4, 1.0)
    pygame.draw.rect(surface, mix(PANEL, NEON_CYAN, p), pygame.Rect(16, 16, 6, 26))
    pygame.draw.rect(surface, mix(PANEL, NEON_PURPLE, 1 - p), pygame.Rect(26, 22, 6, 20))

    text(surface, fonts.title, "AUTONOMOUS WAREHOUSE AI", (44, 8), WHITE)
    r = text(surface, fonts.subtitle, "// A*  COMMAND  CENTER", (46, 34), NEON_CYAN)
    text(surface, fonts.subtitle,
         "INFORMED SEARCH  ::  MANHATTAN HEURISTIC", (r.right + 18, 34), TEXT_DIM)

    # right hand readouts
    def stat(label, value, color, x):
        text(surface, fonts.tiny, label, (x, 10), TEXT_DIM)
        text(surface, fonts.body_b, value, (x, 26), color)

    stat("LEVEL", f"{level:02d}", NEON_YELLOW, 900)
    stat("SCORE", f"{score:,}", NEON_GREEN, 990)
    stat("XP", f"{xp:,}", NEON_PURPLE, 1120)
    stat("AGENT STATUS", status, status_color, 1220)


# ======================================================================
#  THE WAREHOUSE GRID
# ======================================================================
class GridRenderer:
    """Draws the warehouse, the live A* search and the forklift."""

    LEGEND_H = 24

    def __init__(self) -> None:
        self.origin = (0, 0)
        self.cell = 30

    def layout(self, inner: pygame.Rect, warehouse) -> None:
        avail_h = inner.h - self.LEGEND_H
        self.cell = max(8, min(inner.w // warehouse.width, avail_h // warehouse.height))
        gw = self.cell * warehouse.width
        gh = self.cell * warehouse.height
        self.origin = (inner.x + (inner.w - gw) // 2, inner.y + (avail_h - gh) // 2)

    def cell_rect(self, pos) -> pygame.Rect:
        return pygame.Rect(self.origin[0] + pos[0] * self.cell,
                           self.origin[1] + pos[1] * self.cell,
                           self.cell, self.cell)

    def to_pixels(self, fx: float, fy: float) -> Tuple[float, float]:
        return (self.origin[0] + (fx + 0.5) * self.cell,
                self.origin[1] + (fy + 0.5) * self.cell)

    # ------------------------------------------------------------------
    def draw(self, surface, fonts: Fonts, game) -> None:
        inner = draw_panel(surface, fonts, GRID_RECT, "WAREHOUSE GRID", NEON_CYAN,
                           f"{game.warehouse.width} x {game.warehouse.height}  "
                           f"4-DIRECTIONAL")
        self.layout(inner, game.warehouse)
        w = game.warehouse
        c = self.cell
        t = game.time

        gw, gh = c * w.width, c * w.height
        field = pygame.Rect(self.origin[0], self.origin[1], gw, gh)
        fill_rect_alpha(surface, field, C_FLOOR, 255, radius=4)

        # --- floor grid lines ------------------------------------------
        for x in range(w.width + 1):
            px = self.origin[0] + x * c
            pygame.draw.line(surface, GRID_LINE, (px, field.y), (px, field.bottom))
        for y in range(w.height + 1):
            py = self.origin[1] + y * c
            pygame.draw.line(surface, GRID_LINE, (field.x, py), (field.right, py))

        # --- A* search visualisation -----------------------------------
        if game.show_search:
            for pos in game.astar.closed_positions:
                self._search_cell(surface, pos, C_EXPANDED, 105)
            for pos in game.astar.open_positions:
                self._search_cell(surface, pos, C_OPEN_SET, 125)

        # --- optimal path ----------------------------------------------
        if game.display_path:
            self._draw_path(surface, game, t)

        # --- shelves ----------------------------------------------------
        for y in range(w.height):
            for x in range(w.width):
                if w.grid[y][x] == SHELF:
                    self._shelf(surface, (x, y), t)

        # --- current node ----------------------------------------------
        if game.show_search and game.astar.current and game.searching:
            r = self.cell_rect(game.astar.current)
            fill_rect_alpha(surface, r.inflate(-2, -2), C_CURRENT, 210, radius=3)
            neon_rect(surface, r.inflate(4, 4), C_CURRENT, radius=4, width=1,
                      glow=7, glow_alpha=90)

        # --- mission markers -------------------------------------------
        self._marker(surface, fonts, w.start, C_START, "S", t)
        if not game.package_taken and w.package:
            self._package(surface, fonts, w.package, t)
        self._bay(surface, fonts, w.goal, t, game.delivered)

        # --- the forklift ----------------------------------------------
        self._forklift(surface, game, t)

        # --- scanning sweep while searching -----------------------------
        if game.searching:
            sweep = int((t * 120) % (gh + 40)) - 20
            for k in range(6):
                yy = field.y + sweep - k * 3
                if field.y <= yy < field.bottom:
                    fill_rect_alpha(surface, pygame.Rect(field.x, yy, gw, 2),
                                    NEON_CYAN, 46 - k * 7)

        neon_rect(surface, field.inflate(4, 4), mix(NEON_CYAN, PANEL, 0.4),
                  radius=4, width=1, glow=5, glow_alpha=30)

        game.particles.draw(surface, field)
        self._banner(surface, fonts, game, field)
        self._legend(surface, fonts, inner)

        if game.explain_mode:
            self._explanation(surface, fonts, game, field)

    # ------------------------------------------------------------------
    def _search_cell(self, surface, pos, color, alpha):
        r = self.cell_rect(pos)
        fill_rect_alpha(surface, r.inflate(-2, -2), color, alpha, radius=2)

    def _shelf(self, surface, pos, t):
        r = self.cell_rect(pos).inflate(-2, -2)
        fill_rect_alpha(surface, r, (44, 12, 34), 255, radius=3)
        fill_rect_alpha(surface, r, C_SHELF, 44, radius=3)
        pygame.draw.rect(surface, mix(C_SHELF, PANEL, 0.35), r, width=1, border_radius=3)
        # shelf slats
        if self.cell >= 18:
            for i in (1, 2):
                yy = r.y + r.h * i // 3
                pygame.draw.line(surface, (90, 26, 62), (r.x + 2, yy), (r.right - 2, yy))

    def _draw_path(self, surface, game, t):
        path = game.display_path
        for i, pos in enumerate(path):
            r = self.cell_rect(pos)
            phase = pulse(t * 1.6 - i * 0.22, 3.0, 0.25, 1.0)
            fill_rect_alpha(surface, r.inflate(-6, -6), C_PATH,
                            int(60 + 90 * phase), radius=3)
        if len(path) > 1:
            pts = [self.to_pixels(p[0], p[1]) for p in path]
            pygame.draw.lines(surface, mix(C_PATH, WHITE, 0.25), False, pts, 2)

    def _marker(self, surface, fonts, pos, color, label, t):
        if not pos:
            return
        r = self.cell_rect(pos)
        fill_rect_alpha(surface, r.inflate(-3, -3), color, 70, radius=4)
        neon_rect(surface, r.inflate(-1, -1), color, radius=4, width=1,
                  glow=6, glow_alpha=int(60 * pulse(t, 2.5, 0.5, 1.0)))
        if self.cell >= 16:
            text(surface, fonts.grid_label, label, r.center, WHITE, center=True)

    def _package(self, surface, fonts, pos, t):
        r = self.cell_rect(pos)
        bob = math.sin(t * 4) * 2
        box = pygame.Rect(0, 0, int(self.cell * 0.62), int(self.cell * 0.62))
        box.center = (r.centerx, r.centery + bob)
        fill_rect_alpha(surface, box, C_PACKAGE, 190, radius=3)
        neon_rect(surface, box, C_PACKAGE, radius=3, width=1, glow=8,
                  glow_alpha=int(90 * pulse(t, 3.4, 0.5, 1.0)))
        pygame.draw.line(surface, WHITE, (box.x + 2, box.centery),
                         (box.right - 2, box.centery), 1)

    def _bay(self, surface, fonts, pos, t, delivered):
        if not pos:
            return
        r = self.cell_rect(pos)
        col = C_GOAL
        fill_rect_alpha(surface, r.inflate(-3, -3), col, 60, radius=4)
        # animated loading-bay chevrons
        steps = 3
        for i in range(steps):
            a = int(150 * pulse(t * 1.4 - i * 0.5, 3.0, 0.15, 1.0))
            inset = 3 + i * max(2, self.cell // 8)
            rr = r.inflate(-inset * 2, -inset * 2)
            if rr.w > 2 and rr.h > 2:
                pygame.draw.rect(surface, mix(PANEL, col, a / 255.0), rr,
                                 width=1, border_radius=2)
        neon_rect(surface, r.inflate(-1, -1), col, radius=4, width=1, glow=8,
                  glow_alpha=110 if delivered else 60)
        if self.cell >= 16:
            text(surface, fonts.grid_label, "G", r.center, WHITE, center=True)

    def _forklift(self, surface, game, t):
        fk = game.forklift
        cx, cy = self.to_pixels(fk.x, fk.y)
        size = self.cell * 0.72

        # neon trail
        for tx, ty, life in fk.trail:
            px, py = self.to_pixels(tx, ty)
            a = int(80 * life)
            s = pygame.Surface((int(size), int(size)), pygame.SRCALPHA)
            pygame.draw.rect(s, (*NEON_CYAN, a), s.get_rect(), border_radius=3)
            surface.blit(s, (px - size / 2, py - size / 2))

        body = pygame.Surface((int(size * 2.4), int(size * 2.4)), pygame.SRCALPHA)
        bc = body.get_rect().center
        h = size / 2

        # headlight cone
        cone = [(bc[0] + h * 0.6, bc[1]),
                (bc[0] + h * 3.0, bc[1] - h * 1.1),
                (bc[0] + h * 3.0, bc[1] + h * 1.1)]
        pygame.draw.polygon(body, (*NEON_YELLOW, 40), cone)

        # chassis
        chassis = pygame.Rect(0, 0, int(size), int(size * 0.78))
        chassis.center = bc
        pygame.draw.rect(body, (10, 30, 46), chassis, border_radius=3)
        pygame.draw.rect(body, NEON_CYAN, chassis, width=2, border_radius=3)

        # forks
        fork_y = int(size * 0.22)
        for sy in (-fork_y, fork_y):
            pygame.draw.line(body, NEON_CYAN,
                             (bc[0] + h * 0.5, bc[1] + sy),
                             (bc[0] + h * 1.7, bc[1] + sy), 2)

        # cabin light
        pygame.draw.circle(body, mix(NEON_CYAN, WHITE, pulse(t, 6, 0.2, 1.0)),
                           (int(bc[0] - h * 0.2), int(bc[1])), max(2, int(size * 0.12)))

        # carried package
        if fk.carrying:
            pkg = pygame.Rect(0, 0, int(size * 0.5), int(size * 0.5))
            pkg.center = (int(bc[0] + h * 1.35), int(bc[1]))
            pygame.draw.rect(body, NEON_ORANGE, pkg, border_radius=2)
            pygame.draw.rect(body, WHITE, pkg, width=1, border_radius=2)

        rotated = pygame.transform.rotate(body, -math.degrees(fk.heading))
        surface.blit(rotated, rotated.get_rect(center=(cx, cy)))

        # ground glow
        glow = pygame.Surface((int(size * 3), int(size * 3)), pygame.SRCALPHA)
        pygame.draw.circle(glow, (*NEON_CYAN, 30),
                           (int(size * 1.5), int(size * 1.5)), int(size * 1.4))
        surface.blit(glow, (cx - size * 1.5, cy - size * 1.5))

    # ------------------------------------------------------------------
    def _legend(self, surface, fonts, inner):
        items = [("FLOOR", (26, 34, 54)), ("SHELF", C_SHELF), ("OPEN SET", C_OPEN_SET),
                 ("EXPANDED", C_EXPANDED), ("CURRENT", C_CURRENT), ("PATH", C_PATH),
                 ("START", C_START), ("PACKAGE", C_PACKAGE), ("BAY", C_GOAL)]
        x = inner.x + 2
        y = inner.bottom - self.LEGEND_H + 8
        for label, col in items:
            pygame.draw.rect(surface, col, pygame.Rect(x, y + 2, 8, 8), border_radius=2)
            r = text(surface, fonts.tiny, label, (x + 12, y), TEXT_DIM)
            x = r.right + 10

    # ------------------------------------------------------------------
    def _banner(self, surface, fonts, game, field):
        """Floating mission toast (level ready / package collected / complete)."""
        if not game.banner_text:
            return
        label = fonts.body_b.render(game.banner_text, True, WHITE)
        box = pygame.Rect(0, 0, label.get_width() + 40, 30)
        box.midtop = (field.centerx, field.y + 8)
        fill_rect_alpha(surface, box, (6, 9, 18), 232, radius=15)
        fill_rect_alpha(surface, box, game.banner_color, 40, radius=15)
        neon_rect(surface, box, game.banner_color, radius=15, width=1,
                  glow=9, glow_alpha=80)
        text(surface, fonts.body_b, game.banner_text, box.center,
             game.banner_color, center=True)

    # ------------------------------------------------------------------
    def _explanation(self, surface, fonts, game, field):
        """AI EXPLANATION MODE: why did A* choose this node?"""
        lines = game.explanation_lines()
        if not lines:
            return
        w, pad = 300, 10
        h = 34 + len(lines) * 15
        box = pygame.Rect(field.right - w - 8, field.bottom - h - 8, w, h)
        fill_rect_alpha(surface, box, (8, 10, 22), 238, radius=6)
        neon_rect(surface, box, NEON_PINK, radius=6, width=1, glow=7, glow_alpha=60)
        text(surface, fonts.small_b, "WHY THIS NODE?", (box.x + pad, box.y + 8), NEON_PINK)
        y = box.y + 26
        for line, col in lines:
            text(surface, fonts.small, line, (box.x + pad, y), col)
            y += 15


# ======================================================================
#  RIGHT-HAND PANELS
# ======================================================================
def draw_status_panel(surface, fonts: Fonts, game) -> None:
    inner = draw_panel(surface, fonts, STATUS_RECT, "AI AGENT STATUS", NEON_BLUE,
                       "AUTONOMOUS")
    x, y = inner.x, inner.y
    lh = 18

    def row(label, value, color=TEXT_BRIGHT):
        nonlocal y
        text(surface, fonts.small, label, (x, y), TEXT_DIM)
        text(surface, fonts.small_b, value, (inner.right, y), color, right=True)
        y += lh

    row("ALGORITHM", "A*  (A-STAR)", NEON_CYAN)
    row("HEURISTIC", "MANHATTAN", NEON_CYAN)
    row("MOVEMENT", "4-DIRECTIONAL", TEXT_BRIGHT)
    row("STATUS", game.status_text, game.status_color)
    y += 4
    pygame.draw.line(surface, PANEL_EDGE, (x, y), (inner.right, y))
    y += 6
    w = game.warehouse
    row("START", f"({w.start[0]},{w.start[1]})", C_START)
    row("PACKAGE", f"({w.package[0]},{w.package[1]})", C_PACKAGE)
    row("LOADING BAY", f"({w.goal[0]},{w.goal[1]})", C_GOAL)
    y += 4
    pygame.draw.line(surface, PANEL_EDGE, (x, y), (inner.right, y))
    y += 6
    row("MISSION", "DELIVER PACKAGE", NEON_YELLOW)
    row("PHASE", game.phase_text, game.phase_color)


def draw_performance_panel(surface, fonts: Fonts, game) -> None:
    inner = draw_panel(surface, fonts, PERF_RECT, "A* PERFORMANCE", NEON_GREEN,
                       game.metrics_label)
    m = game.shown_metrics
    x, y = inner.x, inner.y

    big = [("PATH COST", f"{m['path_cost']}", NEON_GREEN),
           ("NODES EXPANDED", f"{m['nodes_expanded']}", NEON_PURPLE)]
    col_w = inner.w // 2
    for i, (label, value, col) in enumerate(big):
        bx = x + i * col_w
        text(surface, fonts.tiny, label, (bx, y), TEXT_DIM)
        text(surface, fonts.metric, value, (bx, y + 13), col)
    y += 52

    pygame.draw.line(surface, PANEL_EDGE, (x, y), (inner.right, y))
    y += 8

    def row(label, value, color=TEXT_BRIGHT):
        nonlocal y
        text(surface, fonts.small, label, (x, y), TEXT_DIM)
        text(surface, fonts.small_b, value, (inner.right, y), color, right=True)
        y += 17

    row("NODES GENERATED", f"{m['nodes_generated']}", NEON_YELLOW)
    row("PATH LENGTH", f"{m['path_length']} cells", TEXT_BRIGHT)
    row("SEARCH TIME", f"{m['search_time_ms']:.3f} ms", NEON_CYAN)
    row("MAX FRONTIER", f"{m['max_frontier']}", TEXT_BRIGHT)
    row("TOTAL (BOTH PHASES)",
        f"cost {game.total_cost}  exp {game.total_expanded}", NEON_ORANGE)


def draw_heuristic_panel(surface, fonts: Fonts, game) -> None:
    inner = draw_panel(surface, fonts, HEURISTIC_RECT, "A* HEURISTIC ANALYSIS",
                       NEON_PURPLE, "f(n) = g(n) + h(n)")
    x, y = inner.x, inner.y

    goal = game.current_goal
    text(surface, fonts.small, "h(n) = |x - gx| + |y - gy|", (x, y), NEON_CYAN)
    text(surface, fonts.small, f"GOAL ({goal[0]},{goal[1]})" if goal else "GOAL --",
         (inner.right, y), TEXT_DIM, right=True)
    y += 20

    if not game.show_table:
        text(surface, fonts.small, "HEURISTIC TABLE HIDDEN", (x, y + 10), TEXT_DIM)
        return

    cols = [("NODE", x), ("g(n)", x + 96), ("h(n)", x + 150),
            ("f(n)", x + 204), ("STATUS", x + 262)]
    for label, cx in cols:
        text(surface, fonts.table_b, label, (cx, y), TEXT_DIM)
    y += 16
    pygame.draw.line(surface, PANEL_EDGE, (x, y), (inner.right, y))
    y += 5

    status_colors = {"Current": WHITE, "Open": NEON_YELLOW,
                     "Expanded": NEON_PURPLE, "Path": NEON_GREEN}

    rows = game.table_rows
    for rec in rows:
        if y > inner.bottom - 74:
            break
        col = status_colors.get(rec.status, TEXT)
        if rec.status == "Current":
            fill_rect_alpha(surface, pygame.Rect(x - 4, y - 2, inner.w + 8, 16),
                            WHITE, 26, radius=3)
        text(surface, fonts.table, f"({rec.position[0]},{rec.position[1]})",
             (cols[0][1], y), TEXT_BRIGHT)
        text(surface, fonts.table, f"{rec.g}", (cols[1][1], y), NEON_BLUE)
        text(surface, fonts.table, f"{rec.h}", (cols[2][1], y), NEON_CYAN)
        text(surface, fonts.table_b, f"{rec.f}", (cols[3][1], y), col)
        text(surface, fonts.table, rec.status.upper(), (cols[4][1], y), col)
        y += 16

    # footer summary
    fy = inner.bottom - 62
    pygame.draw.line(surface, PANEL_EDGE, (x, fy), (inner.right, fy))
    fy += 6
    text(surface, fonts.small, f"OPEN SET   {len(game.astar.open_positions)}",
         (x, fy), NEON_YELLOW)
    text(surface, fonts.small, f"CLOSED SET  {len(game.astar.closed_positions)}",
         (x + 170, fy), NEON_PURPLE)
    fy += 17
    text(surface, fonts.small, f"EXPANSIONS  {game.astar.metrics.nodes_expanded}",
         (x, fy), TEXT)
    text(surface, fonts.small, f"GENERATED   {game.astar.metrics.nodes_generated}",
         (x + 170, fy), TEXT)
    fy += 17
    text(surface, fonts.tiny,
         "SELECTION RULE: EXPAND THE OPEN NODE WITH THE LOWEST f(n)",
         (x, fy), TEXT_DIM)


def draw_mission_panel(surface, fonts: Fonts, game) -> None:
    if game.demo_mode:
        _draw_demo_band(surface, fonts, game)
        return

    inner = draw_panel(surface, fonts, MISSION_RECT, "MISSION CONTROL", NEON_YELLOW,
                       f"LEVEL {game.level:02d}")
    x, y = inner.x, inner.y

    checks = [("MAP GENERATED", game.check_map),
              ("PATH FOUND", game.check_path),
              ("PACKAGE COLLECTED", game.check_package),
              ("DELIVERY COMPLETE", game.check_delivery)]
    for label, done in checks:
        col = NEON_GREEN if done else TEXT_DIM
        mark = "[x]" if done else "[ ]"
        text(surface, fonts.small_b, mark, (x, y), col)
        text(surface, fonts.small, label, (x + 28, y), col if done else TEXT_DIM)
        y += 17

    # right half: level / score / xp
    rx = inner.x + inner.w // 2 + 20
    text(surface, fonts.tiny, "LEVEL", (rx, inner.y), TEXT_DIM)
    text(surface, fonts.big, f"{game.level:02d}", (rx, inner.y + 12), NEON_YELLOW)

    text(surface, fonts.tiny, "SCORE", (rx + 90, inner.y), TEXT_DIM)
    text(surface, fonts.metric, f"{game.score:,}", (rx + 90, inner.y + 14), NEON_GREEN)

    text(surface, fonts.tiny, "XP", (rx + 90, inner.y + 44), TEXT_DIM)
    text(surface, fonts.body_b, f"{game.xp:,}", (rx + 112, inner.y + 42), NEON_PURPLE)

    text(surface, fonts.tiny, "TOTAL COST", (rx + 204, inner.y), TEXT_DIM)
    text(surface, fonts.metric, f"{game.total_cost}", (rx + 204, inner.y + 14),
         NEON_CYAN)
    text(surface, fonts.tiny, "EXPANDED", (rx + 204, inner.y + 44), TEXT_DIM)
    text(surface, fonts.small_b, f"{game.total_expanded}", (rx + 274, inner.y + 43),
         NEON_PURPLE)


def _draw_demo_band(surface, fonts: Fonts, game) -> None:
    """DEMO MODE: oversized metrics that read clearly on a screen recording."""
    rect = pygame.Rect(MISSION_RECT)
    fill_rect_alpha(surface, rect, PANEL, 240, radius=8)
    neon_rect(surface, rect, NEON_ORANGE, radius=8, width=1, glow=9, glow_alpha=70)

    m = game.shown_metrics
    cells = [("LEVEL", f"{game.level:02d}", NEON_YELLOW),
             ("PATH COST", f"{game.total_cost or m['path_cost']}", NEON_GREEN),
             ("EXPANDED", f"{game.total_expanded or m['nodes_expanded']}", NEON_PURPLE),
             ("SEARCH ms", f"{game.total_time_ms:.2f}", NEON_CYAN),
             ("SCORE", f"{game.score:,}", NEON_ORANGE)]
    cw = rect.w // len(cells)
    for i, (label, value, col) in enumerate(cells):
        cx = rect.x + cw * i + cw // 2
        text(surface, fonts.small, label, (cx, rect.y + 14), TEXT_DIM, center=True)
        text(surface, fonts.big, value, (cx, rect.y + 58), col, center=True)
        if i:
            pygame.draw.line(surface, PANEL_EDGE, (rect.x + cw * i, rect.y + 12),
                             (rect.x + cw * i, rect.bottom - 12))


def draw_log_panel(surface, fonts: Fonts, game) -> None:
    inner = draw_panel(surface, fonts, LOG_RECT, "LIVE AI DECISION LOG",
                       NEON_ORANGE, "REAL TIME")
    game.console.draw(surface, fonts, inner)


# ======================================================================
#  OVERLAYS  (PEAS / ALGORITHM)
# ======================================================================
PEAS_TEXT = [
    ("PERFORMANCE MEASURE", NEON_GREEN, [
        "Minimum path cost (optimal route)",
        "Successful package delivery",
        "Low search time",
        "Fewer expanded nodes",
    ]),
    ("ENVIRONMENT", NEON_CYAN, [
        "2-D grid warehouse (fully observable, static, discrete)",
        "Static shelf obstacles",
        "Packages awaiting collection",
        "Loading bays / delivery points",
    ]),
    ("ACTUATORS", NEON_ORANGE, [
        "Forklift movement: UP / DOWN / LEFT / RIGHT",
        "Package pickup mechanism",
        "Package delivery / release",
    ]),
    ("SENSORS", NEON_PURPLE, [
        "Grid state (walkable floor vs shelf)",
        "Own position within the warehouse",
        "Obstacle detection",
        "Package location",
        "Loading bay (goal) location",
    ]),
]

ALGO_TEXT = [
    ("A*  =  g(n) + h(n)", NEON_CYAN, [
        "g(n) : the ACTUAL cost of the best path found so far from START to n.",
        "h(n) : the ESTIMATED cost from n to the GOAL.",
        "f(n) : the estimated total cost of a solution passing through n.",
        "A* always expands the OPEN node with the lowest f(n).",
    ]),
    ("HEURISTIC  --  MANHATTAN DISTANCE", NEON_GREEN, [
        "h(n) = |x1 - x2| + |y1 - y2|",
        "The forklift moves only horizontally and vertically through the",
        "grid at a uniform cost of 1 per cell, so Manhattan Distance can",
        "never over-estimate the remaining cost.",
    ]),
    ("OPTIMALITY", NEON_YELLOW, [
        "The heuristic is admissible (never over-estimates) and consistent,",
        "therefore A* is guaranteed to return an OPTIMAL path.",
        "Because g(n) counts 1 per move, path cost = number of steps taken.",
    ]),
    ("SEARCH DATA STRUCTURES", NEON_PURPLE, [
        "OPEN SET   : priority queue (binary heap) ordered by f(n)  -- yellow",
        "CLOSED SET : states already expanded                       -- purple",
        "PARENT MAP : used to reconstruct the optimal path           -- green",
    ]),
]


def draw_overlay(surface, fonts: Fonts, title: str, sections, accent) -> None:
    dim = pygame.Surface((WINDOW_W, WINDOW_H), pygame.SRCALPHA)
    dim.fill((2, 4, 10, 205))
    surface.blit(dim, (0, 0))

    w, h = 840, 560
    rect = pygame.Rect((WINDOW_W - w) // 2, (WINDOW_H - h) // 2, w, h)
    inner = draw_panel(surface, fonts, rect, title, accent, "PRESS ESC TO CLOSE")

    y = inner.y + 4
    for heading, col, lines in sections:
        text(surface, fonts.body_b, heading, (inner.x, y), col)
        y += 20
        for line in lines:
            text(surface, fonts.body, "  " + line, (inner.x + 6, y), TEXT_BRIGHT)
            y += 17
        y += 10
