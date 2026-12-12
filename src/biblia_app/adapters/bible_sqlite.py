from __future__ import annotations

import contextlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from biblia_app.domain.models import BookCode, DailyPlanEntry, PassageSegment, Verse

_FTS_TOKEN_RE = re.compile(r"[0-9A-Za-zÀ-ÿ]+")


@dataclass(frozen=True, slots=True)
class BookInfo:
    book_order: int
    book_code: BookCode
    book_name: str
    testament: str
    chapters_count: int


class SQLiteBibleRepository:
    def __init__(self, db_path: Path) -> None:
        if not db_path.exists():
            raise FileNotFoundError(f"Banco bíblico não encontrado: {db_path}")
        self._uri = f"{db_path.resolve().as_uri()}?mode=ro"

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def list_books(self) -> list[BookInfo]:
        sql = """
            SELECT book_order, book_code, book_name, testament, chapters_count
            FROM books
            ORDER BY book_order ASC
        """
        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(sql).fetchall()
        return [
            BookInfo(
                book_order=int(row["book_order"]),
                book_code=str(row["book_code"]),
                book_name=str(row["book_name"]),
                testament=str(row["testament"]),
                chapters_count=int(row["chapters_count"]),
            )
            for row in rows
        ]

    def get_segment_verses(self, segment: PassageSegment) -> list[Verse]:
        start_key = segment.start_chapter * 1000 + (segment.start_verse or 1)
        end_key = segment.end_chapter * 1000 + (segment.end_verse or 999)
        sql = """
            SELECT book_code, book_name, chapter, verse, text
            FROM verses
            WHERE book_code = ?
              AND chapter BETWEEN ? AND ?
              AND (chapter * 1000 + verse) BETWEEN ? AND ?
            ORDER BY chapter ASC, verse ASC
        """
        params = (
            segment.book_code,
            segment.start_chapter,
            segment.end_chapter,
            start_key,
            end_key,
        )
        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_verse(row) for row in rows]

    def get_entry_verses(self, entry: DailyPlanEntry) -> list[Verse]:
        verses: list[Verse] = []
        for segment in entry.segments:
            verses.extend(self.get_segment_verses(segment))
        return verses

    def get_chapter_verses(self, book_code: BookCode, chapter: int) -> list[Verse]:
        sql = """
            SELECT book_code, book_name, chapter, verse, text
            FROM verses
            WHERE book_code = ? AND chapter = ?
            ORDER BY verse ASC
        """
        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(sql, (book_code, chapter)).fetchall()
        return [self._row_to_verse(row) for row in rows]

    @staticmethod
    def _build_fts_query(query: str) -> str | None:
        tokens = _FTS_TOKEN_RE.findall(query)
        if not tokens:
            return None
        return " ".join(f'"{tok}"' for tok in tokens)

    def count_search_verses(self, query: str, testament: str | None = None) -> int:
        fts_query = self._build_fts_query(query)
        if fts_query is None:
            return 0

        if testament in ("AT", "NT"):
            sql = """
                SELECT COUNT(*)
                FROM verses_fts f
                JOIN books b ON b.book_code = f.book_code
                WHERE verses_fts MATCH ? AND b.testament = ?
            """
            params: tuple[str, ...] = (fts_query, testament)
        else:
            sql = "SELECT COUNT(*) FROM verses_fts WHERE verses_fts MATCH ?"
            params = (fts_query,)

        with contextlib.closing(self._connect()) as conn:
            row = conn.execute(sql, params).fetchone()
        return int(row[0]) if row is not None else 0

    def search_verses(
        self,
        query: str,
        testament: str | None = None,
        limit: int | None = 50,
        offset: int = 0,
    ) -> list[Verse]:
        fts_query = self._build_fts_query(query)
        if fts_query is None:
            return []

        limit_val = -1 if limit is None else limit
        if testament in ("AT", "NT"):
            sql = """
                SELECT f.book_code, f.book_name, f.chapter, f.verse, f.text
                FROM verses_fts f
                JOIN books b ON b.book_code = f.book_code
                WHERE verses_fts MATCH ? AND b.testament = ?
                ORDER BY b.book_order ASC, f.chapter ASC, f.verse ASC
                LIMIT ? OFFSET ?
            """
            params: tuple[str | int, ...] = (fts_query, testament, limit_val, offset)
        else:
            sql = """
                SELECT f.book_code, f.book_name, f.chapter, f.verse, f.text
                FROM verses_fts f
                JOIN books b ON b.book_code = f.book_code
                WHERE verses_fts MATCH ?
                ORDER BY b.book_order ASC, f.chapter ASC, f.verse ASC
                LIMIT ? OFFSET ?
            """
            params = (fts_query, limit_val, offset)

        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_verse(row) for row in rows]

    @staticmethod
    def _row_to_verse(row: sqlite3.Row) -> Verse:
        return Verse(
            book_code=str(row["book_code"]),
            book_name=str(row["book_name"]),
            chapter=int(row["chapter"]),
            verse=int(row["verse"]),
            text=str(row["text"]),
        )
