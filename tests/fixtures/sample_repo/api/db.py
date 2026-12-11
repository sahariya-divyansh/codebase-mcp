class Database:
    """Tiny in-memory table store."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict]] = {}

    def insert(self, table: str, row: dict) -> int:
        rows = self.tables.setdefault(table, [])
        rows.append(row)
        return len(rows)

    def fetch_one(self, table: str, row_id: int) -> dict | None:
        rows = self.tables.get(table, [])
        return rows[row_id - 1] if 0 < row_id <= len(rows) else None


def retry_with_backoff(fn, attempts: int = 3):
    """Call fn, retrying on ConnectionError with exponential backoff."""
    import time

    for i in range(attempts):
        try:
            return fn()
        except ConnectionError:
            time.sleep(2**i)
    raise ConnectionError("gave up")
