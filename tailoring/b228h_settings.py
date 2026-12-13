"""Joint search settings shared by the fit lifecycle and its controls."""
from __future__ import annotations

LEGACY_LIMITS = {"balanced": 9, "thorough": 15}
COMPLETE_BUDGETS = {
    "balanced": (9, 20, 120),
    "thorough": (15, 50, 300),
    "extended": (50, 200, 900),
}
EFFORTS = ("fast", "balanced", "thorough", "extended", "custom")
CUSTOM_MAXIMUM = 200


def joint_budget(effort, *, complete=False, custom_limit=None):
    """Use the historical caps until the complete search is explicitly selected."""
    if effort not in EFFORTS:
        raise ValueError("Unsupported joint optimization effort.")
    if effort == "fast":
        return 0, 0, None
    if effort == "custom":
        if type(custom_limit) is not int or not 1 <= custom_limit <= CUSTOM_MAXIMUM:
            raise ValueError(f"Custom joint requests must be an integer from 1 to {CUSTOM_MAXIMUM}.")
        return min(15, custom_limit), custom_limit, min(900, max(60, custom_limit * 6))
    if effort == "extended" or complete:
        return COMPLETE_BUDGETS[effort]
    limit = LEGACY_LIMITS[effort]
    return limit, limit, None

