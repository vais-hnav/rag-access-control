"""Validate and normalize embeddings before writing them to SQLite."""

import math
import struct
from collections.abc import Iterable


def unit_vector(vector: Iterable[float], dimensions: int) -> tuple[float, ...]:
    if isinstance(vector, (str, bytes)):
        raise TypeError("expected a vector of numbers")
    values = tuple(float(value) for value in vector)
    if len(values) != dimensions:
        raise ValueError(f"expected a vector of length {dimensions}")
    length = math.hypot(*values)
    if not math.isfinite(length) or length == 0:
        raise ValueError("embedding must have a finite, nonzero norm")
    return tuple(value / length for value in values)


def encode(vector: Iterable[float], dimensions: int) -> bytes:
    return struct.pack(f"<{dimensions}d", *unit_vector(vector, dimensions))
