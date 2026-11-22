"""The plants a bed can grow, and which analyses each one's photos get.

This is the one place plant types are defined: the backend checks beds against it and
serves it to the dashboard. To support a new plant, add it here; to measure something
new, write an Analysis and add it to the plants that want it.
"""

from dataclasses import dataclass

from .analyses import TOMATO_STAGES, Analysis, CanopyArea, LeafColour, Ripeness
from .models import PlantTypeInfo

# What any plant gets unless it says otherwise
GENERIC_ANALYSES: tuple[Analysis, ...] = (CanopyArea(), LeafColour())


@dataclass(frozen=True)
class PlantType:
    key: str
    name: str
    analyses: tuple[Analysis, ...] = GENERIC_ANALYSES
    # What SAM 3 looks for as the whole plant. Naming the species can backfire:
    # "tomato plant" finds the tomatoes rather than the plant.
    prompt: str = "plant"

    def info(self) -> PlantTypeInfo:
        return PlantTypeInfo(
            key=self.key, name=self.name, analyses=[a.info() for a in self.analyses]
        )


TOMATO = PlantType(
    "tomato",
    "Tomato",
    analyses=(
        CanopyArea(),
        LeafColour(exclude=("tomato",)),
        Ripeness(fruit="tomato", stages=TOMATO_STAGES),
    ),
)
# For anything not listed
OTHER = PlantType("other", "Other")

# By key, in the order the dashboard lists them
PLANT_TYPES: dict[str, PlantType] = {
    plant.key: plant
    for plant in (
        PlantType("basil", "Basil"),
        PlantType("bean", "Bean"),
        PlantType("cucumber", "Cucumber"),
        PlantType("flower", "Flower"),
        PlantType("kale", "Kale"),
        PlantType("lettuce", "Lettuce"),
        PlantType("mint", "Mint"),
        PlantType("parsley", "Parsley"),
        PlantType("pepper", "Pepper"),
        PlantType("spinach", "Spinach"),
        PlantType("strawberry", "Strawberry"),
        TOMATO,
        PlantType("zucchini", "Zucchini"),
        OTHER,
    )
}
