"""Additive, traceable architecture and history enrichments for release 0.5.6 map stations.

Reads exclusively from frozen release 0.5.6 and already-cached local files.
Never modifies release artifacts, never substitutes existing claims, never
queries Wikimedia/external APIs, and never treats P571, P729, establishment,
census, designation, or lens manufacture years as canonical first lighting.
"""

RELEASE_VERSION = "0.5.6"
SCHEMA_VERSION = "1.0.0"
