"""Local-only stand-ins for the recommendation pipeline.

Nothing in this package is used unless DEV_AUTH, DEV_FIXTURES or DEV_LLM=mock
is set, and Config.from_env refuses those switches on a production-shaped
process.
"""
