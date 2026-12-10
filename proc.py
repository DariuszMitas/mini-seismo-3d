"""Online processing.

Cascade:
  chunk → first_crossings → picks → locate → misfit.npy + location
  (event clears picks and is forwarded to gui)

No Qt.
"""

import os
import time

import numpy as np

from common import (
    FS,
    IDLE,
    L,
    MIN_PICKS,
    MISFIT_FILE,
    PORTS,
    STATIONS,
    THRESHOLD,
    TIME_DECIMALS,
    V,
    open_inbox,
    receive_all,
    send,
)

# grid: index = km (0…L inclusive)
X, Y, Z = np.ogrid[0 : L + 1, 0 : L + 1, 0 : L + 1]


def first_crossings(data):
    """Per station: index of first sample with |x| > THRESHOLD, or None."""
    block = np.asarray(data)
    result = []
    for s in range(block.shape[1]):
        over = np.flatnonzero(np.abs(block[:, s]) > THRESHOLD)
        result.append(int(over[0]) if over.size else None)
    return result


def locate(picks):
    """Search the full grid. picks: {station_index: arrival_time}.

    std of implied origin times across stations; argmin is the location.
    """
    origin_times = []
    for s, t_pick in picks.items():
        sx, sy = STATIONS[s]
        travel = np.sqrt((X - sx) ** 2 + (Y - sy) ** 2 + Z ** 2) / V
        origin_times.append(t_pick - travel)
    misfit = np.std(origin_times, axis=0)
    x, y, z = np.unravel_index(misfit.argmin(), misfit.shape)
    return (int(x), int(y), int(z)), float(misfit.min()), misfit.astype(np.float32)


def write_misfit(volume):
    """Atomic write: temp file + os.replace (gui never reads a half file)."""
    tmp = MISFIT_FILE + ".tmp"
    with open(tmp, "wb") as f:
        np.save(f, volume)
    os.replace(tmp, MISFIT_FILE)


class Processor:
    """Receive from sim, pick, locate, forward to gui."""

    def __init__(self):
        """No picks at start."""
        self.picks = {}

    def handle_event(self, msg):
        """Clear picks; forward event to gui (true_xyz is display-only)."""
        self.picks = {}
        send(msg, "gui")
        print(f"proc: new event, truth {msg['true_xyz']} km", flush=True)

    def handle_chunk(self, msg):
        """Forward chunk to gui, then pick and maybe locate."""
        send(msg, "gui")
        indices = first_crossings(msg["data"])
        fresh = []
        for s, idx in enumerate(indices):
            if idx is None or s in self.picks:
                continue
            t_pick = round(msg["t"] + idx / FS, TIME_DECIMALS)
            self.picks[s] = t_pick
            fresh.append(s)
            send({"type": "pick", "station": s, "t": t_pick}, "gui")
            print(f"proc: pick ST{s + 1}, t = {t_pick:.2f} s", flush=True)

        if not fresh or len(self.picks) < MIN_PICKS:
            return

        xyz, rms, volume = locate(self.picks)
        write_misfit(volume)
        send(
            {
                "type": "location",
                "xyz": list(xyz),
                "rms": rms,
                "n_picks": len(self.picks),
            },
            "gui",
        )
        print(
            f"proc: location {list(xyz)} km, rms = {rms:.3f} s, "
            f"picks = {len(self.picks)}",
            flush=True,
        )

    def loop(self):
        """Main receive loop."""
        inbox = open_inbox("proc")
        print("proc: start, port", PORTS["proc"], flush=True)
        while True:
            for msg in receive_all(inbox):
                kind = msg.get("type")
                if kind == "event":
                    self.handle_event(msg)
                elif kind == "chunk":
                    self.handle_chunk(msg)
            time.sleep(IDLE)


def run_proc():
    """proc process entry."""
    Processor().loop()


run = run_proc
