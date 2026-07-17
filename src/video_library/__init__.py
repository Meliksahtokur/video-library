"""video-library: a caption library engine.

The core owns the taxonomy mechanism, provenance, and idempotency/state. Scrape
adapters and the LLM are replaceable tools behind protocols — the core is the
part that distrusts them (ADR-0006).
"""

__version__ = "0.1.0"
