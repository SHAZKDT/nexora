"""Versioned prompt templates. Changing a prompt's text means bumping its version, so stored
results record exactly which prompt produced them (and cached results are not reused across
versions)."""
