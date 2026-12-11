from __future__ import annotations

import argparse
import contextlib
import json
import logging
import re
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TypedDict

import pymupdf

from biblia_app.domain.models import BookCode, PassageSegment
from biblia_app.domain.reference_parser import parse_reference_expression

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("build_assets")

_DAY_LINE_RE = re.compile(r"^Dia\s+(\d+)(?:\s+(.*))?$")

CANONICAL_BOOKS: tuple[tuple[BookCode, str, int], ...] = (
    ("GEN", "Gênesis", 50), ("EXO", "Êxodo", 40), ("LEV", "Levítico", 27),
    ("NUM", "Números", 36), ("DEU", "Deuteronômio", 34), ("JOS", "Josué", 24),
    ("JDG", "Juízes", 21), ("RUT", "Rute", 4), ("1SA", "1 Samuel", 31),
    ("2SA", "2 Samuel", 24), ("1KI", "1 Reis", 22), ("2KI", "2 Reis", 25),
    ("1CH", "1 Crônicas", 29), ("2CH", "2 Crônicas", 36), ("EZR", "Esdras", 10),
    ("NEH", "Neemias", 13), ("EST", "Ester", 10), ("JOB", "Jó", 42),
    ("PSA", "Salmos", 150), ("PRO", "Provérbios", 31), ("ECC", "Eclesiastes", 12),
    ("SNG", "Cantares", 8), ("ISA", "Isaías", 66), ("JER", "Jeremias", 52),
    ("LAM", "Lamentações", 5), ("EZK", "Ezequiel", 48), ("DAN", "Daniel", 12),
    ("HOS", "Oséias", 14), ("JOL", "Joel", 3), ("AMO", "Amós", 9),
    ("OBA", "Obadias", 1), ("JON", "Jonas", 4), ("MIC", "Miquéias", 7),
    ("NAM", "Naum", 3), ("HAB", "Habacuque", 3), ("ZEP", "Sofonias", 3),
    ("HAG", "Ageu", 2), ("ZEC", "Zacarias", 14), ("MAL", "Malaquias", 4),
    ("MAT", "Mateus", 28), ("MRK", "Marcos", 16), ("LUK", "Lucas", 24),
    ("JHN", "João", 21), ("ACT", "Atos", 28), ("ROM", "Romanos", 16),
    ("1CO", "1 Coríntios", 16), ("2CO", "2 Coríntios", 13), ("GAL", "Gálatas", 6),
    ("EPH", "Efésios", 6), ("PHP", "Filipenses", 4), ("COL", "Colossenses", 4),
    ("1TH", "1 Tessalonicenses", 5), ("2TH", "2 Tessalonicenses", 3),
    ("1TI", "1 Timóteo", 6), ("2TI", "2 Timóteo", 4), ("TIT", "Tito", 3),
    ("PHM", "Filemom", 1), ("HEB", "Hebreus", 13), ("JAS", "Tiago", 5),
    ("1PE", "1 Pedro", 5), ("2PE", "2 Pedro", 3), ("1JN", "1 João", 5),
    ("2JN", "2 João", 1), ("3JN", "3 João", 1), ("JUD", "Judas", 1),
    ("REV", "Apocalipse", 22),
)


class RawVerseJSON(TypedDict):
    verse: int
    text: str


class RawChapterJSON(TypedDict):
    chapter: int
    verses: list[RawVerseJSON]


class RawBibleBookJSON(TypedDict):
    name: str
    chapters: list[RawChapterJSON]


class RawBibleRootJSON(TypedDict):
    translation: str
    books: list[RawBibleBookJSON]


@dataclass(frozen=True, slots=True)
class SerializedPlanDay:
    day: int
    raw_reference: str
    segments: list[PassageSegment]


def extract_chronological_lines_from_pdf(pdf_path: Path) -> list[tuple[int, str]]:
    """Extrai entradas 'Dia N ...' respeitando a leitura de 2 colunas por página."""
    ordered_lines: list[str] = []

    with pymupdf.open(pdf_path) as doc:  # type: ignore[no-untyped-call]
        for page in doc:
            mid_x = page.rect.width / 2.0
            page_dict = page.get_text("dict")
            left_lines: list[tuple[int, float, str]] = []
            right_lines: list[tuple[int, float, str]] = []

            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    x0, y0, _, _ = line["bbox"]
                    text = "".join(span["text"] for span in line["spans"]).strip()
                    if not text or text.startswith("Plano de Leitura Cronológica"):
                        continue
                    item = (round(float(y0) / 4.0), float(x0), text)
                    if x0 < mid_x:
                        left_lines.append(item)
                    else:
                        right_lines.append(item)

            left_lines.sort(key=lambda item: (item[0], item[1]))
            right_lines.sort(key=lambda item: (item[0], item[1]))
            ordered_lines.extend(item[2] for item in left_lines)
            ordered_lines.extend(item[2] for item in right_lines)

    entries: list[tuple[int, str]] = []
    started = False
    for line in ordered_lines:
        match = _DAY_LINE_RE.match(line)
        if match:
            started = True
            inline_ref = (match.group(2) or "").strip()
            entries.append((int(match.group(1)), inline_ref))
        elif started and entries:
            prev_day, prev_ref = entries[-1]
            joined = f"{prev_ref} {line}".strip() if prev_ref else line
            entries[-1] = (prev_day, joined)

    return entries

def normalize_chronological_entries(raw_entries: list[tuple[int, str]]) -> list[SerializedPlanDay]:
    """Corrige a duplicação do Dia 343 no PDF original e valida 365 dias exatos."""
    if len(raw_entries) != 365:
        raise RuntimeError(f"Esperado 365 registros no PDF, encontrado: {len(raw_entries)}")

    normalized: list[SerializedPlanDay] = []
    for expected_day, (pdf_day, raw_ref) in enumerate(raw_entries, start=1):
        if pdf_day != expected_day:
            logger.warning(
                "Correção de numeração do PDF aplicada: 'Dia %d' (%s) -> Dia %d",
                pdf_day,
                raw_ref,
                expected_day,
            )
        segments = parse_reference_expression(raw_ref)
        normalized.append(
            SerializedPlanDay(
                day=expected_day,
                raw_reference=raw_ref,
                segments=list(segments),
            )
        )
    return normalized


def build_bible_sqlite(bible_json_path: Path, output_db_path: Path) -> None:
    """Compila JSON da Bíblia Livre (scrollmapper) em SQLite + índice FTS5."""
    root: RawBibleRootJSON = json.loads(bible_json_path.read_text(encoding="utf-8"))
    raw_books = root["books"]
    if len(raw_books) != 66:
        raise ValueError(f"Esperado 66 livros no JSON bíblico, encontrado: {len(raw_books)}")

    if output_db_path.exists():
        output_db_path.unlink()
    output_db_path.parent.mkdir(parents=True, exist_ok=True)

    with contextlib.closing(sqlite3.connect(output_db_path)) as conn:
        with conn:
            conn.executescript(
                """
                PRAGMA journal_mode = OFF;
                PRAGMA synchronous = OFF;

                CREATE TABLE books (
                    book_order INTEGER PRIMARY KEY,
                    book_code TEXT UNIQUE NOT NULL,
                    book_name TEXT NOT NULL,
                    testament TEXT NOT NULL CHECK (testament IN ('AT', 'NT')),
                    chapters_count INTEGER NOT NULL
                );

                CREATE TABLE verses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_code TEXT NOT NULL,
                    book_name TEXT NOT NULL,
                    chapter INTEGER NOT NULL,
                    verse INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    UNIQUE (book_code, chapter, verse)
                );

                CREATE INDEX idx_verses_lookup ON verses (book_code, chapter, verse);

                CREATE VIRTUAL TABLE verses_fts USING fts5(
                    book_code UNINDEXED,
                    book_name UNINDEXED,
                    chapter UNINDEXED,
                    verse UNINDEXED,
                    text,
                    content='verses',
                    content_rowid='id',
                    tokenize='unicode61 remove_diacritics 2'
                );
                """
            )

            for idx, ((book_code, pt_name, _), book_data) in enumerate(
                zip(CANONICAL_BOOKS, raw_books, strict=True), start=1
            ):
                testament = "AT" if idx <= 39 else "NT"
                chapters = book_data["chapters"]
                conn.execute(
                    "INSERT INTO books "
                    "(book_order, book_code, book_name, testament, chapters_count) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (idx, book_code, pt_name, testament, len(chapters)),
                )
                verse_rows: list[tuple[str, str, int, int, str]] = []
                for chap_data in chapters:
                    chap_num = int(chap_data["chapter"])
                    for verse_data in chap_data["verses"]:
                        verse_num = int(verse_data["verse"])
                        verse_text = str(verse_data["text"]).strip()
                        verse_rows.append((book_code, pt_name, chap_num, verse_num, verse_text))

                conn.executemany(
                    "INSERT INTO verses (book_code, book_name, chapter, verse, text) "
                    "VALUES (?, ?, ?, ?, ?)",
                    verse_rows,
                )

            conn.execute("INSERT INTO verses_fts(verses_fts) VALUES('rebuild')")
        conn.execute("VACUUM")
    logger.info("Banco SQLite compilado com sucesso: %s", output_db_path)

def generate_balanced_sequential_plan(db_path: Path) -> list[SerializedPlanDay]:
    """Distribui os 1.189 capítulos canônicos em 365 dias equilibrados por versículos."""
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT v.book_code, b.book_name, v.chapter, COUNT(*) AS verse_count
            FROM verses v
            JOIN books b ON b.book_code = v.book_code
            GROUP BY v.book_code, v.chapter
            ORDER BY b.book_order ASC, v.chapter ASC
            """
        ).fetchall()

    total_verses = sum(int(r[3]) for r in rows)
    days: list[SerializedPlanDay] = []
    idx = 0
    accumulated_verses = 0

    for day in range(1, 366):
        future_days = 365 - day
        target_cumulative = (total_verses * day) / 365.0
        day_chapters: list[tuple[BookCode, str, int]] = []

        while idx < len(rows):
            if day < 365 and day_chapters and (len(rows) - idx) <= future_days:
                break
            b_code, b_name, chap, v_count = rows[idx]
            if (
                day < 365
                and day_chapters
                and (accumulated_verses + v_count - target_cumulative)
                > (target_cumulative - accumulated_verses)
            ):
                break
            day_chapters.append((str(b_code), str(b_name), int(chap)))
            accumulated_verses += int(v_count)
            idx += 1
            if day < 365 and accumulated_verses >= target_cumulative:
                break

        segments: list[PassageSegment] = []
        ref_parts: list[str] = []
        i = 0
        while i < len(day_chapters):
            b_code, b_name, start_c = day_chapters[i]
            end_c = start_c
            while (
                i + 1 < len(day_chapters)
                and day_chapters[i + 1][0] == b_code
                and day_chapters[i + 1][2] == end_c + 1
            ):
                i += 1
                end_c = day_chapters[i][2]
            segments.append(PassageSegment(b_code, start_c, None, end_c, None))
            if start_c == end_c:
                ref_parts.append(f"{b_name} {start_c}")
            else:
                ref_parts.append(f"{b_name} {start_c}-{end_c}")
            i += 1

        days.append(
            SerializedPlanDay(
                day=day,
                raw_reference="; ".join(ref_parts),
                segments=segments,
            )
        )

    if idx != len(rows):
        raise RuntimeError(f"Capítulos não alocados no plano sequencial: {len(rows) - idx}")
    return days

def audit_plan_against_db(
    plan_name: str, plan_days: list[SerializedPlanDay], db_path: Path
) -> None:
    """Garante que todas as referências existem no SQLite e cobrem os 66 livros."""
    covered_books: set[str] = set()
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        for entry in plan_days:
            for seg in entry.segments:
                covered_books.add(seg.book_code)
                for chap in seg.covered_chapters:
                    v_start = (
                        seg.start_verse
                        if (chap == seg.start_chapter and seg.start_verse is not None)
                        else 1
                    )
                    v_end = (
                        seg.end_verse
                        if (chap == seg.end_chapter and seg.end_verse is not None)
                        else 999
                    )
                    row = conn.execute(
                        "SELECT COUNT(*) FROM verses "
                        "WHERE book_code = ? AND chapter = ? AND verse BETWEEN ? AND ?",
                        (seg.book_code, chap, v_start, v_end),
                    ).fetchone()
                    if row is None or int(row[0]) == 0:
                        raise AssertionError(
                            f"[{plan_name}] Dia {entry.day}: trecho inválido "
                            f"{seg.book_code} {chap}:{v_start}-{v_end} ('{entry.raw_reference}')"
                        )

    if len(covered_books) != 66:
        missing = {b[0] for b in CANONICAL_BOOKS} - covered_books
        raise AssertionError(f"[{plan_name}] Livros ausentes do plano: {sorted(missing)}")
    logger.info("[%s] Auditoria 100%% aprovada: 365 dias e 66/66 livros validados!", plan_name)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compila SQLite e planos validados de 365 dias.")
    parser.add_argument(
        "--pdf", type=Path, required=True, help="Caminho para plano_leitura_cronologica.pdf"
    )
    parser.add_argument(
        "--bible-json", type=Path, required=True, help="JSON da Bíblia Livre (66 livros)"
    )
    parser.add_argument("--out-dir", type=Path, default=Path("assets"), help="Diretório de saída")
    args = parser.parse_args()

    db_path = args.out_dir / "bible_blivre.db"
    plans_dir = args.out_dir / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)

    build_bible_sqlite(args.bible_json, db_path)

    raw_chrono = extract_chronological_lines_from_pdf(args.pdf)
    chrono_plan = normalize_chronological_entries(raw_chrono)
    seq_plan = generate_balanced_sequential_plan(db_path)

    audit_plan_against_db("cronologico", chrono_plan, db_path)
    audit_plan_against_db("sequencial", seq_plan, db_path)

    (plans_dir / "cronologico.json").write_text(
        json.dumps([asdict(d) for d in chrono_plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (plans_dir / "sequencial.json").write_text(
        json.dumps([asdict(d) for d in seq_plan], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("Assets gerados com sucesso em %s", args.out_dir)


if __name__ == "__main__":
    main()
