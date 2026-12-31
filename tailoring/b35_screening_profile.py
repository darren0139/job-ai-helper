"""Opt-in, bounded screening diagnostics; never changes candidate decisions."""
from contextlib import contextmanager
import cProfile
import os
from pathlib import Path
import pstats
from time import perf_counter


@contextmanager
def screening_profile(receipt):
    if os.environ.get("JOB_AI_B35_SCREENING_PROFILE") != "1":
        # Normal executions record bounded health counters without cProfile.
        from tailoring.b35_evidence_profile_reuse import evidence_profile_diagnostics
        from tailoring.technology_display import registry_preparation_diagnostics
        report = receipt.setdefault("b35_optimization_health", {"version": 1, "attempts": [], "omitted_attempts": 0})
        if len(report["attempts"]) >= 3:
            report["omitted_attempts"] += 1
            yield
            return
        started = perf_counter()
        outcome = "completed"
        try:
            with evidence_profile_diagnostics() as evidence, registry_preparation_diagnostics() as registry:
                yield
        except BaseException as exc:
            outcome = type(exc).__name__
            raise
        finally:
            report["attempts"].append({"outcome": outcome, "elapsed_seconds": perf_counter() - started,
                                       "evidence_profile_reuse": evidence, "technology_registry_preparation": registry})
        return
    report = receipt.setdefault("b35_screening_profile", {
        "version": 1, "attempt_count": 0, "attempts": [], "omitted_attempts": 0,
    })
    report["attempt_count"] += 1
    if len(report["attempts"]) >= 3:
        report["omitted_attempts"] += 1
        yield
        return
    profiler = cProfile.Profile()
    started = perf_counter()
    outcome = "completed"
    profiler.enable()
    try:
        from tailoring.b35_evidence_profile_reuse import evidence_profile_diagnostics
        from tailoring.technology_display import registry_preparation_diagnostics
        with evidence_profile_diagnostics() as evidence_report, registry_preparation_diagnostics() as registry_report:
            yield
    except BaseException as exc:
        outcome = type(exc).__name__
        raise
    finally:
        profiler.disable()
        attempt = {"outcome": outcome, "elapsed_seconds": perf_counter() - started}
        try:
            stats = pstats.Stats(profiler)
            def rows(index):
                ordered = sorted(stats.stats.items(), key=lambda item: item[1][index], reverse=True)[:40]
                return [{"file": Path(key[0]).name, "line": key[1], "function": key[2],
                         "primitive_calls": value[0], "total_calls": value[1],
                         "self_seconds": value[2], "cumulative_seconds": value[3]}
                        for key, value in ordered]
            attempt.update(total_calls=stats.total_calls, top_self=rows(2), top_cumulative=rows(3))
        except Exception as exc:
            # Diagnostics must not replace a production exception or verdict.
            attempt["profile_error"] = type(exc).__name__
        if "evidence_report" in locals():
            attempt["evidence_profile_reuse"] = evidence_report
        if "registry_report" in locals():
            attempt["technology_registry_preparation"] = registry_report
        report["attempts"].append(attempt)
