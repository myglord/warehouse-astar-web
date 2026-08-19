"""
forklift.py
===========
The autonomous agent's body: a futuristic forklift that follows the path
returned by A* with smooth (non-teleporting) movement.

The forklift holds a *floating point* position so it can be drawn part-way
between two grid cells.  It never chooses where to go by itself -- it simply
executes the optimal plan produced by :mod:`astar`, which keeps the AI
(search) and the actuators (movement) cleanly separated.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from config import FORKLIFT_SPEED
from warehouse import DIRECTION_NAMES

Position = Tuple[int, int]


class Forklift:
    """Actuators: MOVE (4-directional), PICK UP PACKAGE, DELIVER PACKAGE."""

    def __init__(self, position: Position = (0, 0)) -> None:
        self.cell: Position = position          # discrete grid cell
        self.x: float = float(position[0])      # smooth drawing position
        self.y: float = float(position[1])
        self.path: List[Position] = []
        self.index: int = 0                     # index of the cell we came from
        self.progress: float = 0.0              # 0..1 between path[i], path[i+1]
        self.moving: bool = False
        self.carrying: bool = False
        self.heading: float = 0.0               # radians, for the sprite
        self.target_heading: float = 0.0
        self.direction_name: str = "IDLE"
        self.trail: List[Tuple[float, float, float]] = []   # (x, y, life)
        self.bob: float = 0.0                   # idle hover animation

    # ------------------------------------------------------------------
    def place(self, position: Position) -> None:
        """Teleport the forklift (only used when a new level is loaded)."""
        self.cell = position
        self.x, self.y = float(position[0]), float(position[1])
        self.path = []
        self.index = 0
        self.progress = 0.0
        self.moving = False
        self.carrying = False
        self.heading = 0.0
        self.target_heading = 0.0
        self.direction_name = "IDLE"
        self.trail.clear()

    # ------------------------------------------------------------------
    def follow(self, path: List[Position]) -> None:
        """Begin driving along an A* path (list of adjacent cells)."""
        if not path or len(path) < 2:
            self.path = list(path)
            self.index = 0
            self.progress = 0.0
            self.moving = False
            return
        self.path = list(path)
        self.index = 0
        self.progress = 0.0
        self.moving = True
        self.cell = path[0]
        self.x, self.y = float(path[0][0]), float(path[0][1])
        self._aim(path[0], path[1])
        self.heading = self.target_heading

    # ------------------------------------------------------------------
    def _aim(self, a: Position, b: Position) -> None:
        dx, dy = b[0] - a[0], b[1] - a[1]
        self.direction_name = DIRECTION_NAMES.get((dx, dy), self.direction_name)
        self.target_heading = math.atan2(dy, dx)

    # ------------------------------------------------------------------
    def update(self, dt: float, speed_multiplier: float = 1.0) -> bool:
        """
        Advance the animation.  Returns ``True`` on the frame the forklift
        arrives at the end of its path.
        """
        self.bob += dt * 3.0

        # decay the neon trail
        for i in range(len(self.trail) - 1, -1, -1):
            x, y, life = self.trail[i]
            life -= dt * 1.6
            if life <= 0:
                self.trail.pop(i)
            else:
                self.trail[i] = (x, y, life)

        if not self.moving or len(self.path) < 2:
            return False

        step = FORKLIFT_SPEED * max(0.1, speed_multiplier) * dt
        arrived = False

        while step > 0 and self.moving:
            a = self.path[self.index]
            b = self.path[self.index + 1]
            remaining = 1.0 - self.progress

            if step < remaining:
                self.progress += step
                step = 0.0
            else:
                step -= remaining
                self.progress = 0.0
                self.index += 1
                self.cell = b
                self.trail.append((float(b[0]), float(b[1]), 1.0))
                if self.index >= len(self.path) - 1:
                    self.moving = False
                    arrived = True
                    a, b = b, b
                else:
                    a = self.path[self.index]
                    b = self.path[self.index + 1]
                    self._aim(a, b)

            self.x = a[0] + (b[0] - a[0]) * self.progress
            self.y = a[1] + (b[1] - a[1]) * self.progress

        # smoothly rotate towards the travel direction
        diff = (self.target_heading - self.heading + math.pi) % (2 * math.pi) - math.pi
        self.heading += diff * min(1.0, dt * 12.0)
        return arrived

    # ------------------------------------------------------------------
    def pick_up(self) -> None:
        """Actuator: acquire the package."""
        self.carrying = True

    def deliver(self) -> None:
        """Actuator: release the package at the loading bay."""
        self.carrying = False

    @property
    def position(self) -> Position:
        return self.cell

    def __repr__(self) -> str:
        return (f"<Forklift cell={self.cell} carrying={self.carrying} "
                f"moving={self.moving}>")
