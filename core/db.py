"""Raw MySQL access for the whole project.

Every query the app runs goes through these helpers. Values are always passed as
parameters (%s placeholders), never formatted into the SQL string, so user input is
escaped by the MySQL driver. A literal % in SQL must be written as %%.
"""
import datetime
import enum

from django.conf import settings
from django.db import connection


class Row(dict):
    """One result row. Read columns as row["amount"] or row.amount; row.pk is row.id."""

    def __getattr__(self, name):
        try:
            return self["id" if name == "pk" else name]
        except KeyError:
            raise AttributeError(name) from None


def _to_python(value):
    # MySQL DATETIME columns hold UTC without a zone; make them timezone-aware.
    if isinstance(value, datetime.datetime) and settings.USE_TZ and value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value


def _to_db(params):
    return [p.value if isinstance(p, enum.Enum) else p for p in params]


def fetch_all(sql, params=()):
    """Run a SELECT and return every row as a Row."""
    with connection.cursor() as cursor:
        cursor.execute(sql, _to_db(params))
        columns = [col[0] for col in cursor.description]
        return [Row(zip(columns, map(_to_python, values))) for values in cursor.fetchall()]


def fetch_one(sql, params=()):
    """Run a SELECT and return the first row, or None."""
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


def fetch_value(sql, params=()):
    """Run a SELECT and return the first column of the first row, or None."""
    with connection.cursor() as cursor:
        cursor.execute(sql, _to_db(params))
        row = cursor.fetchone()
        return _to_python(row[0]) if row else None


def execute(sql, params=()):
    """Run an INSERT / UPDATE / DELETE. Returns the new row's id for an INSERT."""
    with connection.cursor() as cursor:
        cursor.execute(sql, _to_db(params))
        return cursor.lastrowid


def placeholders(values):
    """'%s, %s, %s' for an IN (...) list."""
    return ", ".join(["%s"] * len(values))
