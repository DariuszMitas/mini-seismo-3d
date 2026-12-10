# Mini Seismo 3d

I built this to show a small multi-process real-time stack (simulate → analyze → visualize) that maps to the same kind of online analysis and 3D view used around ECoG / stimulation work, on a neutral earthquake example.

Three separate Python programs exchange messages and together locate an earthquake focus in 3D: one generates signals from eight seismometers, one analyzes them, and one shows the result in a real-time window.

For the detailed as-built description (grid, messages, modules, tests), see [SPEC.md](SPEC.md).

<!-- Placeholder for a ~15 s GIF or video of the app. Insert here, e.g.: ![Mini Seismo 3d](docs/demo.gif) -->

## How it works

```
        new_event                event, chunk                 event, chunk, pick, location
  gui ------------> sim ----------------------> proc ----------------------------------------> gui
                                                  |
                                                  +------ .npy misfit volume file ------------> gui
```

- `sim.py` owns the only system clock (stream time `t`). After a command from the window it draws a hypocenter, computes P-wave arrival times at 8 stations, and every 0.1 s sends one sample per station (`chunk`). The wave is a simple decaying impulse plus noise.
- `proc.py` finds the first sample above threshold (picking). With at least 4 picks it searches a 101 × 101 × 101 grid (0…100 km). The focus is the node where the stations’ implied origin times disagree the least. The misfit volume is written to an `.npy` file.
- `gui.py` shows seismograms with picks, three volume slices (axial, coronal, sagittal) with sliders, a 3D view with the grid box, stations, truth and estimate, and a log of the last 10 messages.

Messages are JSON dictionaries over UDP on `127.0.0.1` (ports 5000, 5001, 5002) using only `socket`. The volume goes through a file. All constants live in `common.py`. Cascade: scenario → hypocenter → arrivals → chunk → picks → location → UI.

## Analogy

| Mini Seismo 3d | Application it illustrates |
|---|---|
| station simulator | ECoG simulation and recorder |
| picking and location | online evoked-potential analysis |
| slices and 3D view | stimulation sites in MRI |
| surface stations, deep focus | cortical electrodes, white-matter stimulation |

## Run with Python

Requires Python 3.14.

```bash
python -m venv .venv
```

Activate: `source .venv/bin/activate` (Linux) or `.venv\Scripts\activate` (Windows). Then:

```bash
pip install -r requirements.txt
python main.py
```

`python main.py` starts `sim` and `proc` as subprocesses and the window in the current process; closing the window stops the children. In the window pick a scenario (random, shallow, deep, outside the network) and click “New earthquake”. The first location appears after a few seconds, once the wave reaches the fourth station.

### Linux

The Qt `xcb` plugin needs a few system libraries. On Ubuntu:

```bash
sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4 libxcb-keysyms1 libxcb-xkb1
```

The window needs a display (or a remote desktop session). The 3D view uses OpenGL. If OpenGL is unavailable, a label is shown instead and the rest of the UI still works.

### Windows (Release zip)

On a `v*` tag, CI builds a `mini-seismo-3d` folder (PyInstaller one-folder). Unzip and run `mini-seismo-3d.exe`. If SmartScreen warns (unsigned exe): “More info” → “Run anyway”.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Tests check location (error ≤ 1 km for a known focus on the 0…100 grid) and impulse picking from a given sample index.

## Possible extensions

The program deliberately omits:

- S waves,
- layered velocity models,
- amplitude decay with distance,
- STA/LTA detectors,
- real data,
- LSL (Lab Streaming Layer),
- NIfTI volume export,
- a macOS build.
