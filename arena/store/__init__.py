"""Database abstraction layer for OAAP Arena."""

from arena.store.base import MatchStore
from arena.store.sqlite import SqliteStore
from arena.config import use_postgres


def create_store() -> MatchStore:
    if use_postgres():
        from arena.store.postgres import PostgresStore
        return PostgresStore()
    return SqliteStore()
