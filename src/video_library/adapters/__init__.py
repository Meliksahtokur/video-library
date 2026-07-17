"""Replaceable providers.

Nothing in this package knows the schema, idempotency, or the taxonomy. That is
the whole point of the boundary (ADR-0006): these are tools, and the core is the
part that distrusts them.
"""
