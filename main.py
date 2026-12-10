"""Entry point for Mini Seismo 3d.

User: `python main.py` — starts sim and proc plus the window;
closing the window stops the child processes.

Arguments sim|proc are only for child processes spawned by this file
(not a user-facing debug mode).
"""

import subprocess
import sys


def _child_command(role):
    """Command line that starts a sim or proc child."""
    if getattr(sys, "frozen", False):
        return [sys.executable, role]
    return [sys.executable, __file__, role]


def _run_child(role):
    """Child-process entry (invoked via argv from Popen)."""
    if role == "sim":
        import sim
        sim.run()
    elif role == "proc":
        import proc
        proc.run()


def run_all():
    """sim + proc as children, gui in this process; clean up on exit."""
    children = [
        subprocess.Popen(_child_command("sim")),
        subprocess.Popen(_child_command("proc")),
    ]
    try:
        import gui
        gui.run()
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            child.terminate()
        for child in children:
            child.wait()


def main():
    """Full start unless this is a sim/proc child."""
    if len(sys.argv) >= 2 and sys.argv[1] in ("sim", "proc"):
        try:
            _run_child(sys.argv[1])
        except KeyboardInterrupt:
            pass
        return
    run_all()


if __name__ == "__main__":
    main()
