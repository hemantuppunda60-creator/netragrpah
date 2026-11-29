"""MongoDB collection names and index definitions.

Collections are created lazily on first use; indexes are created at startup in M-4.
"""

from __future__ import annotations

# Collection name constants (defined once, used everywhere)
PARSED_DOCUMENTS = "parsed_documents"
EXTRACTION_RESULTS = "extraction_results"
INGEST_LOGS = "ingest_logs"
