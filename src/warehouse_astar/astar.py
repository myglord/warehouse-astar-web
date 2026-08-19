"""
astar.py
========
A* (A-Star) INFORMED SEARCH  --  the AI core of this project.

    f(n) = g(n) + h(n)

        g(n) = actual cost of the cheapest path found so far from START to n
        h(n) = ESTIMATED cost from n to the GOAL  (Manhattan Distance)
        f(n) = estimated total cost of the cheapest solution through n

Heuristic
---------
    h(n) = |x1 - x2| + |y1 - y2|

Manhattan Distance is used because the forklift may only move UP / DOWN /
LEFT / RIGHT (no diagonals) with a uniform cost of 1 per cell.  Under those
movement rules Manhattan Distance never over-estimates the true remaining
cost, so the heuristic is ADMISSIBLE (and consistent) and A* is therefore
guaranteed to return an OPTIMAL (minimum-cost) path.

This module is deliberately written WITHOUT any path-finding library.
It has NO dependency on pygame or on the user interface, which means it can
be imported, tested and explained entirely on its own:

    >>> from astar import AStar
    >>> path, metrics, explored = AStar(warehouse).search(start, goal)

The exact same algorithm can be run one expansion at a time through
``step_search()`` so the interface can animate the search live.
"""

from __future__ import annotations

import heapq
import itertools
import math
import time
from typing import Dict, Generator, Iterable, List, Optional, Sequence, Set, Tuple

from config import MOVE_COST

Position = Tuple[int, int]          # (x, y) == (column, row)


# ======================================================================
#  STEP 8 -- THE HEURISTIC FUNCTION
# ======================================================================
def manhattan_distance(a: Position, b: Position) -> int:
    """h(n) = |x1 - x2| + |y1 - y2|   (Manhattan / taxicab distance)."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


# ======================================================================
#  THE SEARCH NODE
# ======================================================================
class Node:
    """
    A single state in the search tree.

        position : the (x, y) cell this node represents
        parent   : the node we arrived from (used to reconstruct the path)
        g        : cost from START to this node
        h        : Manhattan estimate from this node to the GOAL
        f        : g + h
    """

    __slots__ = ("position", "parent", "g", "h", "f")

    def __init__(self, position: Position, parent: "Optional[Node]" = None,
                 g: float = 0.0, h: float = 0.0) -> None:
        self.position = position
        self.parent = parent
        self.g = g                      # STEP 7 : cost so far
        self.h = h                      # STEP 8 : heuristic estimate
        self.f = g + h                  # STEP 9 : f(n) = g(n) + h(n)

    # Allows nodes to be compared inside the priority queue.
    def __lt__(self, other: "Node") -> bool:
        return self.f < other.f

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Node) and self.position == other.position

    def __hash__(self) -> int:
        return hash(self.position)

    def __repr__(self) -> str:
        return f"Node{self.position} g={self.g:g} h={self.h:g} f={self.f:g}"


# ======================================================================
#  RESULT CONTAINERS
# ======================================================================
class SearchMetrics:
    """Real measurements taken from the running algorithm (never faked)."""

    __slots__ = ("found", "path_cost", "path_length", "nodes_expanded",
                 "nodes_generated", "search_time_ms", "max_frontier",
                 "start", "goal")

    def __init__(self) -> None:
        self.found = False
        self.path_cost = 0              # STEP 14 : total cost of the path
        self.path_length = 0            # number of cells including start
        self.nodes_expanded = 0         # STEP 15 : nodes removed from OPEN
        self.nodes_generated = 0        # nodes ever pushed into OPEN
        self.search_time_ms = 0.0
        self.max_frontier = 0
        self.start: Optional[Position] = None
        self.goal: Optional[Position] = None

    def as_dict(self) -> dict:
        return {s: getattr(self, s) for s in self.__slots__}

    def __repr__(self) -> str:
        return (f"<SearchMetrics found={self.found} cost={self.path_cost} "
                f"expanded={self.nodes_expanded} generated={self.nodes_generated} "
                f"time={self.search_time_ms:.3f}ms>")


class SearchStep:
    """One snapshot of the algorithm, produced by ``step_search()``."""

    __slots__ = ("current", "neighbours", "expanded", "generated",
                 "done", "found", "path", "message")

    def __init__(self, current, neighbours, expanded, generated,
                 done=False, found=False, path=None, message="") -> None:
        self.current = current          # the node A* just selected (lowest f)
        self.neighbours = neighbours    # [(pos, g, h, f, accepted), ...]
        self.expanded = expanded
        self.generated = generated
        self.done = done
        self.found = found
        self.path = path or []
        self.message = message


class NodeRecord:
    """A row of the live A* HEURISTIC ANALYSIS table."""

    __slots__ = ("position", "g", "h", "f", "status", "order")

    def __init__(self, position, g, h, f, status, order):
        self.position = position
        self.g = g
        self.h = h
        self.f = f
        self.status = status            # "Open" | "Expanded" | "Current" | "Path"
        self.order = order


# ======================================================================
#  THE A* SEARCH ALGORITHM
# ======================================================================
class AStar:
    """
    A* search over a 4-connected grid warehouse.

    ``warehouse`` only has to provide:
        .in_bounds(pos)  -> bool
        .is_walkable(pos)-> bool
        .neighbours(pos) -> iterable of positions (4-directional)
    which keeps the algorithm completely independent of the UI.
    """

    def __init__(self, warehouse) -> None:
        self.warehouse = warehouse
        self.reset()

    # ------------------------------------------------------------------
    def reset(self) -> None:
        """Clear all live search state (used by the visualiser)."""
        self.open_positions: Set[Position] = set()   # frontier  (yellow)
        self.closed_positions: Set[Position] = set() # expanded  (purple)
        self.records: Dict[Position, NodeRecord] = {}
        self.current: Optional[Position] = None
        self.path: List[Position] = []
        self.metrics = SearchMetrics()
        self._elapsed = 0.0

    # ------------------------------------------------------------------
    #  STEP 12 -- PATH RECONSTRUCTION
    # ------------------------------------------------------------------
    @staticmethod
    def reconstruct_path(node: Node) -> List[Position]:
        """Walk the parent pointers back from the goal to the start."""
        path: List[Position] = []
        while node is not None:
            path.append(node.position)
            node = node.parent
        path.reverse()
        return path

    # ------------------------------------------------------------------
    #  THE ALGORITHM ITSELF (as a generator, so it can be animated)
    # ------------------------------------------------------------------
    def step_search(self, start: Position,
                    goal: Position) -> Generator[SearchStep, None, None]:
        """
        Run A* one expansion at a time.

        Yields a :class:`SearchStep` after every node expansion so the user
        interface can draw the OPEN set, the CLOSED set and the current node.
        The final result is stored in ``self.path`` / ``self.metrics``.
        """
        self.reset()
        self.metrics.start = start
        self.metrics.goal = goal

        # --- STEP 2/3/4/5 : validate the states we were given -----------
        if not self.warehouse.in_bounds(start) or not self.warehouse.is_walkable(start):
            self.metrics.found = False
            yield SearchStep(None, [], 0, 0, done=True, found=False,
                             message="INVALID START POSITION")
            return
        if not self.warehouse.in_bounds(goal) or not self.warehouse.is_walkable(goal):
            self.metrics.found = False
            yield SearchStep(None, [], 0, 0, done=True, found=False,
                             message="INVALID GOAL POSITION")
            return

        tie_breaker = itertools.count()          # keeps the heap stable

        # --- Initialise the OPEN set (priority queue ordered by f) ------
        start_node = Node(start, None, 0.0, manhattan_distance(start, goal))
        open_heap: List[Tuple[float, float, int, Node]] = []
        heapq.heappush(open_heap,
                       (start_node.f, start_node.h, next(tie_breaker), start_node))

        self.open_positions = {start}
        self.closed_positions = set()
        best_g: Dict[Position, float] = {start: 0.0}

        order = itertools.count()
        self.records[start] = NodeRecord(start, 0, int(start_node.h),
                                         int(start_node.f), "Open", next(order))

        expanded = 0
        generated = 1

        # ================= MAIN SEARCH LOOP (STEP 11) ==================
        while open_heap:
            tick = time.perf_counter()

            # --- STEP 10 : SELECT THE NODE WITH THE LOWEST f(n) --------
            _f, _h, _c, node = heapq.heappop(open_heap)

            # Skip "stale" heap entries (a cheaper route to this cell was
            # found after this entry was pushed).
            if node.position in self.closed_positions:
                self._elapsed += time.perf_counter() - tick
                continue
            if node.g > best_g.get(node.position, math.inf):
                self._elapsed += time.perf_counter() - tick
                continue

            self.open_positions.discard(node.position)
            self.current = node.position

            # --- GOAL TEST --------------------------------------------
            if node.position == goal:
                path = self.reconstruct_path(node)          # STEP 12
                self.path = path
                self.closed_positions.add(node.position)
                expanded += 1

                self.metrics.found = True
                self.metrics.path_cost = int(round(node.g))  # STEP 14
                self.metrics.path_length = len(path)
                self.metrics.nodes_expanded = expanded       # STEP 15
                self.metrics.nodes_generated = generated
                self.metrics.max_frontier = max(self.metrics.max_frontier,
                                                len(self.open_positions))
                self._elapsed += time.perf_counter() - tick
                self.metrics.search_time_ms = self._elapsed * 1000.0

                for p in path:                               # mark the route
                    rec = self.records.get(p)
                    if rec:
                        rec.status = "Path"

                yield SearchStep(node.position, [], expanded, generated,
                                 done=True, found=True, path=path,
                                 message="OPTIMAL PATH FOUND")
                return

            # --- Move the node into the CLOSED set --------------------
            self.closed_positions.add(node.position)
            expanded += 1
            rec = self.records.get(node.position)
            if rec:
                rec.status = "Expanded"
                rec.order = next(order)

            # --- STEP 6 : GENERATE THE NEIGHBOURING STATES ------------
            neighbour_info = []
            for npos in self.warehouse.neighbours(node.position):
                if npos in self.closed_positions:
                    continue

                # STEP 7 : g(n) = cost from start (1 per 4-directional move)
                tentative_g = node.g + MOVE_COST

                if tentative_g < best_g.get(npos, math.inf):
                    # STEP 8 : h(n) = Manhattan Distance to the goal
                    h = manhattan_distance(npos, goal)
                    # STEP 9 : f(n) = g(n) + h(n)   (inside Node.__init__)
                    child = Node(npos, node, tentative_g, h)

                    best_g[npos] = tentative_g
                    heapq.heappush(open_heap,
                                   (child.f, child.h, next(tie_breaker), child))
                    self.open_positions.add(npos)
                    generated += 1

                    self.records[npos] = NodeRecord(npos, int(tentative_g), h,
                                                    int(child.f), "Open",
                                                    next(order))
                    neighbour_info.append((npos, int(tentative_g), h,
                                           int(child.f), True))
                else:
                    old = best_g.get(npos, math.inf)
                    h = manhattan_distance(npos, goal)
                    neighbour_info.append((npos, int(tentative_g), h,
                                           int(tentative_g + h), False))

            self.metrics.max_frontier = max(self.metrics.max_frontier,
                                            len(self.open_positions))
            self.metrics.nodes_expanded = expanded
            self.metrics.nodes_generated = generated
            self._elapsed += time.perf_counter() - tick
            self.metrics.search_time_ms = self._elapsed * 1000.0

            yield SearchStep(node.position, neighbour_info, expanded, generated)

        # ================= OPEN SET EMPTY -> NO SOLUTION ===============
        self.metrics.found = False
        self.metrics.nodes_expanded = expanded
        self.metrics.nodes_generated = generated
        self.metrics.search_time_ms = self._elapsed * 1000.0
        self.current = None
        yield SearchStep(None, [], expanded, generated, done=True, found=False,
                         message="NO PATH FOUND")

    # ------------------------------------------------------------------
    #  BLOCKING (NON-ANIMATED) ENTRY POINT
    # ------------------------------------------------------------------
    def search(self, start: Position, goal: Position):
        """
        Run the *same* algorithm to completion immediately.

        Returns ``(path, metrics, explored)`` where

            path     : list of positions from start to goal (empty if none)
            metrics  : :class:`SearchMetrics` with real measurements
            explored : set of positions that were expanded (CLOSED set)
        """
        for _step in self.step_search(start, goal):
            pass
        return list(self.path), self.metrics, set(self.closed_positions)

    # ------------------------------------------------------------------
    def is_reachable(self, start: Position, goal: Position) -> bool:
        """Convenience helper used by the map generator (solvability check)."""
        path, metrics, _ = self.search(start, goal)
        return metrics.found and bool(path)

    # ------------------------------------------------------------------
    #  TABLE DATA FOR THE UI
    # ------------------------------------------------------------------
    def table_rows(self, limit: int) -> List[NodeRecord]:
        """
        Rows for the live "A* HEURISTIC ANALYSIS" panel.

        Ordering: the CURRENT node first, then the most promising OPEN nodes
        (lowest f first), then the most recently EXPANDED nodes.  Every value
        shown is taken straight out of the running algorithm.
        """
        rows: List[NodeRecord] = []
        seen: Set[Position] = set()

        if self.current is not None and self.current in self.records:
            cur = self.records[self.current]
            rows.append(NodeRecord(cur.position, cur.g, cur.h, cur.f,
                                   "Current", cur.order))
            seen.add(cur.position)

        open_rows = [r for r in self.records.values()
                     if r.position in self.open_positions and r.position not in seen]
        open_rows.sort(key=lambda r: (r.f, r.h))
        for r in open_rows:
            if len(rows) >= limit:
                return rows
            rows.append(r)
            seen.add(r.position)

        closed_rows = [r for r in self.records.values()
                       if r.position in self.closed_positions and r.position not in seen]
        closed_rows.sort(key=lambda r: -r.order)
        for r in closed_rows:
            if len(rows) >= limit:
                break
            rows.append(r)
            seen.add(r.position)

        return rows
