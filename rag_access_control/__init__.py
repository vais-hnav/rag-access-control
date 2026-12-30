"""Document-level authorization for retrieval-augmented generation."""

from ._model import ConsentRequired, ModelError
from .answers import Answer, answer
from .index import Index
from .models import Chunk, Hit, Policy, Principal

__all__ = [
    "Answer",
    "Chunk",
    "Hit",
    "Index",
    "ConsentRequired",
    "ModelError",
    "Policy",
    "Principal",
    "answer",
]
