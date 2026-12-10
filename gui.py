"""Mini Seismo 3d window.

Handlers in order: on_event → on_chunk → on_pick → on_location.
gui → sim (new_event); proc → gui (event, chunk, pick, location + .npy file).
All UI strings live in TEXTS. sim/proc do not import this module.
"""

import json
import sys

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)
import pyqtgraph as pg

from common import (
    COLOR_CROSSHAIR,
    COLOR_ESTIMATE,
    COLOR_PICK,
    COLOR_STATION,
    COLOR_TRACE,
    COLOR_TRUTH,
    FS,
    GUI_POLL_MS,
    L,
    LOG_SIZE,
    MISFIT_FILE,
    MISFIT_MAX,
    PEN_WIDTH,
    SEISMO_OFFSET,
    SLICE_COLORMAP,
    STATIONS,
    SYMBOL_SIZE,
    VIEW3D_AZIMUTH,
    VIEW3D_DISTANCE,
    VIEW3D_ELEVATION,
    WINDOW,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    open_inbox,
    receive_all,
    send,
)

# All window strings in one place
TEXTS = {
    "title": "Mini Seismo 3d",
    "seismograms": "Seismograms",
    "stream_time": "stream time [s]",
    "station": "ST{}",
    "scenarios": {
        "random": "Random",
        "shallow": "Shallow",
        "deep": "Deep",
        "outside": "Outside the network",
    },
    "new_event": "New earthquake",
    "no_3d": "3D view unavailable",
    "axial": "Axial (z = {} km)",
    "coronal": "Coronal (y = {} km)",
    "sagittal": "Sagittal (x = {} km)",
    "axis_x": "x [km]",
    "axis_y": "y [km]",
    "axis_z": "z [km]",
    "picks": "Picks",
    "estimate": "Estimate",
    "truth": "Truth",
    "error": "Error [km]",
    "rms": "RMS [s]",
    "empty": "–",
    "to_sim": "→ sim:",
    "from_proc": "← proc:",
}

# name → (horizontal axis, vertical axis, slider axis); 0=x, 1=y, 2=z
SLICES = {
    "axial": (0, 1, 2),
    "coronal": (0, 2, 1),
    "sagittal": (1, 2, 0),
}


def _blank_volume():
    """All-ones volume before the first location / after a new event (dark image)."""
    return np.ones((L + 1, L + 1, L + 1), dtype=np.float32)


def _rgba(hex_color):
    """Hex color → (r, g, b, a) in 0–1 for OpenGL."""
    return pg.mkColor(hex_color).getRgbF()


class MainWindow:
    """ChimeraX-like window and message handling."""

    def __init__(self):
        """Build widgets, buffers, and the UDP inbox."""
        self.window = QWidget()
        self.window.setWindowTitle(TEXTS["title"])
        self.window.resize(WINDOW_WIDTH, WINDOW_HEIGHT)

        self.slices = {}
        self.view3d = None
        self.seismo_plot = None
        self.curves = []
        self.scenario_box = None
        self.new_btn = None
        self.info_labels = {}
        self.log_box = None

        self._layout_window()
        self._init_state()
        self.inbox = open_inbox("gui")

        self.new_btn.clicked.connect(self._click_new_event)
        for name in SLICES:
            self.slices[name]["slider"].valueChanged.connect(self._redraw_slices)

        self._redraw_slices()
        for key in ("picks", "estimate", "truth", "error", "rms"):
            self._set_label(key, TEXTS["empty"])

        self.timer = QTimer()
        self.timer.timeout.connect(self._poll)
        self.timer.start(GUI_POLL_MS)

    def _layout_window(self):
        """Left 2×2 (axial, 3D / coronal, sagittal), seismograms on the right, controls below."""
        for name in SLICES:
            self.slices[name] = self._make_slice(name)
        self.view3d = self._make_3d()

        left = QGridLayout()
        left.addWidget(self.slices["axial"]["panel"], 0, 0)
        left.addWidget(self.view3d["panel"], 0, 1)
        left.addWidget(self.slices["coronal"]["panel"], 1, 0)
        left.addWidget(self.slices["sagittal"]["panel"], 1, 1)

        self.seismo_plot, self.curves = self._make_seismograms()

        top = QHBoxLayout()
        top.addLayout(left, 1)
        top.addWidget(self.seismo_plot, 1)

        self.scenario_box = QComboBox()
        for key, label in TEXTS["scenarios"].items():
            self.scenario_box.addItem(label, key)
        self.new_btn = QPushButton(TEXTS["new_event"])

        controls = QVBoxLayout()
        controls.addWidget(self.scenario_box)
        controls.addWidget(self.new_btn)
        controls.addStretch(1)

        info = QVBoxLayout()
        for key in ("picks", "estimate", "truth", "error", "rms"):
            lab = QLabel()
            self.info_labels[key] = lab
            info.addWidget(lab)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumBlockCount(LOG_SIZE)

        bottom = QHBoxLayout()
        bottom.addLayout(controls)
        bottom.addLayout(info)
        bottom.addWidget(self.log_box, 1)

        root = QVBoxLayout(self.window)
        root.addLayout(top, 1)
        root.addLayout(bottom)

    def _make_slice(self, name):
        """One orthogonal slice: ImageItem, markers, crosshair, slider 0–L."""
        h_ax, v_ax, fix_ax = SLICES[name]
        plot = pg.PlotWidget()
        plot.setAspectLocked(True)
        # coronal and sagittal: depth increases downward
        if name != "axial":
            plot.invertY(True)
        axis_names = (TEXTS["axis_x"], TEXTS["axis_y"], TEXTS["axis_z"])
        plot.setLabel("bottom", axis_names[h_ax])
        plot.setLabel("left", axis_names[v_ax])

        cmap = pg.colormap.get(SLICE_COLORMAP)
        cmap.reverse()
        image = pg.ImageItem()
        image.setColorMap(cmap)
        plot.addItem(image)

        # stations at z = 0, projected onto the slice axes
        pts = [(sx, sy, 0) for sx, sy in STATIONS]
        plot.plot(
            [p[h_ax] for p in pts],
            [p[v_ax] for p in pts],
            pen=None,
            symbol="t",
            symbolSize=SYMBOL_SIZE,
            symbolBrush=COLOR_STATION,
        )
        truth = plot.plot(
            [], [], pen=None, symbol="o", symbolSize=SYMBOL_SIZE,
            symbolBrush=None, symbolPen=pg.mkPen(COLOR_TRUTH, width=PEN_WIDTH),
        )
        estimate = plot.plot(
            [], [], pen=None, symbol="x", symbolSize=SYMBOL_SIZE,
            symbolBrush=COLOR_ESTIMATE,
        )
        vline = pg.InfiniteLine(angle=90, pen=COLOR_CROSSHAIR)
        hline = pg.InfiniteLine(angle=0, pen=COLOR_CROSSHAIR)
        plot.addItem(vline)
        plot.addItem(hline)

        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, L)
        slider.setValue(L // 2)

        panel = QWidget()
        col = QVBoxLayout(panel)
        col.addWidget(plot)
        col.addWidget(slider)
        return {
            "panel": panel,
            "plot": plot,
            "image": image,
            "truth": truth,
            "estimate": estimate,
            "vline": vline,
            "hline": hline,
            "slider": slider,
        }

    def _make_seismograms(self):
        """Vertically offset station traces; x-axis is stream time."""
        plot = pg.PlotWidget(title=TEXTS["seismograms"])
        plot.setLabel("bottom", TEXTS["stream_time"])
        ticks = [
            (i * SEISMO_OFFSET, TEXTS["station"].format(i + 1))
            for i in range(len(STATIONS))
        ]
        plot.getAxis("left").setTicks([ticks])
        plot.setYRange(
            -SEISMO_OFFSET / 2,
            len(STATIONS) * SEISMO_OFFSET - SEISMO_OFFSET / 2,
            padding=0,
        )
        plot.disableAutoRange()
        curves = [plot.plot(pen=COLOR_TRACE) for _ in STATIONS]
        return plot, curves

    def _make_3d(self):
        """Box, stations, truth, estimate as (x, y, −z); label fallback if GL fails."""
        try:
            import pyqtgraph.opengl as gl
            widget = gl.GLViewWidget()
        except Exception:
            label = QLabel(TEXTS["no_3d"])
            label.setAlignment(Qt.AlignCenter)
            return {"panel": label, "truth": None, "estimate": None}

        widget.opts["center"] = pg.Vector(L / 2, L / 2, -L / 2)
        widget.setCameraPosition(
            distance=VIEW3D_DISTANCE,
            elevation=VIEW3D_ELEVATION,
            azimuth=VIEW3D_AZIMUTH,
        )

        # box edges
        corners = [(x, y, -z) for x in (0, L) for y in (0, L) for z in (0, L)]
        segments = []
        for i in range(8):
            for bit in (1, 2, 4):
                if (i & bit) == 0:
                    segments += [corners[i], corners[i | bit]]
        widget.addItem(
            gl.GLLinePlotItem(
                pos=np.asarray(segments, dtype=float),
                color=_rgba(COLOR_CROSSHAIR),
                width=PEN_WIDTH,
                mode="lines",
            )
        )
        stations = np.asarray([(sx, sy, 0.0) for sx, sy in STATIONS])
        widget.addItem(
            gl.GLScatterPlotItem(
                pos=stations, color=_rgba(COLOR_STATION), size=SYMBOL_SIZE,
            )
        )

        truth = gl.GLScatterPlotItem(
            pos=np.zeros((1, 3)), color=_rgba(COLOR_TRUTH), size=SYMBOL_SIZE,
        )
        estimate = gl.GLScatterPlotItem(
            pos=np.zeros((1, 3)), color=_rgba(COLOR_ESTIMATE), size=SYMBOL_SIZE,
        )
        truth.setVisible(False)
        estimate.setVisible(False)
        widget.addItem(truth)
        widget.addItem(estimate)

        panel = QWidget()
        QVBoxLayout(panel).addWidget(widget)
        return {"panel": panel, "truth": truth, "estimate": estimate}

    def _init_state(self):
        """WINDOW-second buffers and empty markers."""
        n = WINDOW * FS
        self.state = {
            "times": np.arange(-n, 0) / FS,
            "samples": np.zeros((n, len(STATIONS))),
            "volume": _blank_volume(),
            "truth": None,
            "estimate": None,
            "pick_lines": [],
        }

    def _project(self, curve, point, h_ax, v_ax):
        """Project [x,y,z] onto a slice; clear the curve when point is None."""
        if point is None:
            curve.setData([], [])
        else:
            curve.setData([point[h_ax]], [point[v_ax]])

    def _place_3d(self, item, point):
        """Place a point in the scene as (x, y, −z)."""
        if item is None:
            return
        if point is None:
            item.setVisible(False)
            return
        item.setData(pos=np.array([[point[0], point[1], -point[2]]], dtype=float))
        item.setVisible(True)

    def _redraw_slices(self):
        """Image, title, crosshair and markers from the sliders."""
        cursor = [0, 0, 0]
        for name, (_h, _v, fix) in SLICES.items():
            cursor[fix] = self.slices[name]["slider"].value()

        for name, (h_ax, v_ax, fix) in SLICES.items():
            s = self.slices[name]
            img = np.take(self.state["volume"], cursor[fix], axis=fix)
            s["image"].setImage(img, levels=(0, MISFIT_MAX))
            s["plot"].setTitle(TEXTS[name].format(cursor[fix]))
            s["vline"].setPos(cursor[h_ax])
            s["hline"].setPos(cursor[v_ax])
            self._project(s["truth"], self.state["truth"], h_ax, v_ax)
            self._project(s["estimate"], self.state["estimate"], h_ax, v_ax)

    def _redraw_3d(self):
        """Update 3D markers."""
        self._place_3d(self.view3d["truth"], self.state["truth"])
        self._place_3d(self.view3d["estimate"], self.state["estimate"])

    def _set_label(self, key, value):
        """Set a status label to 'Name: value'."""
        self.info_labels[key].setText(f"{TEXTS[key]}: {value}")

    def _xyz_text(self, point):
        return ", ".join(str(c) for c in point)

    def _append_log(self, prefix, msg):
        self.log_box.appendPlainText(f"{prefix} {json.dumps(msg)}")

    def on_event(self, msg):
        """New event: clear picks and estimate, set truth, dark volume."""
        for line in self.state["pick_lines"]:
            self.seismo_plot.removeItem(line)
        self.state["pick_lines"] = []
        self.state["truth"] = msg["true_xyz"]
        self.state["estimate"] = None
        self.state["volume"] = _blank_volume()
        self._redraw_slices()
        self._redraw_3d()
        self._set_label("picks", 0)
        self._set_label("truth", self._xyz_text(self.state["truth"]))
        for key in ("estimate", "error", "rms"):
            self._set_label(key, TEXTS["empty"])

    def on_chunk(self, msg):
        """Slide the WINDOW buffer and redraw station curves."""
        block = np.asarray(msg["data"])
        n = len(block)
        times = msg["t"] + np.arange(n) / FS
        self.state["times"] = np.concatenate([self.state["times"][n:], times])
        self.state["samples"] = np.concatenate([self.state["samples"][n:], block])
        for i, curve in enumerate(self.curves):
            y = self.state["samples"][:, i] + i * SEISMO_OFFSET
            curve.setData(self.state["times"], y)
        self.seismo_plot.setXRange(
            self.state["times"][0], self.state["times"][-1], padding=0,
        )

    def on_pick(self, msg):
        """Vertical pick line on the station seismogram."""
        s = msg["station"]
        t = msg["t"]
        lo = s * SEISMO_OFFSET - SEISMO_OFFSET / 2
        hi = s * SEISMO_OFFSET + SEISMO_OFFSET / 2
        line = self.seismo_plot.plot(
            [t, t], [lo, hi],
            pen=pg.mkPen(COLOR_PICK, width=PEN_WIDTH),
        )
        self.state["pick_lines"].append(line)
        self._set_label("picks", len(self.state["pick_lines"]))

    def on_location(self, msg):
        """Load misfit, jump sliders to the estimate, update labels."""
        self.state["volume"] = np.load(MISFIT_FILE)
        self.state["estimate"] = msg["xyz"]
        for name, (_h, _v, fix) in SLICES.items():
            self.slices[name]["slider"].setValue(int(self.state["estimate"][fix]))
        self._redraw_slices()
        self._redraw_3d()
        self._set_label("estimate", self._xyz_text(self.state["estimate"]))
        self._set_label("rms", f"{msg['rms']:.3f}")
        if self.state["truth"] is not None:
            err = float(np.linalg.norm(
                np.subtract(self.state["estimate"], self.state["truth"])
            ))
            self._set_label("error", f"{err:.1f}")

    def _poll(self):
        """Drain the inbox every GUI_POLL_MS."""
        dispatch = {
            "event": self.on_event,
            "chunk": self.on_chunk,
            "pick": self.on_pick,
            "location": self.on_location,
        }
        for msg in receive_all(self.inbox):
            if msg["type"] != "chunk":
                self._append_log(TEXTS["from_proc"], msg)
            dispatch[msg["type"]](msg)

    def _click_new_event(self):
        """Button → new_event to sim."""
        msg = {
            "type": "new_event",
            "scenario": self.scenario_box.currentData(),
        }
        send(msg, "sim")
        self._append_log(TEXTS["to_sim"], msg)

    def show(self):
        self.window.show()


def run_gui():
    """Qt event loop until the window closes."""
    app = QApplication(sys.argv)
    ui = MainWindow()
    ui.show()
    app.exec()


run = run_gui
