"""Core tests: picking and location.

No network and no Qt.
"""

import numpy as np

from common import L, STATIONS
from proc import first_crossings, locate
from sim import station_arrivals


def test_pick():
    """Handmade block: wave from sample 7 on station 0 → index 7."""
    start = 7
    n_sta = len(STATIONS)
    # 10 samples; impulse only on station 0 from index 7
    block = np.zeros((10, n_sta))
    block[start:, 0] = 1.0
    crossings = first_crossings(block.tolist())
    assert crossings[0] == start
    assert crossings[1:] == [None] * (n_sta - 1)


def test_locate():
    """Focus (40, 60, 30) on the 0…100 grid → error ≤ 1 km."""
    true_xyz = [40, 60, 30]
    t_origin = 5.0
    arrivals = station_arrivals(true_xyz, t_origin)
    picks = dict(enumerate(arrivals))
    xyz, rms, misfit = locate(picks)
    error = np.linalg.norm(np.subtract(xyz, true_xyz))
    assert error <= 1.0
    assert misfit.shape == (L + 1, L + 1, L + 1)
    assert misfit.dtype == np.float32
