"""Gardens: the ones you're in, starting a new one, and who's in it."""

from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from auth import CurrentUser, User
from database import Db, connect, garden_or_404, require_owner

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
        return _known_timezone(value)


class GardenUpdate(BaseModel):
    """Only what's sent changes."""

    name: str | None = Field(None, min_length=1, max_length=60)
    timezone: str | None = None

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str | None) -> str | None:
        return None if value is None else _known_timezone(value)


def _known_timezone(value: str) -> str:
    try:
        _ = ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError(f"{value} isn't a time zone") from error
    return value


Role = Literal["owner", "member"]


class Garden(GardenFields):
    id: int
    role: Role  # yours in this garden


class Member(BaseModel):
    user_id: UUID
    name: str | None  # from their profile
    email: str | None
    role: Role
    joined_at: datetime
    you: bool


class NewMember(BaseModel):
    # Of someone who already has an account. Only looked up, so only its shape is checked:
    # EmailStr refuses addresses Supabase accepts, such as the seed's @aerobloom.local.
    email: str = Field(max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    role: Role = "member"


class RoleChange(BaseModel):
    role: Role


_MINE = """SELECT g.id, g.name, g.timezone, m.role
           FROM gardens g JOIN garden_members m ON m.garden_id = g.id AND m.user_id = auth.uid()"""


# Run as the backend, for the emails, which are only in auth.users. The first parameter is
# the caller's id, for `you`.
_MEMBERS = """SELECT m.user_id, p.display_name AS name, u.email, m.role, m.joined_at,
                     m.user_id = %s AS you
              FROM garden_members m
              JOIN auth.users u ON u.id = m.user_id
              LEFT JOIN profiles p ON p.id = m.user_id"""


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


@router.patch("/{garden_id}", response_model=Garden)
def update_garden(garden_id: int, update: GardenUpdate, user: CurrentUser):
    """Rename the garden or change its time zone. Owners only."""
    name = update.name.strip() if update.name is not None else None
    if name == "":
        raise HTTPException(422, "Give the garden a name.")
    with connect(user) as db:
        require_owner(db, garden_id, "change the garden")
        _ = db.execute(
            """UPDATE gardens SET name = coalesce(%s, name), timezone = coalesce(%s, timezone)
               WHERE id = %s""",
            (name, update.timezone, garden_id),
        )
        row = db.execute(f"{_MINE} WHERE g.id = %s", (garden_id,)).fetchone()
    return Garden.model_validate(row)


@router.get("/{garden_id}/members", response_model=list[Member])
def list_members(garden_id: int, user: CurrentUser):
    """Everyone in the garden, owners first."""
    with connect(user) as db:
        _ = garden_or_404(db, garden_id)
    with connect() as db:
        rows = db.execute(
            f"{_MEMBERS} WHERE m.garden_id = %s ORDER BY m.role, m.joined_at",
            (user.id, garden_id),
        ).fetchall()
    return [Member.model_validate(row) for row in rows]


@router.post("/{garden_id}/members", response_model=Member, status_code=201)
def add_member(garden_id: int, member: NewMember, user: CurrentUser):
    """Add someone to the garden by the email they signed up with. Owners only."""
    with connect(user) as db:
        require_owner(db, garden_id, "add members")
    with connect() as db:
        found = db.execute(
            "SELECT id FROM auth.users WHERE lower(email) = lower(%s)", (member.email,)
        ).fetchone()
    if found is None:
        raise HTTPException(
            404,
            f"No one has signed up as {member.email} yet. Ask them to sign up, then add them.",
        )
    with connect(user) as db:
        added = db.execute(
            """INSERT INTO garden_members (garden_id, user_id, role) VALUES (%s, %s, %s)
               ON CONFLICT DO NOTHING RETURNING user_id""",
            (garden_id, found["id"], member.role),
        ).fetchone()
    if added is None:
        raise HTTPException(409, f"{member.email} is already in this garden.")
    return _member(garden_id, found["id"], user)


@router.patch("/{garden_id}/members/{user_id}", response_model=Member)
def change_role(garden_id: int, user_id: UUID, change: RoleChange, user: CurrentUser):
    """Make someone an owner, or an owner a member. Owners only; a garden keeps an owner."""
    with connect(user) as db:
        require_owner(db, garden_id, "change roles")
        if change.role == "member":
            _keep_an_owner(db, garden_id, user_id)
        changed = db.execute(
            "UPDATE garden_members SET role = %s WHERE garden_id = %s AND user_id = %s RETURNING user_id",
            (change.role, garden_id, user_id),
        ).fetchone()
    if changed is None:
        raise HTTPException(404, "They aren't in this garden.")
    return _member(garden_id, user_id, user)


@router.delete(
    "/{garden_id}/members/{user_id}", status_code=204, response_class=Response
)
def remove_member(garden_id: int, user_id: UUID, user: CurrentUser):
    """An owner removes someone, or you leave. A garden keeps an owner."""
    with connect(user) as db:
        if user_id != user.id:
            require_owner(db, garden_id, "remove members")
        else:
            _ = garden_or_404(db, garden_id)
        _keep_an_owner(db, garden_id, user_id)
        removed = db.execute(
            "DELETE FROM garden_members WHERE garden_id = %s AND user_id = %s RETURNING user_id",
            (garden_id, user_id),
        ).fetchone()
    if removed is None:
        raise HTTPException(404, "They aren't in this garden.")
    return Response(status_code=204)


def _keep_an_owner(db: Db, garden_id: int, losing: UUID):
    """Stops the change if `losing` is the garden's only owner."""
    row = db.execute(
        """SELECT count(*) FILTER (WHERE user_id <> %s) AS others,
                  count(*) FILTER (WHERE user_id = %s) AS them
           FROM garden_members WHERE garden_id = %s AND role = 'owner'""",
        (losing, losing, garden_id),
    ).fetchone()
    if row is not None and row["them"] and not row["others"]:
        raise HTTPException(
            409, "A garden needs an owner. Make someone else an owner first."
        )


def _member(garden_id: int, user_id: UUID, user: User) -> Member:
    with connect() as db:
        row = db.execute(
            f"{_MEMBERS} WHERE m.garden_id = %s AND m.user_id = %s",
            (user.id, garden_id, user_id),
        ).fetchone()
    return Member.model_validate(row)
