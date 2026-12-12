from __future__ import annotations

from enum import StrEnum


class PaperTheme(StrEnum):
    LIGHT = "Claro"
    SEPIA = "Sépia"
    DARK = "Escuro"


_PAPER_PALETTES: dict[PaperTheme, tuple[str, str, str]] = {
    PaperTheme.LIGHT: ("#FAF8F5", "#1F2421", "#2D6A4F"),
    PaperTheme.SEPIA: ("#F4ECD8", "#3B2F2F", "#8B5E34"),
    PaperTheme.DARK: ("#181A1B", "#E6E4DD", "#52B788"),
}


def build_reader_css(font_size_px: int, paper: PaperTheme) -> str:
    bg, fg, accent = _PAPER_PALETTES[paper]
    return f"""
    <style>
      .bible-reader-box {{
        max-width: 68ch;
        margin: 0 auto;
        padding: 1.5rem 1.75rem;
        background-color: {bg};
        color: {fg};
        border-radius: 12px;
        border: 1px solid rgba(128, 128, 128, 0.18);
        font-size: {font_size_px}px;
        line-height: 1.68;
      }}
      .bible-chapter-title {{
        color: {accent};
        font-size: 1.25em;
        font-weight: 700;
        margin-top: 1.35rem;
        margin-bottom: 0.75rem;
      }}
      .bible-chapter-title:first-child {{
        margin-top: 0;
      }}
      .verse-line {{
        display: flex;
        align-items: baseline;
        gap: 0.65rem;
        margin: 0 0 0.55rem 0;
      }}
      .verse-num {{
        color: {accent};
        font-size: 0.78em;
        font-weight: 700;
        min-width: 1.65rem;
        text-align: right;
        flex-shrink: 0;
        opacity: 0.85;
        user-select: none;
      }}
      .verse-text {{
        flex: 1;
      }}
      .books-grid {{
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(68px, 1fr));
        gap: 6px;
        margin-bottom: 1rem;
      }}
      .book-tile {{
        padding: 6px 4px;
        border-radius: 6px;
        text-align: center;
        font-size: 0.78rem;
        font-weight: 600;
        border: 1px solid rgba(0, 0, 0, 0.08);
      }}
    </style>
    """
