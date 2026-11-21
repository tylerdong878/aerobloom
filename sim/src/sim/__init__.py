"""Fake Tello for testing without the drone. See tello.py."""

__all__ = ["SimTello"]


def __getattr__(name):
    # Imported on first use, so sim.caretaker and sim.export_map don't load the renderer
    if name == "SimTello":
        from .tello import SimTello
        return SimTello
    raise AttributeError(name)
