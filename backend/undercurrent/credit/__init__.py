"""Portfolios of loans, read from published filings or from a person's own files.

Reading order: ``sec`` fetches published files, ``reading`` turns source lines into positions, ``generic`` does so for
lenders nobody has studied by hand, ``ingest`` stores and reconciles them, ``library`` holds the lenders that ship with the
application, ``views`` answers the questions of the interface, ``scenario`` applies stated assumptions.
"""

PARSER_VERSION = "2.0"

WHITEHORSE = "1552198"
