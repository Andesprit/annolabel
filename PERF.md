# Speed

Measured on 2026-12-23 on an Apple M5 with Python 3.14. The Mac was busy with other work, so 0.5.1 and the new code ran in turns, command by command. Each number is the best of 2 to 7 runs, in seconds. The 24-photo labeling row ran once.

| Command | 0.5.1 | Now | Faster |
|---|---|---|---|
| `--version` | 0.26 | 0.07 | 3.6x |
| `task`, 12 megapixels | 2.05 | 0.66 | 3.1x |
| `submit`, 300 outlines of 60 points | 9.33 | 3.33 | 2.8x |
| `submit`, 3 outlines of 1,500 points | 19.62 | 0.95 | 21x |
| `render`, 300 outlines | 1.93 | 0.94 | 2.1x |
| `review`, 300 outlines | 7.92 | 4.90 | 1.6x |
| `export`, one 12-megapixel photo | 0.99 | 0.65 | 1.5x |
| `export`, 24 photos of 3 megapixels | 8.06 | 2.28 | 3.5x |
| Label 24 photos, all commands | 83.75 (48 commands) | 6.61 (2 commands) | 13x |

## Second round

Start of the round and end of the round, also in turns, best of 1 to 3 runs, in seconds. The Mac was less busy, so compare within a row, not with the table above.

| Command | Before | After | Faster |
|---|---|---|---|
| `review`, 300 outlines on 12 megapixels | 7.56 | 1.74 | 4.3x |
| `task`, 12 megapixels | 1.54 | 0.51 | 3.1x |
| `submit`, 300 outlines | 0.90 | 0.52 | 1.7x |
| `render`, 300 outlines | 0.80 | 0.42 | 1.9x |
| `export`, one 12-megapixel photo | 0.59 | 0.27 | 2.2x |
| `submit`, 200 small photos | 6.91 | 3.40 | 2.0x |
| `check`, 200 small photos | 3.42 | 1.08 | 3.2x |
| `page`, 200 small photos | 3.16 | 1.36 | 2.3x |
| `plate`, 200 small photos | 18.93 | 6.71 | 2.8x |

2,000 pictures in one folder, one run each on a busy Mac: `page` took 27 s and 0.5 GB of memory (59 s and 2.2 GB before), `plate` 73 s and 0.7 GB (559 s and 4.1 GB before). The page has 127 MB and opens in 0.6 s in Chrome, 0.7 s in Firefox and 3.7 s in WebKit.

## Third check

A fresh measurement on 2026-12-24, 0.5.1 and the new code in turns, middle of 3 runs, load 23 to 30. Labeling 24 photos of 3 megapixels took 52.0 s with 48 commands before, and 4.3 s with 2 commands now. This is only the time of the commands. The time of the agent and of the person is not in it.

## Why

- Imports load inside each command, so help and version do not load the image library.
- Image size and identity come from the file header. Pixels are decoded only when a command draws.
- The crossing check of an outline sweeps from left to right instead of comparing every pair of edges. A test compares both ways on 4,000 random shapes.
- Folders run on several threads. Pillow works outside the interpreter lock.
- PNG files are cut into strips, and every core compresses one. Pillow uses one core and tries five filters per row. The files have the same pixels and about the same size.
- Review pages, the overview and the copy of the original are drawn at the same time. Each letter is shaped once.
- `check` tries many shifts of an outline with one slice of the picture instead of one pixel at a time. 36 random cases gave the same findings as before.
- `check` stops early when outlines already sit on edges.
- `yolo`, `voc` and `masks` copy upright originals instead of encoding PNG.

Most of the time left is compressing PNG files and decoding JPEG.
