"""Declarative main-workflow steps and execution-state models."""

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Tuple


class StepState(str, Enum):
    PLANNED = "planned"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class WorkflowStep:
    """One functional step in the main workflow."""

    step_id: str
    title: str
    module: str
    output_dir: Path
    environments: Tuple[str, ...]
    dependencies: Tuple[str, ...] = field(default_factory=tuple)
    enabled: bool = True
    state: StepState = StepState.PLANNED

    def to_dict(self) -> Dict[str, object]:
        data = asdict(self)
        data["output_dir"] = str(self.output_dir)
        data["state"] = self.state.value
        return data


@dataclass
class WorkflowPlan:
    """A serializable and validated workflow plan."""

    name: str
    output_dir: Path
    steps: List[WorkflowStep]
    metadata: Mapping[str, object] = field(default_factory=dict)

    def validate(self) -> None:
        ids = [step.step_id for step in self.steps]
        if len(ids) != len(set(ids)):
            raise ValueError("Workflow step IDs must be unique.")
        known = set(ids)
        completed_or_planned = set()
        for step in self.steps:
            unknown = set(step.dependencies) - known
            if unknown:
                raise ValueError(
                    f"Step {step.step_id} has unknown dependencies: {sorted(unknown)}"
                )
            missing_predecessors = set(step.dependencies) - completed_or_planned
            if missing_predecessors:
                raise ValueError(
                    f"Step {step.step_id} is ordered before dependencies: "
                    f"{sorted(missing_predecessors)}"
                )
            completed_or_planned.add(step.step_id)

    def enabled_steps(self) -> Iterable[WorkflowStep]:
        return (step for step in self.steps if step.enabled)

    def to_dict(self) -> Dict[str, object]:
        self.validate()
        return {
            "name": self.name,
            "output_dir": str(self.output_dir),
            "metadata": dict(self.metadata),
            "steps": [step.to_dict() for step in self.steps],
        }

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
