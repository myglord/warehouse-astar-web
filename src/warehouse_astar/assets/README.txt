assets/
=======
This folder is intentionally light.

Every visual in the simulation -- the neon grid, the glowing shelves, the
forklift, the loading-bay chevrons, the particles and the HUD -- is drawn
procedurally with pygame's drawing primitives at run time.  That keeps the
project dependency-free, guarantees it runs on any machine with no missing
image files, and means nothing can break during a live demonstration.

Drop .png sprites here if you later want to replace the vector forklift.
