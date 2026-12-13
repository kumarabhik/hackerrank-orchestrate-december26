"""Validator (S3): invariants 1-10 of docs/DESIGN.md section 3."""
from .checks import CHECKS, CheckResult, record_date, validate_file, validate_row

__all__ = ["CHECKS", "CheckResult", "validate_row", "validate_file", "record_date"]
