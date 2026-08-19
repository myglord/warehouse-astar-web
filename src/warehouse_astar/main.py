"""
main.py
=======
AUTONOMOUS WAREHOUSE AI  //  A* COMMAND CENTER

Entry point.  Owns the mission state machine and the pygame loop, and glues
together the four independent parts of the project:

    astar.py        the informed-search engine   (no pygame)
    warehouse.py    the environment              (no pygame)
    map_generator.py random, always-solvable levels
    forklift.py     the agent's actuators
    ui.py           the futuristic interface

Run with:   python main.py
"""

from __future__ import annotations

import asyncio
import math
import random
import sys
import traceback
from typing import List, Optional, Tuple

import pygame

import ui
from astar import AStar, manhattan_distance
from config import *          # noqa: F401,F403
from forklift import Forklift
from map_generator import MapGenerator
from warehouse import Warehouse

Position = Tuple[int, int]

# Mission states
IDLE = "IDLE"
SEARCHING = "SEARCHING"
MOVING = "MOVING"
PICKUP = "PICKUP"
DELIVERING = "DELIVERING"
COMPLETE = "COMPLETE"
FAILED = "FAILED"


class Mission:
    """Book-keeping for the two-phase delivery mission."""

    def __init__(self) -> None:
        self.phase = 0                 # 0 = not started, 1 = to package, 2 = to bay
        self.reset()

    def reset(self) -> None:
        self.phase = 0
        self.cost = [0, 0]
        self.expanded = [0, 0]
        self.generated = [0, 0]
        self.time_ms = [0.0, 0.0]


# ======================================================================
class Game:
    """The whole application state."""

    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption(WINDOW_TITLE)
        self.screen = pygame.display.set_mode((WINDOW_W, WINDOW_H))
        self.clock = pygame.time.Clock()

        self.fonts = ui.Fonts()
        self.backdrop = ui.build_backdrop(WINDOW_W, WINDOW_H)
        self.scanlines = ui.build_scanlines(WINDOW_W, WINDOW_H)
        self.buttons = ui.build_controls(self.fonts)
        self.grid_renderer = ui.GridRenderer()
        self.console = ui.Console()
        self.particles = ui.Particles()

        # --- simulation objects ----------------------------------------
        self.generator = MapGenerator()
        self.grid_size = DEFAULT_GRID_SIZE
        self.warehouse: Warehouse = Warehouse(self.grid_size, self.grid_size)
        self.astar = AStar(self.warehouse)
        self.forklift = Forklift()
        self.mission = Mission()

        # --- flags / gamification --------------------------------------
        self.running = True
        self.time = 0.0
        self.level = 0
        self.score = 0
        self.xp = 0
        self.speed = 1
        self.paused = False
        self.show_search = True
        self.show_table = True
        self.explain_mode = False
        self.demo_mode = False
        self.overlay: Optional[str] = None          # "peas" | "algo"

        self.state = IDLE
        self.hold = 0.0
        self.banner_text = ""
        self.banner_color = NEON_GREEN
        self.banner_timer = 0.0
        self.auto_next_timer = 0.0

        self.search_iter = None
        self.display_path: List[Position] = []
        self.package_taken = False
        self.delivered = False
        self.last_metrics = AStar(self.warehouse).metrics.as_dict()

        self.new_level()

    # ==================================================================
    #  LEVEL LIFECYCLE
    # ==================================================================
    def new_level(self) -> None:
        """Generate a genuinely new, guaranteed-solvable warehouse."""
        self.level += 1
        self.console.clear()
        self.console.log("AI", "Initializing warehouse...")

        try:
            warehouse, plan = self.generator.generate(self.grid_size,
                                                      self.grid_size, self.level)
        except Exception as exc:                     # never crash a demo
            self.console.log("WARN", f"Generation failed ({exc}); retrying simple map.")
            warehouse, plan = self.generator._fallback(self.grid_size, self.grid_size)

        self.warehouse = warehouse
        self.astar = AStar(self.warehouse)
        self.forklift.place(self.warehouse.start)
        self.mission.reset()
        self.particles.clear()

        self.state = IDLE
        self.search_iter = None
        self.display_path = []
        self.package_taken = False
        self.delivered = False
        self.hold = 0.0
        self.auto_next_timer = 0.0
        self.last_metrics = AStar(self.warehouse).metrics.as_dict()

        s, p, g = self.warehouse.start, self.warehouse.package, self.warehouse.goal
        self.console.log("AI", f"Level {self.level:02d} loaded "
                               f"({self.warehouse.width}x{self.warehouse.height}, "
                               f"{self.warehouse.shelf_count()} shelves, "
                               f"{self.generator.attempts_used} generation attempt(s)).")
        self.console.log("AI", f"Start position: ({s[0]},{s[1]})")
        self.console.log("AI", f"Package position: ({p[0]},{p[1]})")
        self.console.log("AI", f"Loading bay: ({g[0]},{g[1]})")
        self.console.log("AI", f"Solvability verified by A*: "
                               f"S->P cost {plan['metrics_to_package']['path_cost']}, "
                               f"P->G cost {plan['metrics_to_goal']['path_cost']}.")
        self.console.log("AI", f"h(start) = |{s[0]}-{p[0]}| + |{s[1]}-{p[1]}| = "
                               f"{manhattan_distance(s, p)}")
        self.console.log("SYSTEM", "Awaiting START MISSION command.")

        self.set_banner(f"LEVEL {self.level:02d} READY", NEON_CYAN)
        cx, cy = self.grid_renderer.to_pixels(s[0], s[1])
        self.particles.ring(cx, cy, NEON_CYAN)

    # ------------------------------------------------------------------
    def reset_level(self) -> None:
        """Restart the current level (safe at any point in the animation)."""
        self.astar.reset()
        self.forklift.place(self.warehouse.start)
        self.mission.reset()
        self.particles.clear()
        self.state = IDLE
        self.search_iter = None
        self.display_path = []
        self.package_taken = False
        self.delivered = False
        self.hold = 0.0
        self.auto_next_timer = 0.0
        self.last_metrics = AStar(self.warehouse).metrics.as_dict()
        self.console.log("SYSTEM", "Level reset. Agent returned to start position.")
        self.set_banner("LEVEL RESET", NEON_ORANGE)

    # ------------------------------------------------------------------
    def start_mission(self) -> None:
        if self.state in (SEARCHING, MOVING, PICKUP, DELIVERING):
            return
        if self.state == COMPLETE:
            self.reset_level()
        self.console.log("SYSTEM", "MISSION START :: DELIVER PACKAGE")
        self.begin_phase(1)

    # ------------------------------------------------------------------
    def begin_phase(self, phase: int) -> None:
        """Launch one animated A* search."""
        self.mission.phase = phase
        start = self.forklift.cell
        goal = self.warehouse.package if phase == 1 else self.warehouse.goal
        self.display_path = []

        label = "NAVIGATING TO PACKAGE" if phase == 1 else "DELIVERING TO LOADING BAY"
        self.console.log("AGENT", f"PHASE {phase}: {label}")
        self.console.log("A*", f"Searching... start ({start[0]},{start[1]}) -> "
                               f"goal ({goal[0]},{goal[1]})")
        h0 = manhattan_distance(start, goal)
        self.console.log("A*", f"Root node: g(n)=0  h(n)={h0}  f(n)={h0}")

        try:
            self.search_iter = self.astar.step_search(start, goal)
            self.state = SEARCHING
        except Exception as exc:
            self.console.log("WARN", f"Search could not start: {exc}")
            self.state = FAILED

    # ==================================================================
    #  UPDATE
    # ==================================================================
    def update(self, dt: float) -> None:
        self.time += dt
        self.particles.update(dt)
        if self.banner_timer > 0:
            self.banner_timer -= dt
            if self.banner_timer <= 0:
                self.banner_text = ""

        if self.paused:
            return

        if self.hold > 0:
            self.hold -= dt * self.speed
            return

        if self.state == SEARCHING:
            self._update_search()
        elif self.state in (MOVING,):
            self._update_movement(dt)
        elif self.state == COMPLETE and self.demo_mode:
            self.auto_next_timer += dt
            if self.auto_next_timer > 4.0:
                self.new_level()
                self.hold = 0.6
                self.start_mission()
        else:
            self.forklift.update(dt, self.speed)

    # ------------------------------------------------------------------
    def _update_search(self) -> None:
        """Advance the animated A* search by a few expansions."""
        steps = max(1, int(SEARCH_STEPS_PER_FRAME * self.speed))
        for _ in range(steps):
            try:
                step = next(self.search_iter)
            except StopIteration:
                self.search_iter = None
                self._search_finished(False)
                return
            except Exception as exc:
                self.console.log("WARN", f"Search error: {exc}")
                self.state = FAILED
                return

            if step.current and step.expanded % 8 == 1:
                rec = self.astar.records.get(step.current)
                if rec:
                    self.console.log("A*", f"Expanding node ({rec.position[0]},"
                                           f"{rec.position[1]})  g={rec.g} h={rec.h} "
                                           f"f={rec.f}")

            if step.done:
                self.search_iter = None
                self._search_finished(step.found, step.path, step.message)
                return

    # ------------------------------------------------------------------
    def _search_finished(self, found: bool, path=None, message: str = "") -> None:
        m = self.astar.metrics
        idx = self.mission.phase - 1

        if not found:
            self.console.log("WARN", message or "NO PATH FOUND")
            self.console.log("WARN", "The goal is unreachable from this state.")
            self.set_banner("NO PATH FOUND", NEON_RED)
            self.state = FAILED
            return

        self.last_metrics = m.as_dict()
        self.mission.cost[idx] = m.path_cost
        self.mission.expanded[idx] = m.nodes_expanded
        self.mission.generated[idx] = m.nodes_generated
        self.mission.time_ms[idx] = m.search_time_ms

        self.console.log("A*", "Optimal path found.")
        self.console.log("A*", f"Path cost: {m.path_cost}   "
                               f"Path length: {m.path_length} cells")
        self.console.log("A*", f"Nodes expanded: {m.nodes_expanded}   "
                               f"generated: {m.nodes_generated}")
        self.console.log("A*", f"Search time: {m.search_time_ms:.3f} ms")

        self.display_path = list(path or self.astar.path)
        self.forklift.follow(self.display_path)
        self.state = MOVING
        self.hold = 0.35

        if self.mission.phase == 1:
            self.console.log("AGENT", "Moving to package...")
        else:
            self.console.log("AGENT", "Transporting package to loading bay...")

    # ------------------------------------------------------------------
    def _update_movement(self, dt: float) -> None:
        arrived = self.forklift.update(dt, self.speed)
        if not arrived:
            return

        cx, cy = self.grid_renderer.to_pixels(self.forklift.x, self.forklift.y)

        if self.mission.phase == 1:
            # ---- package pickup ---------------------------------------
            self.forklift.pick_up()
            self.package_taken = True
            self.particles.burst(cx, cy, NEON_ORANGE, 30)
            self.particles.ring(cx, cy, NEON_ORANGE)
            self.console.log("AGENT", "Package acquired.")
            self.console.log("AGENT", "Replanning route to loading bay...")
            self.set_banner("PACKAGE COLLECTED", NEON_ORANGE)
            self.award_phase_score(1)
            self.hold = 0.5
            self.begin_phase(2)
        else:
            # ---- delivery ---------------------------------------------
            self.forklift.deliver()
            self.delivered = True
            self.particles.burst(cx, cy, NEON_GREEN, 40, speed=190)
            self.particles.ring(cx, cy, NEON_GREEN, 34, 150)
            self.console.log("AGENT", "Delivery successful.")
            self.console.log("SYSTEM", "MISSION COMPLETE")
            self.award_phase_score(2)
            self.award_delivery_bonus()
            self.state = COMPLETE
            self.set_banner(f"MISSION COMPLETE   +{XP_PER_DELIVERY} XP", NEON_GREEN, 6.0)

    # ==================================================================
    #  GAMIFICATION
    # ==================================================================
    def award_phase_score(self, phase: int) -> None:
        idx = phase - 1
        cost = self.mission.cost[idx]
        expanded = self.mission.expanded[idx]
        ms = self.mission.time_ms[idx]

        points = (SCORE_DELIVERY_BASE // 2
                  + max(0, SCORE_PATH_BONUS - cost * 10)
                  + max(0, SCORE_EXPANDED_BONUS - expanded * 4)
                  + max(0, SCORE_TIME_BONUS - int(ms * 20)))
        self.score += points
        self.console.log("GAME", f"Phase {phase} score +{points} "
                                 f"(cost {cost}, expanded {expanded}, "
                                 f"{ms:.2f} ms)")

    def award_delivery_bonus(self) -> None:
        self.xp += XP_PER_DELIVERY
        self.score += SCORE_DELIVERY_BASE
        self.console.log("GAME", f"Delivery bonus +{SCORE_DELIVERY_BASE} "
                                 f"and +{XP_PER_DELIVERY} XP.")
        self.console.log("GAME", f"TOTAL SCORE: {self.score:,}   XP: {self.xp:,}")
        self.console.log("SYSTEM", "Press GENERATE NEW LEVEL for the next mission.")

    def set_banner(self, txt: str, color, seconds: float = 3.0) -> None:
        self.banner_text = txt
        self.banner_color = color
        self.banner_timer = seconds

    # ==================================================================
    #  VIEW HELPERS  (read by ui.py)
    # ==================================================================
    @property
    def searching(self) -> bool:
        return self.state == SEARCHING

    @property
    def current_goal(self) -> Optional[Position]:
        if self.mission.phase == 2:
            return self.warehouse.goal
        return self.warehouse.package

    @property
    def table_rows(self):
        return self.astar.table_rows(MAX_TABLE_ROWS)

    @property
    def shown_metrics(self) -> dict:
        if self.state in (SEARCHING, MOVING) or self.astar.metrics.found:
            return self.astar.metrics.as_dict()
        return self.last_metrics

    @property
    def metrics_label(self) -> str:
        if self.mission.phase == 0:
            return "AWAITING START"
        return f"PHASE {self.mission.phase}"

    @property
    def total_cost(self) -> int:
        return self.mission.cost[0] + self.mission.cost[1]

    @property
    def total_expanded(self) -> int:
        return self.mission.expanded[0] + self.mission.expanded[1]

    @property
    def total_time_ms(self) -> float:
        return self.mission.time_ms[0] + self.mission.time_ms[1]

    @property
    def status_text(self) -> str:
        return {IDLE: "STANDBY", SEARCHING: "SEARCHING", MOVING: "EXECUTING",
                COMPLETE: "MISSION COMPLETE", FAILED: "NO PATH"}.get(self.state,
                                                                    self.state)

    @property
    def status_color(self):
        return {IDLE: NEON_YELLOW, SEARCHING: NEON_PURPLE, MOVING: NEON_CYAN,
                COMPLETE: NEON_GREEN, FAILED: NEON_RED}.get(self.state, TEXT)

    @property
    def phase_text(self) -> str:
        if self.mission.phase == 0:
            return "AWAITING ORDERS"
        if self.state == COMPLETE:
            return "DELIVERED"
        if self.mission.phase == 1:
            return "1 :: TO PACKAGE"
        return "2 :: TO LOADING BAY"

    @property
    def phase_color(self):
        if self.state == COMPLETE:
            return NEON_GREEN
        return NEON_ORANGE if self.mission.phase == 2 else NEON_CYAN

    # --- mission checklist --------------------------------------------
    @property
    def check_map(self) -> bool:
        return self.level > 0

    @property
    def check_path(self) -> bool:
        return bool(self.display_path)

    @property
    def check_package(self) -> bool:
        return self.package_taken

    @property
    def check_delivery(self) -> bool:
        return self.delivered

    # ------------------------------------------------------------------
    def explanation_lines(self):
        """Text for AI EXPLANATION MODE (why A* picked the current node)."""
        lines = []
        cur = self.astar.current
        rec = self.astar.records.get(cur) if cur else None

        if self.state == SEARCHING and rec:
            lines.append((f"Node ({rec.position[0]},{rec.position[1]}) selected.", WHITE))
            lines.append((f"g(n) = {rec.g}   (steps from start)", NEON_BLUE))
            lines.append((f"h(n) = {rec.h}   (Manhattan to goal)", NEON_CYAN))
            lines.append((f"f(n) = {rec.g} + {rec.h} = {rec.f}", NEON_GREEN))
            lines.append(("Lowest f(n) in the OPEN set, so A* expands", TEXT))
            lines.append(("it before any other candidate node.", TEXT))
        elif self.display_path:
            m = self.shown_metrics
            lines.append(("Search finished. The parent pointers were", TEXT))
            lines.append(("followed back to reconstruct the route.", TEXT))
            lines.append((f"Optimal cost g(goal) = {m['path_cost']}", NEON_GREEN))
            lines.append((f"Expanded {m['nodes_expanded']} of "
                          f"{m['nodes_generated']} generated nodes.", NEON_PURPLE))
            lines.append(("Admissible heuristic => optimal path.", NEON_YELLOW))
        else:
            lines.append(("Press START MISSION to watch A* expand", TEXT))
            lines.append(("the node with the lowest f(n) = g(n)+h(n).", TEXT))
        return lines

    # ==================================================================
    #  INPUT
    # ==================================================================
    def handle_click(self, pos) -> None:
        for b in self.buttons.values():
            if b.hit(pos):
                b.flash = 1.0
                self.activate(b.name)
                return

    def activate(self, name: str) -> None:
        if name == "start":
            self.start_mission()
        elif name == "new":
            self.new_level()
            if self.demo_mode:
                self.hold = 0.5
                self.start_mission()
        elif name == "pause":
            self.paused = not self.paused
            self.buttons["pause"].active = self.paused
            self.console.log("SYSTEM", "SIMULATION PAUSED" if self.paused
                             else "SIMULATION RESUMED")
        elif name == "reset":
            self.reset_level()
        elif name in ("speed1", "speed2", "speed4"):
            self.speed = {"speed1": 1, "speed2": 2, "speed4": 4}[name]
            for k in ("speed1", "speed2", "speed4"):
                self.buttons[k].active = (k == name)
            self.console.log("SYSTEM", f"Simulation speed set to {self.speed}x.")
        elif name == "show_search":
            self.show_search = not self.show_search
            self.buttons["show_search"].active = self.show_search
        elif name == "show_table":
            self.show_table = not self.show_table
            self.buttons["show_table"].active = self.show_table
        elif name == "explain":
            self.explain_mode = not self.explain_mode
            self.buttons["explain"].active = self.explain_mode
            self.console.log("SYSTEM", "AI EXPLANATION MODE "
                             + ("ENABLED" if self.explain_mode else "DISABLED"))
        elif name == "peas":
            self.toggle_overlay("peas")
        elif name == "algo":
            self.toggle_overlay("algo")
        elif name == "demo":
            self.demo_mode = not self.demo_mode
            self.buttons["demo"].active = self.demo_mode
            if self.demo_mode:
                self.show_search = self.show_table = self.explain_mode = True
                self.buttons["show_search"].active = True
                self.buttons["show_table"].active = True
                self.buttons["explain"].active = True
                self.console.log("SYSTEM", "DEMO MODE ON :: metrics enlarged, "
                                           "levels advance automatically.")
                if self.state == IDLE:
                    self.start_mission()
            else:
                self.console.log("SYSTEM", "DEMO MODE OFF")

    def toggle_overlay(self, name: str) -> None:
        self.overlay = None if self.overlay == name else name
        self.buttons["peas"].active = self.overlay == "peas"
        self.buttons["algo"].active = self.overlay == "algo"

    def handle_key(self, key) -> None:
        if key == pygame.K_ESCAPE:
            if self.overlay:
                self.toggle_overlay(self.overlay)
            return
        mapping = {pygame.K_SPACE: "start", pygame.K_n: "new", pygame.K_p: "pause",
                   pygame.K_r: "reset", pygame.K_1: "speed1", pygame.K_2: "speed2",
                   pygame.K_4: "speed4", pygame.K_s: "show_search",
                   pygame.K_h: "show_table", pygame.K_e: "explain",
                   pygame.K_i: "peas", pygame.K_a: "algo", pygame.K_d: "demo"}
        if key in mapping:
            self.buttons[mapping[key]].flash = 1.0
            self.activate(mapping[key])
        elif key == pygame.K_g:
            idx = (GRID_SIZES.index(self.grid_size) + 1) % len(GRID_SIZES) \
                if self.grid_size in GRID_SIZES else 0
            self.grid_size = GRID_SIZES[idx]
            self.console.log("SYSTEM", f"Warehouse size set to "
                                       f"{self.grid_size}x{self.grid_size}.")
            self.new_level()
        elif key == pygame.K_q:
            self.running = False

    # ==================================================================
    #  DRAW
    # ==================================================================
    def draw(self) -> None:
        self.screen.blit(self.backdrop, (0, 0))

        ui.draw_header(self.screen, self.fonts, self.level, self.score, self.xp,
                       self.status_text, self.status_color, self.time)
        ui.draw_control_bar(self.screen, self.fonts, self.buttons, self.time)
        self.grid_renderer.draw(self.screen, self.fonts, self)
        ui.draw_mission_panel(self.screen, self.fonts, self)
        ui.draw_status_panel(self.screen, self.fonts, self)
        ui.draw_heuristic_panel(self.screen, self.fonts, self)
        ui.draw_performance_panel(self.screen, self.fonts, self)
        ui.draw_log_panel(self.screen, self.fonts, self)

        self.screen.blit(self.scanlines, (0, 0))

        if self.overlay == "peas":
            ui.draw_overlay(self.screen, self.fonts, "PEAS MODEL // AI AGENT DESIGN",
                            ui.PEAS_TEXT, NEON_BLUE)
        elif self.overlay == "algo":
            ui.draw_overlay(self.screen, self.fonts, "A* SEARCH // ALGORITHM DETAIL",
                            ui.ALGO_TEXT, NEON_CYAN)

        pygame.display.flip()

    # ==================================================================
    #  MAIN LOOP
    # ==================================================================
    async def run(self) -> None:
        """
        Main loop.

        It is declared ``async`` and yields once per frame so the very same
        file also runs in a browser under pygbag (pygame -> WebAssembly).
        On the desktop ``asyncio.sleep(0)`` simply returns immediately, so
        behaviour and frame rate are identical.
        """
        while self.running:
            dt = min(0.05, self.clock.tick(FPS) / 1000.0)
            mouse = pygame.mouse.get_pos()
            for b in self.buttons.values():
                b.hover = b.rect.collidepoint(mouse)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self.overlay:
                        self.toggle_overlay(self.overlay)
                    else:
                        self.handle_click(event.pos)
                elif event.type == pygame.KEYDOWN:
                    self.handle_key(event.key)

            try:
                self.update(dt)
                self.draw()
            except Exception:                # a demo must never die
                traceback.print_exc()
                self.console.log("WARN", "Recovered from an internal error.")
                self.state = IDLE

            await asyncio.sleep(0)      # yield to the browser (no-op on desktop)

        pygame.quit()


# ======================================================================
async def main() -> int:
    try:
        await Game().run()
    except Exception:
        traceback.print_exc()
        pygame.quit()
        return 1
    return 0


if __name__ == "__main__":
    asyncio.run(main())
