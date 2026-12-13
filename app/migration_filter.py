"""Tells Alembic to look only at our own tables.

The PostGIS Docker image adds dozens of helper tables (for example the tiger geocoder).
Without this filter Alembic would think they are leftovers and try to drop them.
"""

from app.db import Base


def include_object(obj, name, type_, reflected, compare_to) -> bool:
    if type_ == "table":
        return not reflected or name in Base.metadata.tables
    table = getattr(obj, "table", None)  # indexes and constraints belong to a table
    if table is not None and reflected:
        return table.name in Base.metadata.tables
    return True
