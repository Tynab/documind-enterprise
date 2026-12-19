def escape_like(value: str) -> str:
    """Make %, _ and \\ literal in a LIKE/ILIKE pattern (use with escape="\\\\")."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
