"""Real public-credit data: SEC filings by business development companies.

This package is separate from the synthetic sandbox on purpose. It has its own database file, its own tables and its own
API prefix, and nothing in it imports the synthetic world. A figure shown in the real workspace can therefore only come
from a record stored here.

Reading order: ``sec`` fetches published files, ``reading`` turns source lines into positions, ``ingest`` stores and
reconciles them, ``views`` answers the questions of the interface, ``scenario`` applies stated assumptions.
"""

PARSER_VERSION = "1.0"

WHITEHORSE = "1552198"
