"""Cooperative interruption at fit and optimizer work boundaries."""
from dataclasses import dataclass
from time import perf_counter
from typing import Callable


class FitInterrupted(RuntimeError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class FitExecutionControl:
    deadline: float | None = None
    cancel_requested: Callable[[], bool] | None = None

    def check(self) -> None:
        if self.cancel_requested is not None and self.cancel_requested():
            raise FitInterrupted("cancelled")
        if self.deadline is not None and perf_counter() >= self.deadline:
            raise FitInterrupted("elapsed_time_budget_exhausted")
