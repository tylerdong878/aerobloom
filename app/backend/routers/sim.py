"""The simulated garden's environment (AEROBLOOM_SIM=1): its clock, weather and controls.

sim/src/sim/caretaker.py simulates the weather and a Caretaker per sim bed, posting
readings like the real ESP32s do. It also posts its clock and weather here, and gets
back the controls the dashboard sets: how fast simulated time runs, the weather, a
temperature offset, and jumps to a season. Nothing here is stored.
"""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from database import SIM

router = APIRouter(prefix="/api/sim", tags=["sim"])

Weather = Literal["normal", "heatwave", "drought", "rainy"]
Season = Literal["spring", "summer", "autumn", "winter"]


class SimControls(BaseModel):
    # Simulated seconds per real second; 0 pauses
    speed: int = Field(default=60, ge=0, le=8760)
    weather: Weather = "normal"
    temp_offset_c: float = Field(default=0, ge=-15, le=15)
    jump_to: Season | None = None
    jump_id: int = 0  # bumped by each jump, so the simulator makes each one once


class SimControlsUpdate(BaseModel):
    speed: int | None = Field(None, ge=0, le=8760)
    weather: Weather | None = None
    temp_offset_c: float | None = Field(None, ge=-15, le=15)
    jump_to: Season | None = None


class SimState(BaseModel):
    """What the simulator reports."""

    sim_time: datetime  # its local clock
    season: Season
    air_temp_c: float
    humidity_pct: float
    light_lux: float
    raining: bool
    rain_today_mm: float


class SimView(BaseModel):
    enabled: bool  # the backend runs in sim mode
    controls: SimControls
    state: SimState | None
    reported_at: datetime | None  # when the simulator last reported


_controls = SimControls()
_state: SimState | None = None
_reported_at: datetime | None = None


def _view() -> SimView:
    return SimView(
        enabled=SIM, controls=_controls, state=_state, reported_at=_reported_at
    )


def _need_sim():
    if not SIM:
        raise HTTPException(409, "The backend isn't in sim mode (AEROBLOOM_SIM=1)")


@router.get("", response_model=SimView)
def get_sim():
    return _view()


@router.put("/controls", response_model=SimView)
def update_controls(update: SimControlsUpdate):
    global _controls
    _need_sim()
    changes = update.model_dump(exclude_unset=True, exclude_none=True)
    if "jump_to" in changes:
        changes["jump_id"] = _controls.jump_id + 1
    _controls = _controls.model_copy(update=changes)
    return _view()


@router.post("/state", response_model=SimControls)
def report_state(state: SimState):
    """The simulator's report; the reply is the controls it should follow."""
    global _state, _reported_at
    _need_sim()
    _state, _reported_at = state, datetime.now(UTC)
    return _controls
