"""The plants a bed can grow, and which analyses each one's photos get.

This is the one place plant types are defined: the backend checks beds against it and
serves it to the dashboard. To support a new plant, add it here; to measure something
new, write an Analysis and add it to the plants that want it.
"""

from dataclasses import dataclass

from .analyses import (
    PEPPER_STAGES,
    STRAWBERRY_STAGES,
    TOMATO_STAGES,
    YELLOW_TURNED_BELOW,
    Analysis,
    CanopyArea,
    FruitCount,
    FruitSize,
    LeafColour,
    Ripeness,
)
from .models import FrameResult, PlantTypeInfo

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

    def found_fruit(self, result: FrameResult) -> bool:
        """Whether this plant's fruit analyses (Ripeness, FruitCount) counted any fruit in
        a photo's result."""
        return any(
            any(result.analyses[a.key].metrics.values())
            for a in self.analyses
            if a.counts_fruit and a.key in result.analyses
        )


TOMATO = PlantType(
    "tomato",
    "Tomato",
    analyses=(
        CanopyArea(),
        LeafColour(exclude=("tomato",)),
        Ripeness(fruit="tomato", stages=TOMATO_STAGES),
        FruitSize(fruit="tomato"),
    ),
)
STRAWBERRY = PlantType(
    "strawberry",
    "Strawberry",
    analyses=(
        CanopyArea(),
        LeafColour(exclude=("strawberry",)),
        Ripeness(fruit="strawberry", stages=STRAWBERRY_STAGES, pale_unripe=True),
        FruitSize(fruit="strawberry"),
    ),
)
PEPPER = PlantType(
    "pepper",
    "Pepper",
    analyses=(
        CanopyArea(),
        LeafColour(exclude=("pepper",)),
        Ripeness(
            fruit="pepper", stages=PEPPER_STAGES, turned_below=YELLOW_TURNED_BELOW
        ),
        FruitSize(fruit="pepper"),
    ),
)


def picked_green(key: str, name: str, fruit: str, fruit_label: str) -> PlantType:
    """A plant whose fruit is picked green, so it's counted rather than graded. The fruit
    is cut out of the leaves too, as a yellowing cucumber isn't a yellowing leaf."""
    return PlantType(
        key,
        name,
        analyses=(
            CanopyArea(),
            LeafColour(exclude=(fruit,)),
            FruitCount(fruit=fruit, label=fruit_label),
        ),
    )


# For anything not listed
OTHER = PlantType("other", "Other")

# By key, in the order the dashboard lists them
PLANT_TYPES: dict[str, PlantType] = {
    plant.key: plant
    for plant in (
        PlantType("basil", "Basil"),
        picked_green("bean", "Bean", "bean pod", "Pods"),
        picked_green("cucumber", "Cucumber", "cucumber", "Cucumbers"),
        # Petals aren't discoloured leaves
        PlantType(
            "flower", "Flower", analyses=(CanopyArea(), LeafColour(exclude=("flower",)))
        ),
        PlantType("kale", "Kale"),
        PlantType("lettuce", "Lettuce"),
        PlantType("mint", "Mint"),
        PlantType("parsley", "Parsley"),
        PEPPER,
        PlantType("spinach", "Spinach"),
        STRAWBERRY,
        TOMATO,
        picked_green("zucchini", "Zucchini", "zucchini", "Zucchini"),
        OTHER,
    )
}


def plant_type(key: str) -> PlantType:
    """The plant type with this key. One the catalog doesn't know (renamed, say, or written
    straight to the database) is treated as Other rather than failing."""
    return PLANT_TYPES.get(key, OTHER)
