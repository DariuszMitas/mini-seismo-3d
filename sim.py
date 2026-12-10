"""Station simulator.

Cascade: scenario → true_xyz, t_origin → t_arrival[] → chunk → proc
Owns the only system clock: stream time t. No Qt.
"""

import time

import numpy as np

from common import (
    BLOCK,
    DELAY,
    FS,
    NOISE,
    PORTS,
    SCENARIOS,
    STATIONS,
    TICK,
    TIME_DECIMALS,
    V,
    WAVE_TAU,
    open_inbox,
    receive_all,
    send,
)

_rng = np.random.default_rng()


def hypocenter_from_scenario(scenario):
    """Draw [x, y, z] km from the scenario ranges (index = km)."""
    bounds = SCENARIOS[scenario]
    return [round(float(_rng.uniform(a, b)), 1) for a, b in bounds]


def station_arrivals(hypocenter, t_origin):
    """t_arrival = t_origin + distance(hypocenter, station) / V."""
    hx, hy, hz = hypocenter
    arrivals = []
    for sx, sy in STATIONS:
        # station on the surface: z = 0
        dist = ((hx - sx) ** 2 + (hy - sy) ** 2 + hz ** 2) ** 0.5
        arrivals.append(t_origin + dist / V)
    return np.asarray(arrivals, dtype=float)


def sample_block(t0, arrivals):
    """One sample per station (BLOCK=1): noise + exp(−lag/τ) impulse after arrival.

    Wave amplitude is 1 at arrival (sharp onset above threshold).
    """
    n_sta = len(STATIONS)
    # always noise; without an event only noise flows
    out = NOISE * _rng.standard_normal((BLOCK, n_sta))
    if arrivals is None:
        return out
    for i in range(BLOCK):
        t = t0 + i / FS
        for s in range(n_sta):
            lag = t - arrivals[s]
            if lag < 0:
                continue
            # simple decaying impulse (no cosine)
            out[i, s] += np.exp(-lag / WAVE_TAU)
    return out


class Simulator:
    """new_event → event; then one sample (chunk) every TICK."""

    def __init__(self):
        self.t = 0.0
        self.arrivals = None

    def handle_new_event(self, scenario):
        """Draw hypocenter, compute arrivals, send event."""
        true_xyz = hypocenter_from_scenario(scenario)
        t_origin = self.t + DELAY
        self.arrivals = station_arrivals(true_xyz, t_origin)
        send({"type": "event", "true_xyz": true_xyz}, "proc")
        print(
            f"sim: event {scenario}, hypocenter {true_xyz} km, t0 = {t_origin:.2f} s",
            flush=True,
        )

    def emit_chunk(self):
        """One sample × N stations → proc; t += 1/FS."""
        block = sample_block(self.t, self.arrivals)
        send(
            {
                "type": "chunk",
                "t": round(self.t, TIME_DECIMALS),
                "data": block.tolist(),
            },
            "proc",
        )
        self.t += BLOCK / FS

    def loop(self):
        inbox = open_inbox("sim")
        print("sim: start, port", PORTS["sim"], flush=True)
        while True:
            for msg in receive_all(inbox):
                if msg.get("type") == "new_event":
                    self.handle_new_event(msg["scenario"])
            self.emit_chunk()
            time.sleep(TICK)


def run_sim():
    Simulator().loop()


run = run_sim
