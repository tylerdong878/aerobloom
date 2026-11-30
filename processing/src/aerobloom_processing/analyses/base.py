"""What every analysis has in common."""

from abc import ABC, abstractmethod
from typing import ClassVar

from ..models import AnalysisInfo, AnalysisResult, Display, Metric, Region
from ..scene import Scene


class Analysis(ABC):
    """One measurement of a photo, written once and reused by any plant type that wants it.

    What differs between plant types, such as which fruit to look for, is passed to the
    constructor, so the plant catalog configures analyses rather than subclassing them.
    """

    key: ClassVar[str]  # unique, and the key results are stored under
    label: ClassVar[str]
    description: ClassVar[str]
    display: ClassVar[Display]
    # Bump when a change makes results differ from earlier ones
    version: ClassVar[int] = 1
    # Whether every metric is a count of fruit found, so any above zero means fruit
    counts_fruit: ClassVar[bool] = False

    @abstractmethod
    def metrics(self) -> list[Metric]:
        """The numbers `run` reports, in the order the dashboard shows them."""

    @abstractmethod
    def run(self, scene: Scene) -> AnalysisResult:
        """Measure one photo."""

    def info(self) -> AnalysisInfo:
        return AnalysisInfo(
            key=self.key,
            label=self.label,
            description=self.description,
            display=self.display,
            metrics=self.metrics(),
        )

    def result(
        self,
        metrics: dict[str, float | None],
        regions: list[Region] | None = None,
        note: str | None = None,
    ) -> AnalysisResult:
        return AnalysisResult(
            version=self.version, metrics=metrics, regions=regions or [], note=note
        )

    def unmeasured(self, note: str) -> AnalysisResult:
        """A result with every metric missing, and why."""
        return self.result(
            dict.fromkeys((m.key for m in self.metrics()), None), note=note
        )
