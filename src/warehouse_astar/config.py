"""
config.py
=========
Central configuration for the Autonomous Warehouse Logistics AI.

Everything that controls layout, colour and tuning lives here so the
simulation can be re-skinned or re-sized without touching the algorithm.
"""

# ----------------------------------------------------------------------
#  WINDOW
# ----------------------------------------------------------------------
WINDOW_W = 1500
WINDOW_H = 920
WINDOW_TITLE = "AUTONOMOUS WAREHOUSE AI // A* COMMAND CENTER"
FPS = 60

# ----------------------------------------------------------------------
#  WAREHOUSE
# ----------------------------------------------------------------------
GRID_SIZES = [15, 20, 25]          # selectable warehouse dimensions
DEFAULT_GRID_SIZE = 20             # default = 20 x 20 (looks best)
MOVE_COST = 1                      # uniform cost per 4-directional step

# Obstacle generation
BASE_OBSTACLE_DENSITY = 0.22       # ~22% of the floor is shelving
MAX_OBSTACLE_DENSITY = 0.30
MAX_GENERATION_ATTEMPTS = 300

# ----------------------------------------------------------------------
#  SIMULATION SPEED
# ----------------------------------------------------------------------
SPEED_OPTIONS = [1, 2, 4]
SEARCH_STEPS_PER_FRAME = 2         # A* expansions drawn per frame at 1x
FORKLIFT_SPEED = 4.0               # cells per second at 1x

# ----------------------------------------------------------------------
#  COLOURS  (cyberpunk / neon palette)
# ----------------------------------------------------------------------
BG            = (6, 8, 16)
BG_DEEP       = (3, 4, 10)
PANEL         = (11, 15, 27)
PANEL_LIGHT   = (17, 23, 39)
PANEL_EDGE    = (30, 42, 68)
GRID_LINE     = (23, 32, 52)

NEON_CYAN     = (0, 229, 255)
NEON_BLUE     = (64, 128, 255)
NEON_PURPLE   = (168, 85, 247)
NEON_GREEN    = (57, 255, 159)
NEON_ORANGE   = (255, 146, 41)
NEON_YELLOW   = (255, 214, 64)
NEON_PINK     = (255, 64, 140)
NEON_RED      = (255, 74, 92)

WHITE         = (238, 246, 255)
TEXT          = (152, 172, 202)
TEXT_DIM      = (86, 102, 132)
TEXT_BRIGHT   = (215, 232, 255)

# Search-state colours (see README / legend)
C_FLOOR       = (13, 18, 30)
C_SHELF       = NEON_PINK
C_OPEN_SET    = NEON_YELLOW
C_EXPANDED    = NEON_PURPLE
C_CURRENT     = WHITE
C_PATH        = NEON_GREEN
C_START       = NEON_CYAN
C_PACKAGE     = NEON_ORANGE
C_GOAL        = NEON_GREEN

# ----------------------------------------------------------------------
#  LAYOUT  (x, y, w, h)
# ----------------------------------------------------------------------
PAD = 12

HEADER_RECT   = (0, 0, WINDOW_W, 58)
CONTROL_RECT  = (PAD, 64, WINDOW_W - 2 * PAD, 46)

GRID_RECT     = (PAD, 118, 668, 668)
MISSION_RECT  = (PAD, 792, 668, 116)

MID_X, MID_W  = 692, 396
STATUS_RECT   = (MID_X, 118, MID_W, 214)
HEURISTIC_RECT= (MID_X, 340, MID_W, 568)

RIGHT_X, RIGHT_W = 1100, WINDOW_W - 1100 - PAD
PERF_RECT     = (RIGHT_X, 118, RIGHT_W, 214)
LOG_RECT      = (RIGHT_X, 340, RIGHT_W, 568)

# ----------------------------------------------------------------------
#  GAMIFICATION
# ----------------------------------------------------------------------
XP_PER_DELIVERY      = 500
SCORE_DELIVERY_BASE  = 1000
SCORE_PATH_BONUS     = 600         # minus 10 per unit of path cost
SCORE_EXPANDED_BONUS = 800         # minus 4 per expanded node
SCORE_TIME_BONUS     = 300         # minus 20 per millisecond of search

# ----------------------------------------------------------------------
#  UI
# ----------------------------------------------------------------------
MAX_LOG_LINES = 200
MAX_TABLE_ROWS = 15
FONT_CANDIDATES = "Menlo,Monaco,Consolas,DejaVu Sans Mono,Courier New,monospace"
