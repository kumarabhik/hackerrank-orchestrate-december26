"""Exact allocation solver (D5): scipy.optimize.milp (HiGHS)."""
from .flags import FLAG_ABOVE_HISTORY, history_ratio, rationale_flags
from .milp import NonOptimalError, solve_rows

__all__ = ["solve_rows", "NonOptimalError", "FLAG_ABOVE_HISTORY", "history_ratio", "rationale_flags"]
# solver.allocate (plan_request, fundable, kind, ...) is imported explicitly by callers; it needs scipy at import.
