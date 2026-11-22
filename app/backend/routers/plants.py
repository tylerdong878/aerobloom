"""The plant types a bed can grow, from the catalog in aerobloom_processing.plants.

Each plant type decides which analyses its beds' inspection photos get, so the dashboard
reads this to know what to show for a bed.
"""

from typing import Annotated

from aerobloom_processing import PLANT_TYPES, PlantTypeInfo
from fastapi import APIRouter, Depends
from pydantic import AfterValidator

from auth import current_user

router = APIRouter(prefix="/api", tags=["plants"], dependencies=[Depends(current_user)])


def _known(key: str) -> str:
    if key not in PLANT_TYPES:
        raise ValueError(f"isn't a plant type; use one of {', '.join(PLANT_TYPES)}")
    return key


# A plant type's key, such as "tomato"
PlantKey = Annotated[str, AfterValidator(_known)]


@router.get("/plants", response_model=list[PlantTypeInfo])
def list_plant_types():
    """Every plant type, with the analyses its photos get, in the order to list them."""
    return [plant.info() for plant in PLANT_TYPES.values()]
