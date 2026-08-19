# Autonomous Warehouse AI — Web Build

Playable WebAssembly build of the [Autonomous Warehouse Logistics AI](https://github.com/myglord/warehouse-astar) — an A\* search simulator with a Manhattan-distance heuristic, compiled to WASM with [pygbag](https://github.com/pygame-web/pygbag) and deployed on Vercel.

**Live:** https://warehouse-astar.vercel.app

## Structure

```
src/warehouse_astar/   the app's Python source (synced from the main repo)
public/                pygbag's built static output — what actually deploys
vercel.json            deploy config (static, outputDirectory = public)
```

## Rebuilding

```bash
cd src
python -m pygbag --build --ume_block 0 --width 1500 --height 920 warehouse_astar
rm -rf ../public && cp -r warehouse_astar/build/web ../public
```

`public/index.html` carries one manual patch on top of pygbag's default
template: the stock template letterboxes the SDL canvas into a **square**
CSS box no matter what resolution the app actually uses, which desyncs
mouse clicks from what's on screen (SDL reads click position from the
canvas's CSS bounding rect). A small injected script keeps the canvas at
this app's real 1500×920 aspect ratio — reapply it (see the `<script>`
block before `</body>`) after any rebuild that regenerates `index.html`
from scratch.

## Redeploy

```bash
vercel deploy --prod --yes
```
