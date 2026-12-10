# Mini Seismo 3d — as-built specification

This document describes the program **as implemented** in this repository.

## 1. Purpose

A small demonstrator of a three-process Python architecture: online signal analysis, simulation, and 3D visualization. On a neutral seismic example, three programs exchange messages and locate an earthquake focus in 3D.

Priorities:

1. Short, readable code with comments throughout.
2. A real-time window.
3. One-command start (`python main.py`) or a Windows Release zip.

## 2. Rules

1. Units: kilometres and seconds only.
2. Grid: nodes `0…L` with `L = 100` (101 × 101 × 101). Array index = coordinate in km: `vol[x, y, z]`. No transform matrices.
3. Depth axis `z`: 0 at the surface, increasing downward. Exception: the 3D view plots points as `(x, y, −z)`.
4. Constant P-wave speed `V = 6` km/s. Travel time = distance / V.
5. One clock: stream time `t` (seconds), owned by `sim`. All messages use that clock.
6. Communication: JSON dicts over UDP on `127.0.0.1` via `socket` only. The misfit volume uses a temp `.npy` file.
7. `sim.py` and `proc.py` must not import Qt. Classes are used where they clarify the cascade (`Simulator`, `Processor`, `MainWindow`).
8. All constants live in `common.py`.
9. Language: English for identifiers, comments, docstrings, UI strings, README, and this file. UTF-8.
10. All window strings live in `TEXTS` at the top of `gui.py`.
11. File header comments, function/method docstrings, and step comments throughout.

Intentionally omitted: S waves, layered velocity, amplitude decay with distance, STA/LTA, real data, LSL, NIfTI export, macOS packaging.

## 3. Architecture and messages

Three processes, each with its own UDP inbox. Flow: `gui → sim → proc → gui`.

| Process | Port | Role |
|---------|------|------|
| `sim` | 5000 | Stream clock, synthetic station signals; receives `new_event` |
| `proc` | 5001 | Picking, location, misfit volume; forwards to `gui` |
| `gui` | 5002 | Seismograms, slices, 3D view, controls, log; sends `new_event` |

Example messages:

```
{"type": "new_event", "scenario": "deep"}
{"type": "event", "true_xyz": [52, 37, 64]}
{"type": "chunk", "t": 125.0, "data": [[0.01], ...]}
{"type": "pick", "station": 3, "t": 131.27}
{"type": "location", "xyz": [51, 38, 63], "rms": 0.02, "n_picks": 6}
```

- `new_event`: gui → sim.
- `event`: sim → proc → gui. `proc` does not use `true_xyz` for location; the GUI uses it for comparison.
- `chunk`: sim → proc → gui. `data[i][s]` is sample `i` of station `s`; `t` is the time of the first sample.
- `pick`: proc → gui. Station index from 0; UI shows ST1–ST8.
- `location`: proc → gui. Misfit volume is in `MISFIT_FILE` (float32, shape `(L+1, L+1, L+1)`), written via temp file + `os.replace`.

Windows note: sending to a closed port can make the next receive raise `ConnectionResetError`. Sending uses a dedicated socket; receive also catches that exception.

## 4. Parameters (`common.py`)

As implemented:

```python
L = 100
V = 6.0
FS = 10                 # Hz
TICK = 0.1              # wall seconds between chunks
BLOCK = 1               # one sample per station per chunk
TIME_DECIMALS = 3
NOISE = 0.05
THRESHOLD = 0.4
WAVE_TAU = 0.3          # impulse decay, s
DELAY = 1.0             # stream seconds from command to origin
MIN_PICKS = 4
WINDOW = 20             # seismogram buffer, stream seconds
STATIONS = [(15, 20), (50, 8), (86, 22), (92, 58),
            (70, 90), (30, 88), (8, 55), (50, 50)]
SCENARIOS = {
    "random":  ((10, 90), (10, 90), (10, 90)),
    "shallow": ((25, 75), (25, 75), (5, 15)),
    "deep":    ((25, 75), (25, 75), (70, 90)),
    "outside": ((93, 98), (2, 7), (30, 60)),
}
PORTS = {"sim": 5000, "proc": 5001, "gui": 5002}
MISFIT_FILE = <tempdir>/mini_seismo_misfit.npy
```

Helpers in the same file: `send`, `open_inbox`, `receive_all`.

There is no stream-time acceleration factor (`SPEED`); wall tick and stream advance one sample at a time (`BLOCK / FS`).

## 5. Modules

### `sim.py`

- Every `TICK` seconds: emit one `chunk` (`BLOCK` samples × 8 stations), then `t += BLOCK / FS`.
- Sample = Gaussian noise `NOISE * N(0,1)`, plus — if an event is active and `t >= t_arrival[s]` — a decaying impulse `exp(−(t − t_arrival[s]) / WAVE_TAU)` (amplitude 1 at arrival).
- `t_arrival[s] = t_origin + distance(focus, station s) / V`.
- On `new_event`: draw focus from the scenario ranges, `t_origin = t + DELAY`, send `event`.
- At startup: no event, noise only.

### `proc.py`

- `event`: clear picks, forward to `gui`.
- `chunk`: forward to `gui`. `first_crossings(data)` returns per station the first index with `|x| > THRESHOLD`, or `None`. New picks: `t + i / FS`, send `pick`.
- When a new pick arrives and there are at least `MIN_PICKS` picks: `locate`, write volume, send `location`.
- Location (grid search): for each pick, origin-time field `t_pick − travel(node, station) / V`; misfit = std across stations; location = argmin. Return integer `(x,y,z)`, float `rms`, float32 volume.

### `gui.py` (PySide6 + pyqtgraph)

- Title: “Mini Seismo 3d”. Strings in `TEXTS`.
- Layout: left 2×2 — axial XY, 3D, coronal XZ, sagittal YZ; right — seismograms; bottom — scenario list, “New earthquake”, labels (Picks, Estimate, Truth, Error [km], RMS [s]), log of last 10 non-`chunk` messages.
- Slices: `ImageItem` of volume cuts; inverted colormap (low misfit bright), levels 0–`MISFIT_MAX` s; all-ones volume before first location / after new event. Sliders 0–`L`; after location they jump to the estimate. Markers: stations, truth (circle), estimate (cross), crosshairs.
- 3D: `GLViewWidget`, `L³` box, stations, truth, estimate as `(x, y, −z)`; text fallback if OpenGL fails.
- Seismograms: 8 vertically offset traces over a `WINDOW`-second buffer; pick = vertical line.
- Inbox polled with `QTimer` every `GUI_POLL_MS` (50 ms). On `location`: `np.load(MISFIT_FILE)`.

### `main.py`

- No user arguments: start `sim` and `proc` as subprocesses, run `gui` in-process, terminate children when the window closes.
- `sim` / `proc` argv values exist only so those subprocesses can re-enter this file.

## 6. Repository, install, release

```
main.py  common.py  sim.py  proc.py  gui.py
tests/test_core.py
requirements.txt / requirements-dev.txt
README.md  SPEC.md
.gitignore
.github/workflows/tests.yml
.github/workflows/release.yml
```

- Python 3.14: `pip install -r requirements.txt`, then `python main.py`.
- `tests.yml`: pytest on Ubuntu on push/PR.
- `release.yml`: on tag `v*`, Windows one-folder PyInstaller (`--windowed --name mini-seismo-3d`), zip attached to the GitHub Release (not onefile).

## 7. Tests

- `test_locate`: arrivals from focus `(40, 60, 30)` for all stations → location error ≤ 1 km; volume shape/dtype as above.
- `test_pick`: block with an impulse from sample 7 on station 0 → `first_crossings` returns 7 for that station.
