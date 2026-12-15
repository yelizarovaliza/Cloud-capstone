
import sqlite3
from pathlib import Path
from threading import RLock

from app.core.config import settings
from app.schemas.table import TableDefinition


class TableRegistry:
    """SQLite-backed registry of table definitions."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = str(db_path) if db_path is not None else ":memory:"
        self._lock = RLock()

        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = sqlite3.connect(
            self._db_path,
            timeout=10,
            check_same_thread=False,
        )

        self._initialize()

    def _initialize(self) -> None:
        with self._lock:
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS table_definitions (
                    name TEXT PRIMARY KEY,
                    definition_json TEXT NOT NULL
                )
                """
            )
            self._connection.commit()

    def register(self, table: TableDefinition) -> bool:
        """Persist a table if its name is not already used."""
        with self._lock:
            try:
                self._connection.execute(
                    """
                    INSERT INTO table_definitions (name, definition_json)
                    VALUES (?, ?)
                    """,
                    (
                        table.name,
                        table.model_dump_json(by_alias=True),
                    ),
                )
                self._connection.commit()
            except sqlite3.IntegrityError:
                self._connection.rollback()
                return False

        return True

    def get(self, table_name: str) -> TableDefinition | None:
        """Return a persisted table definition or None."""
        with self._lock:
            row = self._connection.execute(
                """
                SELECT definition_json
                FROM table_definitions
                WHERE name = ?
                """,
                (table_name,),
            ).fetchone()

        if row is None:
            return None

        return TableDefinition.model_validate_json(row[0])

    def clear(self) -> None:
        """Remove all registered table definitions."""
        with self._lock:
            self._connection.execute("DELETE FROM table_definitions")
            self._connection.commit()


table_registry = TableRegistry(settings.table_registry_db_path)
