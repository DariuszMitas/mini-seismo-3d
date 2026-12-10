"""Shared constants and UDP helpers for Mini Seismo 3d.

Imported by sim.py, proc.py and gui.py. Does not talk to anyone by itself.
All project constants live here — no magic numbers elsewhere.
Communication: JSON over UDP on 127.0.0.1.
"""

import json
import os
import socket
import tempfile

# --- Grid: array index = coordinate in km ---

# grid extent in km; node indices are 0, 1, …, L → cube (L+1)³
L = 100
# P-wave speed, km/s
V = 6.0

# --- Stream time (one sample per wall-clock tick) ---

# sampling rate, Hz (one new sample every 0.1 s)
FS = 10
# wall-clock pause between chunks, s
TICK = 0.1
# samples per station in each chunk
BLOCK = 1
# round times in JSON to limit float drift
TIME_DECIMALS = 3

# --- Signal (decaying impulse + noise) ---

# noise standard deviation
NOISE = 0.05
# pick threshold (~8 × noise); impulse starts at amplitude 1.0
THRESHOLD = 0.4
# impulse decay time after arrival, s
WAVE_TAU = 0.3
# delay from command to origin time, stream seconds
DELAY = 1.0

# --- Location and window ---

# locate once at least this many stations have picks (8 stations total)
MIN_PICKS = 4
# seismogram buffer length, stream seconds
WINDOW = 20

# --- Geometry (8 surface stations, z = 0; coordinates in km = index) ---

STATIONS = [
    (15, 20), (50, 8), (86, 22), (92, 58),
    (70, 90), (30, 88), (8, 55), (50, 50),
]
# hypocenter draw ranges (x, y, z) in km within 0…L
SCENARIOS = {
    "random":  ((10, 90), (10, 90), (10, 90)),
    "shallow": ((25, 75), (25, 75), (5, 15)),
    "deep":    ((25, 75), (25, 75), (70, 90)),
    "outside": ((93, 98), (2, 7), (30, 60)),
}

# --- UDP ---

PORTS = {"sim": 5000, "proc": 5001, "gui": 5002}
HOST = "127.0.0.1"
PACKET_SIZE = 65535
IDLE = 0.01
# misfit volume: float32, shape (L+1, L+1, L+1)
MISFIT_FILE = os.path.join(tempfile.gettempdir(), "mini_seismo_misfit.npy")

# --- GUI ---

GUI_POLL_MS = 50
LOG_SIZE = 10
MISFIT_MAX = 1.0
SEISMO_OFFSET = 2.0
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 800
SYMBOL_SIZE = 10
PEN_WIDTH = 2
# camera for the 0…100 km box
VIEW3D_DISTANCE = 280
VIEW3D_ELEVATION = 30
VIEW3D_AZIMUTH = 45
SLICE_COLORMAP = "viridis"
COLOR_TRACE = "#9aa7b5"
COLOR_PICK = "#e85d04"
COLOR_STATION = "#2a9d8f"
COLOR_TRUTH = "#e9c46a"
COLOR_ESTIMATE = "#e76f51"
COLOR_CROSSHAIR = "#6c757d"

# send-only socket (separate from inboxes — Windows ConnectionResetError trap)
outbox = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def send(msg, to):
    """Send dict msg as JSON to process to ("sim", "proc", or "gui")."""
    packet = json.dumps(msg).encode("utf-8")
    outbox.sendto(packet, (HOST, PORTS[to]))


def open_inbox(name):
    """Non-blocking UDP socket bound to 127.0.0.1:PORTS[name]."""
    inbox = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    inbox.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    inbox.bind((HOST, PORTS[name]))
    inbox.setblocking(False)
    return inbox


def receive_all(inbox):
    """Return waiting messages as a list of dicts; empty if none."""
    messages = []
    while True:
        try:
            packet, _ = inbox.recvfrom(PACKET_SIZE)
        except BlockingIOError:
            break
        except ConnectionResetError:
            continue
        messages.append(json.loads(packet.decode("utf-8")))
    return messages
