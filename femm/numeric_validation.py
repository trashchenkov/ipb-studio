"""Strict JSON comparison with a small tolerance for floating-point roundoff.

Re-identifying complex currents on another CPU can change the final bit.
This is an input/replay comparison, not a physical acceptance tolerance.
Dictionary keys, array lengths and nonnumeric values must still match.
"""
import math


def same_numeric(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_numeric(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same_numeric(x, y) for x, y in zip(a, b))
    if type(a) in (int, float) and type(b) in (int, float):
        return (math.isfinite(a) and math.isfinite(b) and
                math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-15))
    # In Python True == 1, but they represent different JSON parameter types.
    return type(a) is type(b) and type(a) in (bool, str, type(None)) and a == b
