from __future__ import annotations

import re
import unicodedata

from biblia_app.domain.models import BookCode, PassageSegment

# Mapeamento canônico (OSIS-like) para evitar divergências de grafia e acentuação
BOOK_ALIASES: dict[str, BookCode] = {
    "genesis": "GEN",
    "exodo": "EXO",
    "levitico": "LEV",
    "numeros": "NUM",
    "deuteronomio": "DEU",
    "josue": "JOS",
    "juizes": "JDG",
    "rute": "RUT",
    "1samuel": "1SA",
    "2samuel": "2SA",
    "1reis": "1KI",
    "2reis": "2KI",
    "1cronicas": "1CH",
    "2cronicas": "2CH",
    "esdras": "EZR",
    "neemias": "NEH",
    "ester": "EST",
    "jo": "JOB",
    "salmo": "PSA",
    "salmos": "PSA",
    "proverbios": "PRO",
    "eclesiastes": "ECC",
    "cantares": "SNG",
    "isaias": "ISA",
    "jeremias": "JER",
    "lamentacoes": "LAM",
    "ezequiel": "EZK",
    "daniel": "DAN",
    "oseias": "HOS",
    "joel": "JOL",
    "amos": "AMO",
    "obadias": "OBA",
    "jonas": "JON",
    "miqueias": "MIC",
    "naum": "NAM",
    "habacuque": "HAB",
    "sofonias": "ZEP",
    "ageu": "HAG",
    "zacarias": "ZEC",
    "malaquias": "MAL",
    "mateus": "MAT",
    "marcos": "MRK",
    "lucas": "LUK",
    "joao": "JHN",
    "atos": "ACT",
    "romanos": "ROM",
    "1corintios": "1CO",
    "2corintios": "2CO",
    "galatas": "GAL",
    "efesios": "EPH",
    "filipenses": "PHP",
    "colossenses": "COL",
    "1tessalonicenses": "1TH",
    "2tessalonicenses": "2TH",
    "1timoteo": "1TI",
    "2timoteo": "2TI",
    "tito": "TIT",
    "filemon": "PHM",
    "hebreus": "HEB",
    "tiago": "JAS",
    "1pedro": "1PE",
    "2pedro": "2PE",
    "1joao": "1JN",
    "2joao": "2JN",
    "3joao": "3JN",
    "judas": "JUD",
    "apocalipse": "REV",
}

_BOOK_PREFIX_RE = re.compile(r"^\s*([1-3]?\s*[A-Za-zÀ-ÿ]{2,})(?:\s+(.*))?$")
_RANGE_RE = re.compile(
    r"^\s*(\d+)(?::(\d+))?(?:\s*(?:-|a)\s*(\d+)(?::(\d+))?)?\s*$",
    flags=re.IGNORECASE,
)


def _normalize_book_key(raw_name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", raw_name)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", "", ascii_only).lower()


def resolve_book_code(raw_name: str) -> BookCode:
    key = _normalize_book_key(raw_name)
    if key not in BOOK_ALIASES:
        raise ValueError(f"Livro bíblico desconhecido: {raw_name!r}")
    return BOOK_ALIASES[key]


def parse_reference_expression(raw_reference: str) -> tuple[PassageSegment, ...]:
    """
    Converte expressões do plano em segmentos normalizados.
    Suporta vírgulas, ponto e vírgula, herança de livro e intervalos com '-' ou 'a'.
    """
    segments: list[PassageSegment] = []
    current_book: BookCode | None = None

    for block in raw_reference.split(";"):
        block = block.strip()
        if not block:
            continue

        for raw_token in block.split(","):
            token = raw_token.strip()
            if not token:
                continue

            book_match = _BOOK_PREFIX_RE.match(token)
            if book_match:
                current_book = resolve_book_code(book_match.group(1))
                rest = (book_match.group(2) or "").strip()
                if not rest:
                    segments.append(PassageSegment(current_book, 1, None, 1, None))
                    continue
                token = rest

            if current_book is None:
                raise ValueError(f"Referência sem livro inicial: {token!r}")

            segments.append(_parse_range_token(current_book, token))

    if not segments:
        raise ValueError(f"Nenhum segmento extraído de: {raw_reference!r}")
    return tuple(segments)


def _parse_range_token(book_code: BookCode, token: str) -> PassageSegment:
    match = _RANGE_RE.match(token)
    if not match:
        raise ValueError(f"Token de intervalo inválido para {book_code}: {token!r}")

    c1_s, v1_s, n2_s, v2_s = match.groups()
    c1 = int(c1_s)
    v1 = int(v1_s) if v1_s is not None else None

    if n2_s is None:
        return PassageSegment(book_code, c1, v1, c1, v1)

    n2 = int(n2_s)
    if v2_s is not None:
        return PassageSegment(book_code, c1, v1 if v1 is not None else 1, n2, int(v2_s))

    if v1 is not None:
        return PassageSegment(book_code, c1, v1, c1, n2)

    return PassageSegment(book_code, c1, None, n2, None)
