"""Entity and relation extraction package."""

from app.pipeline.extract.ner import extract_entities
from app.pipeline.extract.relations import extract_relations, extract_structured_edges

__all__ = ["extract_entities", "extract_relations", "extract_structured_edges"]
