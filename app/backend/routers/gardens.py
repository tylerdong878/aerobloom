"""Gardens: the ones you're in, and starting a new one."""

from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from auth import CurrentUser
from database import connect

router = APIRouter(prefix="/api/gardens", tags=["gardens"])


class GardenFields(BaseModel):
    # Defaults only apply to what's sent; responses always have every field, and the
    # generated TypeScript types say so.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    name: str = Field(min_length=1, max_length=60)
    # Schedules and "today" follow this, e.g. "America/New_York"
    timezone: str = "America/New_York"

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            _ = ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"{value} isn't a time zone") from error
        return value


class Garden(GardenFields):
    id: int
    role: Literal["owner", "member"]  # yours in this garden


_MINE = """SELECT g.id, g.name, g.timezone, m.role
           FROM gardens g JOIN garden_members m ON m.garden_id = g.id AND m.user_id = auth.uid()"""


@router.get("", response_model=list[Garden])
def list_gardens(user: CurrentUser):
    """The gardens you own or were added to, oldest first."""
    with connect(user) as db:
        rows = db.execute(f"{_MINE} ORDER BY g.id").fetchall()
    return [Garden.model_validate(row) for row in rows]


@router.post("", response_model=Garden, status_code=201)
def create_garden(fields: GardenFields, user: CurrentUser):
    """Start a garden. You're its owner."""
    with connect(user) as db:
        created = db.execute(
            "INSERT INTO gardens (name, timezone) VALUES (%s, %s) RETURNING id",
            (fields.name.strip(), fields.timezone),
        ).fetchone()
        assert created is not None
        row = db.execute(f"{_MINE} WHERE g.id = %s", (created["id"],)).fetchone()
    return Garden.model_validate(row)
