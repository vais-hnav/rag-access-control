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
    if not all(map(math.isfinite, values)) or not any(values):
        raise ValueError("embedding must be finite and nonzero")
    # Scaling first also handles very large and subnormal input coordinates.
    scale = max(map(abs, values))
    scaled = tuple(value / scale for value in values)
    length = math.hypot(*scaled)
    return tuple(value / length for value in scaled)


def encode(vector: Iterable[float], dimensions: int) -> bytes:
    return struct.pack(f"<{dimensions}d", *unit_vector(vector, dimensions))


def cosine(query: tuple[float, ...], encoded: bytes) -> float:
    """Both inputs are already normalized. Clamp floating-point roundoff."""
    stored = struct.unpack(f"<{len(query)}d", encoded)
    score = math.sumprod(query, stored)
    if not math.isfinite(score):
        raise ValueError("invalid stored vector")
    return max(-1.0, min(1.0, score))
