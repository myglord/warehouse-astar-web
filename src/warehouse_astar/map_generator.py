"""
map_generator.py
================
Procedural warehouse generator for the "GENERATE NEW LEVEL" button.

Every level produces a genuinely different environment:
    * new shelf (obstacle) layout
    * new forklift start position
    * new package position
    * new loading-bay position

SOLVABILITY GUARANTEE
---------------------
A level is only ever returned once A* itself has proven that

    1. the forklift can reach the package, and
    2. the package can reach the loading bay.

If either search fails the map is thrown away and regenerated, so an
impossible level can never appear during a live demonstration.
"""

from __future__ import annotations

import random
from typing import List, Optional, Tuple

from astar import AStar
from config import (BASE_OBSTACLE_DENSITY, MAX_GENERATION_ATTEMPTS,
                    MAX_OBSTACLE_DENSITY)
from warehouse import SHELF, Warehouse

Position = Tuple[int, int]


class MapGenerator:
    """Builds random but always-solvable warehouses."""

    def __init__(self, seed: Optional[int] = None) -> None:
        self.rng = random.Random(seed)
        self.attempts_used = 0

    # ------------------------------------------------------------------
    def generate(self, width: int, height: int, level: int = 1):
        """
        Return ``(warehouse, plan)`` where ``plan`` is a dict holding the two
        A* solutions that were used to prove the level is solvable::

            plan = {
                "path_to_package": [...],  "metrics_to_package": SearchMetrics,
                "path_to_goal":    [...],  "metrics_to_goal":    SearchMetrics,
            }
        """
        # Difficulty rises slowly with the level but is always capped so the
        # warehouse never becomes a maze that ruins the demo.
        density = min(MAX_OBSTACLE_DENSITY,
                      BASE_OBSTACLE_DENSITY + 0.004 * (level - 1))

        self.attempts_used = 0
        for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
            self.attempts_used = attempt

            # Relax the difficulty if we are struggling (guarantees termination)
            relax = 0.0
            if attempt > 40:
                relax = 0.06
            if attempt > 120:
                relax = 0.14
            current_density = max(0.06, density - relax)

            warehouse = self._build_layout(width, height, current_density)
            if not self._place_mission_points(warehouse):
                continue

            plan = self._validate(warehouse)
            if plan is not None:
                return warehouse, plan

        # Absolute fallback: an empty warehouse is always solvable.
        return self._fallback(width, height)

    # ------------------------------------------------------------------
    #  LAYOUT
    # ------------------------------------------------------------------
    def _build_layout(self, width: int, height: int, density: float) -> Warehouse:
        """Shelf racks (like a real warehouse) plus a little random clutter."""
        warehouse = Warehouse(width, height)
        target = int(width * height * density)
        placed = 0
        guard = 0

        while placed < target and guard < target * 40:
            guard += 1
            horizontal = self.rng.random() < 0.5
            length = self.rng.randint(2, max(3, min(6, (width if horizontal else height) // 3)))
            x = self.rng.randrange(0, width)
            y = self.rng.randrange(0, height)

            for i in range(length):
                pos = (x + i, y) if horizontal else (x, y + i)
                if not warehouse.in_bounds(pos):
                    break
                # Keep at least one open aisle around the outer border so the
                # generator does not seal cells into unreachable pockets.
                if pos[0] in (0, width - 1) and pos[1] in (0, height - 1):
                    continue
                if warehouse.grid[pos[1]][pos[0]] == SHELF:
                    continue
                warehouse.set_cell(pos, SHELF)
                placed += 1
                if placed >= target:
                    break

        return warehouse

    # ------------------------------------------------------------------
    def _place_mission_points(self, warehouse: Warehouse) -> bool:
        """Randomly place S, package and G with a sensible minimum spread."""
        free = warehouse.free_cells()
        if len(free) < 3:
            return False

        min_gap = max(3, (warehouse.width + warehouse.height) // 6)

        for _ in range(200):
            start, package, goal = self.rng.sample(free, 3)
            if self._manhattan(start, package) < min_gap:
                continue
            if self._manhattan(package, goal) < min_gap:
                continue
            warehouse.start = start
            warehouse.package = package
            warehouse.goal = goal
            return True

        # Fall back to any three distinct cells rather than failing outright.
        start, package, goal = self.rng.sample(free, 3)
        warehouse.start, warehouse.package, warehouse.goal = start, package, goal
        return True

    # ------------------------------------------------------------------
    #  SOLVABILITY CHECK  (uses the real A* implementation)
    # ------------------------------------------------------------------
    def _validate(self, warehouse: Warehouse) -> Optional[dict]:
        if not warehouse.is_valid_mission():
            return None

        astar = AStar(warehouse)

        path1, metrics1, _ = astar.search(warehouse.start, warehouse.package)
        if not metrics1.found:
            return None                      # package unreachable -> regenerate

        path2, metrics2, _ = astar.search(warehouse.package, warehouse.goal)
        if not metrics2.found:
            return None                      # loading bay unreachable -> regenerate

        # A level with a trivially short route is boring; ask for another one.
        if metrics1.path_cost + metrics2.path_cost < 6:
            return None

        return {
            "path_to_package": path1,
            "metrics_to_package": metrics1.as_dict(),
            "path_to_goal": path2,
            "metrics_to_goal": metrics2.as_dict(),
        }

    # ------------------------------------------------------------------
    def _fallback(self, width: int, height: int):
        """Guaranteed-safe empty warehouse (should essentially never be used)."""
        warehouse = Warehouse(width, height)
        warehouse.start = (0, 0)
        warehouse.package = (width // 2, height // 2)
        warehouse.goal = (width - 1, height - 1)
        astar = AStar(warehouse)
        path1, m1, _ = astar.search(warehouse.start, warehouse.package)
        path2, m2, _ = astar.search(warehouse.package, warehouse.goal)
        return warehouse, {
            "path_to_package": path1, "metrics_to_package": m1.as_dict(),
            "path_to_goal": path2, "metrics_to_goal": m2.as_dict(),
        }

    # ------------------------------------------------------------------
    @staticmethod
    def _manhattan(a: Position, b: Position) -> int:
        return abs(a[0] - b[0]) + abs(a[1] - b[1])
