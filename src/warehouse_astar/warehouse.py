"""
warehouse.py
============
The environment the AI agent perceives and acts in.

The warehouse is a 2-D grid of cells.  Coordinates are ``(x, y)`` where
``x`` is the column and ``y`` is the row, so ``grid[y][x]``.

    FLOOR (0) = walkable floor
    SHELF (1) = static shelf obstacle -- the forklift can NEVER pass through
"""

from __future__ import annotations

from typing import Iterator, List, Optional, Tuple

Position = Tuple[int, int]

FLOOR = 0
SHELF = 1

# 4-directional movement only (no diagonals): UP, RIGHT, DOWN, LEFT
DIRECTIONS: Tuple[Position, ...] = ((0, -1), (1, 0), (0, 1), (-1, 0))
DIRECTION_NAMES = {(0, -1): "UP", (1, 0): "RIGHT", (0, 1): "DOWN", (-1, 0): "LEFT"}


class Warehouse:
    """A grid warehouse holding shelves, the forklift start, package and bay."""

    def __init__(self, width: int, height: int) -> None:
        if width < 5 or height < 5:
            raise ValueError("Warehouse must be at least 5 x 5")
        self.width = width
        self.height = height
        self.grid: List[List[int]] = [[FLOOR] * width for _ in range(height)]

        self.start: Optional[Position] = None      # forklift start  (S)
        self.package: Optional[Position] = None    # package         (P)
        self.goal: Optional[Position] = None       # loading bay     (G)

    # ------------------------------------------------------------------
    #  QUERIES  (the agent's "sensors")
    # ------------------------------------------------------------------
    def in_bounds(self, pos: Position) -> bool:
        x, y = pos
        return 0 <= x < self.width and 0 <= y < self.height

    def is_shelf(self, pos: Position) -> bool:
        x, y = pos
        return self.in_bounds(pos) and self.grid[y][x] == SHELF

    def is_walkable(self, pos: Position) -> bool:
        """True when the cell exists and is not a shelf obstacle."""
        x, y = pos
        return self.in_bounds(pos) and self.grid[y][x] == FLOOR

    def neighbours(self, pos: Position) -> Iterator[Position]:
        """
        STEP 6 of A*: the possible successor states of ``pos``.

        Only UP / DOWN / LEFT / RIGHT are produced, and shelves are skipped,
        which is exactly why Manhattan Distance is an admissible heuristic.
        """
        x, y = pos
        for dx, dy in DIRECTIONS:
            npos = (x + dx, y + dy)
            if self.is_walkable(npos):
                yield npos

    # ------------------------------------------------------------------
    #  MUTATION
    # ------------------------------------------------------------------
    def set_cell(self, pos: Position, value: int) -> None:
        if self.in_bounds(pos):
            self.grid[pos[1]][pos[0]] = value

    def clear(self) -> None:
        self.grid = [[FLOOR] * self.width for _ in range(self.height)]

    def free_cells(self) -> List[Position]:
        return [(x, y)
                for y in range(self.height)
                for x in range(self.width)
                if self.grid[y][x] == FLOOR]

    def shelf_count(self) -> int:
        return sum(row.count(SHELF) for row in self.grid)

    def density(self) -> float:
        return self.shelf_count() / float(self.width * self.height)

    # ------------------------------------------------------------------
    def is_valid_mission(self) -> bool:
        """Basic sanity check of the three mission positions."""
        pts = [self.start, self.package, self.goal]
        if any(p is None for p in pts):
            return False
        if len(set(pts)) != 3:
            return False
        return all(self.is_walkable(p) for p in pts)

    # ------------------------------------------------------------------
    def to_ascii(self) -> str:
        """Text rendering, handy for testing and for the README."""
        rows = []
        for y in range(self.height):
            row = []
            for x in range(self.width):
                pos = (x, y)
                if pos == self.start:
                    row.append("S")
                elif pos == self.package:
                    row.append("P")
                elif pos == self.goal:
                    row.append("G")
                elif self.grid[y][x] == SHELF:
                    row.append("#")
                else:
                    row.append(".")
            rows.append(" ".join(row))
        return "\n".join(rows)

    def __repr__(self) -> str:
        return (f"<Warehouse {self.width}x{self.height} shelves={self.shelf_count()} "
                f"S={self.start} P={self.package} G={self.goal}>")
