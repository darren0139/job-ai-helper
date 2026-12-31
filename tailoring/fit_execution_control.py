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


class JointExecutionBudget:
    """One cooperative joint deadline, with conservative measured admission costs."""

    DEFAULT_COSTS = {'screening': 25.0, 'render': 15.0, 'verification': 12.0,
                     'checkpoint': 3.0, 'incumbent_verification': 12.0}

    def __init__(self, seconds, cancel_requested=None):
        self.clock = perf_counter
        self.started = self.clock()
        self.limit = max(0.0, float(seconds))
        self.control = FitExecutionControl(self.started + self.limit, cancel_requested)
        self.samples = {}
        self.reservation = 0.0
        self.peak_reservation = 0.0
        self.released = 0.0
        self.decisions = []
        self.restoration_started = None
        self.restoration_elapsed = None

    def remaining(self):
        return max(0.0, self.control.deadline - self.clock())

    def observe(self, stage, seconds):
        if seconds > 0:
            values = self.samples.setdefault(stage, [])
            values.append(seconds)
            del values[:-5]

    def estimate(self, stage):
        values = self.samples.get(stage)
        return max(values + [self.DEFAULT_COSTS[stage]]) if values else self.DEFAULT_COSTS[stage]

    def trial_cost(self):
        return sum(self.estimate(stage) for stage in ('render', 'verification', 'checkpoint'))

    def reserve(self, eligible):
        requested = self.estimate('screening') + self.estimate('incumbent_verification') + self.trial_cost()
        if eligible and self.restoration_started is None and requested <= self.remaining():
            self.released += max(0.0, self.reservation - requested)
            self.reservation = requested
            self.peak_reservation = max(self.peak_reservation, self.reservation)
        else:
            # When a complete restoration opportunity no longer fits, return
            # its reservation to affordable ordinary native work.
            self.released += self.reservation
            self.reservation = 0.0
        return self.reservation > 0

    def admit(self, stage, *, reserve_restoration=False):
        self.control.check()
        cost = self.trial_cost()
        if stage == 'screening':
            cost += self.estimate('screening')
        available = self.remaining()
        reserved = self.reservation if reserve_restoration else 0.0
        permitted = available >= cost + reserved
        self.decisions.append({'stage': stage, 'remaining_seconds': round(available, 3),
                               'estimated_seconds': round(cost, 3), 'reserved_seconds': round(reserved, 3),
                               'admitted': permitted})
        return permitted

    def begin_restoration(self):
        self.restoration_started = self.clock()
        self.reservation = 0.0

    def finish_restoration(self):
        if self.restoration_started is not None:
            self.restoration_elapsed = (self.restoration_elapsed or 0.0) + self.clock() - self.restoration_started

    def receipt(self):
        elapsed = self.clock() - self.started
        return {'envelope_seconds': self.limit, 'elapsed_seconds': round(elapsed, 3),
                'remaining_seconds': round(self.remaining(), 3),
                'overrun_seconds': round(max(0.0, elapsed - self.limit), 3),
                'overrun_reason': 'cooperative_operation_or_atomic_persistence' if elapsed > self.limit else None,
                'restoration_reservation_seconds': round(self.peak_reservation, 3),
                'restoration_elapsed_seconds': (round(self.restoration_elapsed, 3)
                                                if self.restoration_elapsed is not None else None),
                'released_reservation_seconds': round(self.released, 3),
                'estimated_cost_seconds': {stage: round(self.estimate(stage), 3) for stage in self.DEFAULT_COSTS},
                'estimate_sources': {stage: ('recent_measured_max' if max(self.samples[stage]) > self.DEFAULT_COSTS[stage]
                                              else 'bounded_default_floor') if stage in self.samples else 'bounded_default'
                                     for stage in self.DEFAULT_COSTS},
                'recent_observed_max_seconds': {stage: round(max(values), 3) for stage, values in self.samples.items()},
                'decisions': list(self.decisions)}
