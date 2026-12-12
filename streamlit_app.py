from __future__ import annotations

import html
from pathlib import Path
from typing import Protocol
from urllib.parse import quote_plus

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from biblia_app.adapters.bible_sqlite import BookInfo, SQLiteBibleRepository
from biblia_app.adapters.local_store import (
    LocalProgressStore,
    LocalUserState,
    load_plan_entries,
    today_in_timezone,
)
from biblia_app.adapters.supabase_store import (
    AuthSession,
    CloudUserState,
    SupabaseProgressStore,
    sign_in_with_password,
    sign_up_with_password,
)
from biblia_app.domain.models import DailyPlanEntry, DayNumber, PlanType, Verse
from biblia_app.domain.progress import (
    BIBLE_DIVISIONS,
    calculate_streak,
    compute_book_completion,
    compute_expected_day,
    compute_recalibrated_start_date,
    estimate_reading_minutes,
    find_pending_days,
)
from biblia_app.ui.theme import PaperTheme, build_reader_css

LOGO_PATH = Path(__file__).resolve().parent / "assets" / "images" / "logo.png"
ROOT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = ROOT_DIR / "assets"
DB_PATH = ASSETS_DIR / "bible_blivre.db"
PLANS_DIR = ASSETS_DIR / "plans"
LOCAL_STATE_PATH = ROOT_DIR / ".local_data" / "user_state.json"

TIMEZONE_OPTIONS = (
    "America/Sao_Paulo",
    "America/Manaus",
    "America/Fortaleza",
    "America/Belem",
    "Europe/Lisbon",
    "UTC",
)


class ProgressStore(Protocol):
    def load(self) -> LocalUserState: ...
    def save(self, state: LocalUserState) -> None: ...
    def mark_day(self, state: LocalUserState, day: DayNumber) -> LocalUserState: ...
    def unmark_day(self, state: LocalUserState, day: DayNumber) -> LocalUserState: ...
    def save_reflection(
        self,
        state: LocalUserState,
        day: DayNumber,
        raw_reference: str,
        note_text: str,
    ) -> LocalUserState: ...
    def toggle_favorite(
        self, state: LocalUserState, reference_label: str, text: str
    ) -> LocalUserState: ...
    def reset_plan(
        self, state: LocalUserState, *, keep_reflections: bool = True
    ) -> LocalUserState: ...


@st.cache_resource
def get_bible_repo() -> SQLiteBibleRepository:
    return SQLiteBibleRepository(DB_PATH)


@st.cache_resource
def get_local_store() -> LocalProgressStore:
    return LocalProgressStore(LOCAL_STATE_PATH)


@st.cache_data
def get_plan_map(plan_type: PlanType) -> dict[int, DailyPlanEntry]:
    entries = load_plan_entries(PLANS_DIR, plan_type)
    return {entry.day: entry for entry in entries}


@st.cache_data
def get_books() -> list[BookInfo]:
    return get_bible_repo().list_books()


def _get_supabase_credentials() -> tuple[str, str] | None:
    try:
        url = str(st.secrets.get("SUPABASE_URL", "")).strip()
        key = str(st.secrets.get("SUPABASE_KEY", "")).strip()
    except StreamlitSecretNotFoundError:
        return None
    if url and key:
        return (url, key)
    return None


def _render_auth_screen(supabase_url: str, supabase_key: str) -> None:
    _, center, _ = st.columns([1, 2, 1])
    with center:
        if LOGO_PATH.exists():
            _, logo_col, _ = st.columns([1, 1, 1])
            logo_col.image(str(LOGO_PATH), width=150)
            st.title("Logos 365")
            st.caption("Sua jornada diária pela Palavra de Deus.")

        tab_login, tab_signup = st.tabs(["Entrar", "Criar conta"])
        with tab_login, st.form("login_form"):
            email = st.text_input("E-mail", placeholder="voce@exemplo.com")
            password = st.text_input("Senha", type="password")
            submitted = st.form_submit_button("Entrar", type="primary", use_container_width=True)
            if submitted:
                try:
                    session = sign_in_with_password(
                        supabase_url, supabase_key, email.strip(), password
                    )
                    st.session_state["auth_session"] = session
                    st.session_state.pop("user_state", None)
                    st.rerun()
                except Exception as exc:
                    msg = str(exc)
                    if "Email not confirmed" in msg:
                        st.warning("Confirme seu e-mail pelo link enviado antes de fazer login.")
                    else:
                        st.error("E-mail ou senha inválidos. Tente novamente.")

        with tab_signup, st.form("signup_form"):
            new_email = st.text_input("Seu e-mail", placeholder="voce@exemplo.com")
            new_pw = st.text_input("Criar senha (mín. 6 caracteres)", type="password")
            confirm_pw = st.text_input("Confirmar senha", type="password")
            created = st.form_submit_button(
                "Criar conta gratuita", type="primary", use_container_width=True
            )
            if created:
                if len(new_pw) < 6:
                    st.error("A senha deve ter pelo menos 6 caracteres.")
                elif new_pw != confirm_pw:
                    st.error("As senhas não coincidem.")
                else:
                    try:
                        created_session = sign_up_with_password(
                            supabase_url, supabase_key, new_email.strip(), new_pw
                        )
                        if created_session is not None:
                            st.session_state["auth_session"] = created_session
                            st.session_state.pop("user_state", None)
                            st.rerun()
                        else:
                            st.success(
                                "Conta criada! Verifique sua caixa de entrada para confirmar o "
                                "e-mail e depois entre na aba 'Entrar'."
                            )
                    except Exception as exc:
                        st.error(f"Não foi possível criar a conta: {exc}")

    _render_footer()


def _resolve_store_and_state() -> tuple[ProgressStore, LocalUserState]:
    creds = _get_supabase_credentials()
    if creds is None:
        store: ProgressStore = get_local_store()
        if "user_state" not in st.session_state:
            st.session_state["user_state"] = store.load()
        state: LocalUserState = st.session_state["user_state"]
        return store, state

    url, key = creds
    auth_session = st.session_state.get("auth_session")
    if not isinstance(auth_session, AuthSession):
        _render_auth_screen(url, key)
        st.stop()

    store = SupabaseProgressStore(url, key, auth_session)
    if "user_state" not in st.session_state:
        st.session_state["user_state"] = store.load()
    state = st.session_state["user_state"]
    return store, state

def _format_bible_html(verses: list[Verse]) -> str:
    parts: list[str] = ['<div class="bible-reader-box">']
    current_header: tuple[str, int] | None = None
    for verse in verses:
        header = (verse.book_name, verse.chapter)
        if header != current_header:
            title = html.escape(f"{verse.book_name} {verse.chapter}")
            parts.append(f'<div class="bible-chapter-title">{title}</div>')
            current_header = header
        safe_text = html.escape(verse.text)
        parts.append(
            f'<div class="verse-line">'
            f'<span class="verse-num">{verse.verse}</span>'
            f'<span class="verse-text">{safe_text}</span>'
            f"</div>"
        )
    parts.append("</div>")
    return "".join(parts)

def _format_books_grid_html(
    books: list[BookInfo],
    completion: dict[str, float],
) -> str:
    tiles: list[str] = [
        '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(112px,1fr));'
        'gap:6px;margin-bottom:0.5rem;">'
    ]
    for book in books:
        ratio = completion.get(book.book_code, 0.0)
        pct = round(ratio * 100)
        if pct >= 100:
            bg, fg = "#2D6A4F", "#FFFFFF"
            text = f"✓ {book.book_name}"
        elif pct > 0:
            bg, fg = "#FDE68A", "#3B2F2F"
            text = f"{book.book_name} ({pct}%)"
        else:
            bg, fg = "#E6E1D6", "#4B5563"
            text = book.book_name
        tooltip = html.escape(f"{book.book_name}: {pct}% concluído")
        label = html.escape(text)
        tiles.append(
            f'<div class="book-tile" title="{tooltip}" '
            f'style="background:{bg};color:{fg};">{label}</div>'
        )
    tiles.append("</div>")
    return "".join(tiles)


def _render_testament_divisions(
    testament: str,
    heading: str,
    books_by_code: dict[str, BookInfo],
    completion: dict[str, float],
) -> None:
    t_books = [b for b in books_by_code.values() if b.testament == testament]
    done_total = sum(1 for b in t_books if round(completion.get(b.book_code, 0.0) * 100) >= 100)
    st.markdown(f"#### {heading} ({done_total}/{len(t_books)})")

    for div in BIBLE_DIVISIONS:
        if div.testament != testament:
            continue
        div_books = [books_by_code[c] for c in div.book_codes if c in books_by_code]
        done_count = sum(
            1 for b in div_books if round(completion.get(b.book_code, 0.0) * 100) >= 100
        )
        in_progress = any(
            0 < round(completion.get(b.book_code, 0.0) * 100) < 100 for b in div_books
        )

        if done_count == len(div_books):
            icon = "✅"
        elif in_progress or done_count > 0:
            icon = "📖"
        else:
            icon = "▫️"

        auto_open = in_progress or (0 < done_count < len(div_books))
        label = f"{icon} {div.title} ({done_count}/{len(div_books)})"
        with st.expander(label, expanded=auto_open):
            st.markdown(_format_books_grid_html(div_books, completion), unsafe_allow_html=True)


def _export_diary_markdown(state: LocalUserState) -> str:
    lines: list[str] = ["# Logos 365 — Meu Diário de Leitura\n"]
    notes_map = state.reflections.get(state.chosen_plan.value, {})
    if notes_map:
        lines.append(f"## Reflexões ({state.chosen_plan.value.title()})\n")
        for day in sorted(notes_map.keys(), reverse=True):
            entry = notes_map[day]
            lines.append(
                f"### Dia {day} · {entry.raw_reference}\n"
                f"*Atualizado em {entry.updated_at.strftime('%d/%m/%Y %H:%M')}*\n\n"
                f"{entry.note_text}\n"
            )
    if state.favorites:
        lines.append("\n## Versículos Favoritos\n")
        for fav in state.favorites:
            lines.append(
                f"- **{fav.reference_label}** ({fav.saved_on.strftime('%d/%m/%Y')}): "
                f"\"{fav.text}\"\n"
            )
    return "\n".join(lines)


def _render_sidebar(store: ProgressStore, state: LocalUserState) -> tuple[int, PaperTheme]:
    with st.sidebar:

        if LOGO_PATH.exists():
            _, s_logo, _ = st.columns([1, 2, 1])
            s_logo.image(str(LOGO_PATH), width=120)

        if isinstance(state, CloudUserState):
            st.caption(f"☁️ Conectado: **{state.email}**")
            c1, c2 = st.columns(2)
            if c1.button("🔄 Sync", use_container_width=True):
                st.session_state["user_state"] = store.load()
                st.toast("Dados atualizados da nuvem!")
                st.rerun()
            if c2.button("Sair", use_container_width=True):
                st.session_state.pop("auth_session", None)
                st.session_state.pop("user_state", None)
                st.rerun()
            st.divider()

        st.header("⚙️ Configurações")
        plan_choice = st.radio(
            "Plano de leitura",
            options=[PlanType.CHRONOLOGICAL, PlanType.SEQUENTIAL],
            index=0 if state.chosen_plan == PlanType.CHRONOLOGICAL else 1,
            format_func=lambda p: "Cronológico" if p == PlanType.CHRONOLOGICAL else "Sequencial",
        )
        start_date = st.date_input("Início do plano", value=state.plan_start_date)
        tz_idx = TIMEZONE_OPTIONS.index(state.timezone) if state.timezone in TIMEZONE_OPTIONS else 0
        tz_choice = st.selectbox("Fuso horário", options=TIMEZONE_OPTIONS, index=tz_idx)

        changed = (
            plan_choice != state.chosen_plan
            or start_date != state.plan_start_date
            or tz_choice != state.timezone
        )
        state.chosen_plan = plan_choice
        state.plan_start_date = start_date
        state.timezone = tz_choice

        if isinstance(state, CloudUserState):
            st.divider()
            st.subheader("🔔 Lembretes Diários")
            notify_email = st.checkbox("Receber por E-mail", value=state.notify_email)
            notify_tg = st.checkbox("Receber por Telegram", value=state.notify_telegram)
            tg_raw = (
                st.text_input(
                    "Telegram Chat ID",
                    value=str(state.telegram_chat_id) if state.telegram_chat_id else "",
                    placeholder="Ex: 123456789",
                )
                if notify_tg
                else (str(state.telegram_chat_id) if state.telegram_chat_id else "")
            )
            tg_id: int | None = int(tg_raw.strip()) if tg_raw.strip().isdigit() else None
            hour = st.selectbox(
                "Horário (fuso local)",
                options=list(range(24)),
                index=state.notification_hour,
                format_func=lambda h: f"{h:02d}:00",
            )
            if (
                notify_email != state.notify_email
                or notify_tg != state.notify_telegram
                or tg_id != state.telegram_chat_id
                or hour != state.notification_hour
            ):
                state.notify_email = notify_email
                state.notify_telegram = notify_tg
                state.telegram_chat_id = tg_id
                state.notification_hour = hour
                changed = True

        if changed:
            store.save(state)
            st.rerun()

        st.divider()
        st.subheader("👁️ Conforto de Leitura")
        font_size = st.slider("Tamanho da fonte", min_value=15, max_value=24, value=18)
        paper_theme = st.radio(
            "Tema do papel",
            options=[PaperTheme.LIGHT, PaperTheme.SEPIA, PaperTheme.DARK],
            format_func=lambda t: t.value,
            horizontal=True,
        )
        st.caption("Tradução: Bíblia Livre (BLIVRE · CC-BY)")
    return font_size, paper_theme


def _render_header(state: LocalUserState, expected_day: int) -> None:
    plan_key = state.chosen_plan.value
    completed_map = state.completed_days.get(plan_key, {})
    today_local = today_in_timezone(state.timezone)
    snap = calculate_streak(
        reading_dates=completed_map.values(),
        today_local=today_local,
        total_days_completed=len(completed_map),
    )

    st.title("Logos 365")
    col1, col2, col3 = st.columns(3)
    col1.metric(
        "🔥 Sequência Atual",
        f"{snap.current_streak} dia(s)",
        delta=f"Recorde: {snap.longest_streak} dia(s)",
    )
    pct = (snap.total_days_completed / 365) * 100
    col2.metric("📊 Progresso no Ano", f"{snap.total_days_completed} / 365", delta=f"{pct:.1f}%")
    if snap.unlocked_milestones:
        badges = " ".join(f"🏅{m}d" for m in snap.unlocked_milestones)
    else:
        badges = f"Meta do dia: Dia {expected_day}"
    col3.metric("🎯 Conquistas", badges)
    st.progress(min(1.0, snap.total_days_completed / 365))


def _render_today_tab(
    store: ProgressStore,
    state: LocalUserState,
    plan_map: dict[int, DailyPlanEntry],
    expected_day: int,
) -> None:
    if "selected_day" not in st.session_state:
        st.session_state["selected_day"] = expected_day

    selected_day = int(st.session_state["selected_day"])
    nav1, nav2, nav3, nav4 = st.columns([1, 3, 1, 1])
    if nav1.button("◀ Anterior", disabled=selected_day <= 1, use_container_width=True):
        st.session_state["selected_day"] = selected_day - 1
        st.rerun()
    if nav3.button("Próximo ▶", disabled=selected_day >= 365, use_container_width=True):
        st.session_state["selected_day"] = selected_day + 1
        st.rerun()
    if nav4.button("Hoje", disabled=selected_day == expected_day, use_container_width=True):
        st.session_state["selected_day"] = expected_day
        st.rerun()

    entry = plan_map[selected_day]
    verses = get_bible_repo().get_entry_verses(entry)
    est_min = estimate_reading_minutes(verses)
    nav2.markdown(
        f"<div style='text-align:center;font-weight:700;padding-top:6px;'>"
        f"Dia {selected_day} de 365 · {html.escape(entry.raw_reference)} "
        f"<span style='opacity:0.7;font-weight:400;'>(~{est_min} min)</span></div>",
        unsafe_allow_html=True,
    )

    ext_url = f"https://www.bibliaonline.com.br/nvi/busca?q={quote_plus(entry.raw_reference)}"
    st.caption(f"Passagem: **{entry.raw_reference}** · [Comparar noutra versão ↗]({ext_url})")

    st.markdown(_format_bible_html(verses), unsafe_allow_html=True)
    st.write("")

    plan_key = state.chosen_plan.value
    completed_map = state.completed_days.get(plan_key, {})
    is_done = selected_day in completed_map

    action_col1, action_col2 = st.columns([3, 1])
    if not is_done:
        if action_col1.button(
            f"✅ Concluir Leitura do Dia {selected_day}",
            type="primary",
            use_container_width=True,
        ):
            store.mark_day(state, selected_day)
            st.toast(f"Dia {selected_day} concluído!")
            st.rerun()
    else:
        done_date = completed_map[selected_day].strftime("%d/%m/%Y")
        action_col1.success(f"Leitura concluída em {done_date}")
        if action_col2.button("Desfazer", use_container_width=True):
            store.unmark_day(state, selected_day)
            st.rerun()

    with st.expander("⭐ Guardar ou copiar um versículo de hoje"):
        if verses:
            labels = [f"{v.book_name} {v.chapter}:{v.verse}" for v in verses]
            chosen_idx = st.selectbox(
                "Escolha o versículo",
                options=list(range(len(verses))),
                format_func=lambda idx: f"{labels[idx]} — {verses[idx].text[:70]}...",
            )
            chosen_v = verses[chosen_idx]
            ref_label = labels[chosen_idx]
            st.code(f'"{chosen_v.text}"\n— {ref_label} (BLIVRE)', language=None)
            is_fav = any(f.reference_label == ref_label for f in state.favorites)
            fav_btn_label = "💔 Remover dos Favoritos" if is_fav else "⭐ Salvar nos Favoritos"
            if st.button(fav_btn_label):
                store.toggle_favorite(state, ref_label, chosen_v.text)
                st.toast("Favoritos atualizados!")
                st.rerun()

    with st.expander(f"📝 Minha Reflexão do Dia {selected_day}"):
        existing = state.reflections.get(plan_key, {}).get(selected_day)
        note_val = existing.note_text if existing else ""
        new_note = st.text_area(
            "O que chamou sua atenção hoje?",
            value=note_val,
            height=130,
            key=f"note_{plan_key}_{selected_day}",
        )
        if st.button("💾 Salvar Reflexão", key=f"save_note_{plan_key}_{selected_day}"):
            store.save_reflection(state, selected_day, entry.raw_reference, new_note)
            st.toast("Reflexão salva!")
            st.rerun()


def _render_plan_tab(
    store: ProgressStore,
    state: LocalUserState,
    plan_map: dict[int, DailyPlanEntry],
    expected_day: int,
) -> None:
    plan_key = state.chosen_plan.value
    completed_days = set(state.completed_days.get(plan_key, {}).keys())
    pending = find_pending_days(expected_day, completed_days)

    if pending:
        st.warning(f"Você tem **{len(pending)} dia(s) pendente(s)** até hoje (Dia {expected_day}).")
        p_col1, p_col2 = st.columns([2, 2])
        day_to_mark = p_col1.selectbox(
            "Regularizar dia pendente",
            options=pending,
            format_func=lambda d: f"Dia {d} · {plan_map[d].raw_reference}",
        )
        if p_col1.button("✅ Marcar pendente como lido"):
            store.mark_day(state, day_to_mark)
            st.rerun()

        if p_col2.button("🔄 Reajustar plano para retomar de hoje"):
            today_local = today_in_timezone(state.timezone)
            state.plan_start_date = compute_recalibrated_start_date(pending[0], today_local)
            store.save(state)
            st.session_state["selected_day"] = pending[0]
            st.toast("Plano reajustado sem atrasos!")
            st.rerun()
    else:
        st.success("Você está 100% em dia com seu plano de leitura!")

    st.subheader("🗺️ Mapa dos 66 Livros")
    books_by_code = {b.book_code: b for b in get_books()}
    completion = compute_book_completion(plan_map.values(), completed_days)
    at_col, nt_col = st.columns(2)
    with at_col:
        _render_testament_divisions("AT", "📜 Antigo Testamento", books_by_code, completion)
    with nt_col:
        _render_testament_divisions("NT", "✝️ Novo Testamento", books_by_code, completion)

    st.subheader("📅 Navegar pelos 365 Dias")
    filter_opt = st.radio(
        "Filtrar",
        options=["Pendentes", "Concluídos", "Todos"],
        horizontal=True,
    )
    days_list = sorted(plan_map.keys())
    if filter_opt == "Pendentes":
        days_list = [d for d in days_list if d not in completed_days]
    elif filter_opt == "Concluídos":
        days_list = [d for d in days_list if d in completed_days]

    if days_list:
        picked = st.selectbox(
            "Selecionar dia para abrir na aba Leitura de Hoje",
            options=days_list,
            format_func=lambda d: (
                f"{'✅' if d in completed_days else '⬜'} Dia {d} · {plan_map[d].raw_reference}"
            ),
        )
        if st.button("📖 Abrir dia selecionado"):
            st.session_state["selected_day"] = picked
            st.toast(f"Dia {picked} carregado! Clique na aba '📖 Leitura de Hoje'.")

    st.divider()
    with st.expander("🔄 Reiniciar ciclo deste plano"):
        st.caption(
            "Zera os dias concluídos apenas do plano atual e define hoje como Dia 1. "
            "Seus versículos favoritos são sempre preservados."
        )
        keep_notes = st.checkbox("Manter minhas reflexões salvas neste plano", value=True)
        confirm_reset = st.checkbox("Confirmo que desejo zerar os dias marcados deste plano")
        if st.button("🗑️ Reiniciar do Dia 1", disabled=not confirm_reset):
            store.reset_plan(state, keep_reflections=keep_notes)
            st.session_state["selected_day"] = 1
            st.toast("Plano reiniciado para o Dia 1!")
            st.rerun()


def _render_diary_tab(store: ProgressStore, state: LocalUserState) -> None:
    st.download_button(
        "⬇️ Exportar Diário e Favoritos (.md)",
        data=_export_diary_markdown(state),
        file_name="logos_365_diario.md",
        mime="text/markdown",
    )
    view_mode = st.radio("Exibir", options=["Reflexões", "Versículos Favoritos"], horizontal=True)
    search_filter = st.text_input("Filtrar anotações ou versículos").strip().lower()

    if view_mode == "Reflexões":
        notes_map = state.reflections.get(state.chosen_plan.value, {})
        if not notes_map:
            st.info("Você ainda não salvou reflexões neste plano.")
            return
        for day in sorted(notes_map.keys(), reverse=True):
            entry = notes_map[day]
            haystack = f"{entry.raw_reference} {entry.note_text}".lower()
            if search_filter and search_filter not in haystack:
                continue
            with st.container(border=True):
                st.markdown(f"**Dia {day} · {entry.raw_reference}**")
                st.caption(entry.updated_at.strftime("Atualizado em %d/%m/%Y às %H:%M"))
                st.write(entry.note_text)
    else:
        if not state.favorites:
            st.info("Você ainda não salvou versículos favoritos.")
            return
        for idx, fav in enumerate(state.favorites):
            haystack = f"{fav.reference_label} {fav.text}".lower()
            if search_filter and search_filter not in haystack:
                continue
            with st.container(border=True):
                f_col1, f_col2 = st.columns([6, 1])
                f_col1.markdown(
                    f"**{fav.reference_label}** · *{fav.saved_on.strftime('%d/%m/%Y')}*"
                )
                f_col1.write(fav.text)
                if f_col2.button(
                    "🗑️", key=f"del_fav_{idx}_{fav.reference_label}", help="Remover favorito"
                ):
                    store.toggle_favorite(state, fav.reference_label, fav.text)
                    st.toast("Favorito removido!")
                    st.rerun()

def _render_browse_tab(store: ProgressStore, state: LocalUserState) -> None:
    books = get_bible_repo().list_books()
    if not books:
        st.info("Nenhum livro disponível no banco bíblico.")
        return

    books_by_code: dict[str, BookInfo] = {b.book_code: b for b in books}
    book_idx_by_code: dict[str, int] = {b.book_code: idx for idx, b in enumerate(books)}

    pending_target = st.session_state.pop("_browse_target", None)
    if isinstance(pending_target, tuple) and len(pending_target) == 3:
        st.session_state["browse_testament"] = str(pending_target[0])
        st.session_state["browse_book_code"] = str(pending_target[1])
        st.session_state["browse_last_book"] = str(pending_target[1])
        st.session_state["browse_chapter"] = int(pending_target[2])

    st.session_state.setdefault("browse_testament", "Antigo Testamento")
    st.session_state.setdefault("browse_book_code", books[0].book_code)
    st.session_state.setdefault("browse_last_book", books[0].book_code)
    st.session_state.setdefault("browse_chapter", 1)

    sel1, sel2, sel3 = st.columns([1.4, 2.0, 1.0])
    testament_label = sel1.selectbox(
        "Testamento",
        options=["Antigo Testamento", "Novo Testamento"],
        key="browse_testament",
    )
    testament_code = "AT" if testament_label == "Antigo Testamento" else "NT"
    filtered_books = [b for b in books if b.testament == testament_code]
    filtered_codes = [b.book_code for b in filtered_books]

    if st.session_state.get("browse_book_code") not in filtered_codes:
        st.session_state["browse_book_code"] = filtered_codes[0]
        st.session_state["browse_last_book"] = filtered_codes[0]
        st.session_state["browse_chapter"] = 1

    book_names = {b.book_code: b.book_name for b in filtered_books}
    selected_code = str(
        sel2.selectbox(
            "Livro",
            options=filtered_codes,
            format_func=lambda code: book_names[code],
            key="browse_book_code",
        )
    )
    selected_book = books_by_code[selected_code]

    if st.session_state.get("browse_last_book") != selected_code:
        st.session_state["browse_last_book"] = selected_code
        st.session_state["browse_chapter"] = 1

    current_ch = int(st.session_state.get("browse_chapter", 1))
    if not (1 <= current_ch <= selected_book.chapters_count):
        st.session_state["browse_chapter"] = 1

    selected_chapter = int(
        sel3.selectbox(
            "Capítulo",
            options=list(range(1, selected_book.chapters_count + 1)),
            key="browse_chapter",
        )
    )

    verses = get_bible_repo().get_chapter_verses(selected_code, selected_chapter)
    est_min = estimate_reading_minutes(verses)
    ref_title = f"{selected_book.book_name} {selected_chapter}"
    book_pos = book_idx_by_code[selected_code]
    has_prev = selected_chapter > 1 or book_pos > 0
    has_next = selected_chapter < selected_book.chapters_count or book_pos < len(books) - 1

    nav1, nav2, nav3 = st.columns([1.2, 3.0, 1.2])
    if nav1.button(
        "⬅️ Anterior",
        disabled=not has_prev,
        use_container_width=True,
        key="browse_prev_btn",
    ):
        if selected_chapter > 1:
            st.session_state["_browse_target"] = (
                testament_label,
                selected_code,
                selected_chapter - 1,
            )
        else:
            prev_book = books[book_pos - 1]
            prev_t = "Antigo Testamento" if prev_book.testament == "AT" else "Novo Testamento"
            st.session_state["_browse_target"] = (
                prev_t,
                prev_book.book_code,
                prev_book.chapters_count,
            )
        st.rerun()

    nav2.markdown(
        f"<div style='text-align:center;font-weight:700;padding-top:6px;'>"
        f"{html.escape(ref_title)} "
        f"<span style='opacity:0.7;font-weight:400;'>"
        f"({len(verses)} versículos · ~{est_min} min)</span></div>",
        unsafe_allow_html=True,
    )

    if nav3.button(
        "Próximo ➡️",
        disabled=not has_next,
        use_container_width=True,
        key="browse_next_btn",
    ):
        if selected_chapter < selected_book.chapters_count:
            st.session_state["_browse_target"] = (
                testament_label,
                selected_code,
                selected_chapter + 1,
            )
        else:
            next_book = books[book_pos + 1]
            next_t = "Antigo Testamento" if next_book.testament == "AT" else "Novo Testamento"
            st.session_state["_browse_target"] = (next_t, next_book.book_code, 1)
        st.rerun()

    ext_url = f"https://www.bibliaonline.com.br/nvi/busca?q={quote_plus(ref_title)}"
    st.caption(
        f"Consulta livre (não altera o progresso do plano) · "
        f"[Comparar noutra versão ↗]({ext_url})"
    )

    st.markdown(_format_bible_html(verses), unsafe_allow_html=True)
    st.write("")

    with st.expander("⭐ Guardar ou copiar um versículo deste capítulo"):
        if verses:
            labels = [f"{v.book_name} {v.chapter}:{v.verse}" for v in verses]
            chosen_idx = int(
                st.selectbox(
                    "Escolha o versículo",
                    options=list(range(len(verses))),
                    format_func=lambda idx: f"{labels[idx]} — {verses[idx].text[:70]}...",
                    key="browse_fav_verse",
                )
            )
            chosen_v = verses[chosen_idx]
            ref_label = labels[chosen_idx]
            st.code(f'"{chosen_v.text}"\n— {ref_label} (BLIVRE)', language=None)
            is_fav = any(f.reference_label == ref_label for f in state.favorites)
            fav_btn_label = "💔 Remover dos Favoritos" if is_fav else "⭐ Salvar nos Favoritos"
            if st.button(fav_btn_label, key="browse_fav_btn"):
                store.toggle_favorite(state, ref_label, chosen_v.text)
                st.toast("Favoritos atualizados!")
                st.rerun()

def _render_search_tab(store: ProgressStore, state: LocalUserState) -> None:
    s_col1, s_col2, s_col3 = st.columns([3, 1, 1])
    query = s_col1.text_input(
        "Buscar palavra ou frase na Bíblia (BLIVRE)",
        placeholder="Ex: Jesus",
    )
    testament_opt = s_col2.selectbox("Escopo", options=["Todos", "AT", "NT"])
    per_page_opt = s_col3.selectbox("Por página", options=["25", "50", "100", "Todas"], index=1)

    if not query.strip():
        st.caption("Digite uma ou mais palavras para pesquisar instantaneamente em toda a Bíblia.")
        return

    search_key = (query.strip(), testament_opt, per_page_opt)
    if st.session_state.get("last_search_key") != search_key:
        st.session_state["last_search_key"] = search_key
        st.session_state["search_page"] = 1

    repo = get_bible_repo()
    testament = None if testament_opt == "Todos" else testament_opt
    total = repo.count_search_verses(query, testament=testament)
    if total == 0:
        st.info("Nenhum versículo encontrado para essa busca.")
        return

    if per_page_opt == "Todas":
        if total > 300:
            st.warning(f"Exibindo todas as {total} ocorrências (pode levar alguns segundos).")
        results = repo.search_verses(query, testament=testament, limit=None, offset=0)
        offset = 0
        st.caption(f"Encontradas **{total}** ocorrência(s) — exibindo todas:")
    else:
        page_size = int(per_page_opt)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(1, min(total_pages, int(st.session_state.get("search_page", 1))))
        offset = (page - 1) * page_size
        results = repo.search_verses(query, testament=testament, limit=page_size, offset=offset)

        p1, p2, p3 = st.columns([1, 2, 1])
        if p1.button("◀ Página anterior", disabled=page <= 1, use_container_width=True):
            st.session_state["search_page"] = page - 1
            st.rerun()
        p2.markdown(
            f"<div style='text-align:center;padding-top:6px;'>"
            f"Página <b>{page}</b> de <b>{total_pages}</b> · {total} ocorrência(s)</div>",
            unsafe_allow_html=True,
        )
        if p3.button("Próxima página ▶", disabled=page >= total_pages, use_container_width=True):
            st.session_state["search_page"] = page + 1
            st.rerun()

        st.caption(
            f"Exibindo {offset + 1} a {offset + len(results)} de **{total}** ocorrência(s):"
        )

    for idx, verse in enumerate(results):
        ref_label = f"{verse.book_name} {verse.chapter}:{verse.verse}"
        with st.container(border=True):
            r_col1, r_col2 = st.columns([5, 1])
            r_col1.markdown(f"**{ref_label}** — {verse.text}")
            if r_col2.button(
                "⭐", key=f"search_fav_{offset + idx}_{ref_label}", help="Favoritar versículo"
            ):
                store.toggle_favorite(state, ref_label, verse.text)
                st.toast(f"{ref_label} atualizado nos favoritos!")

def _render_footer() -> None:
    st.divider()
    st.markdown(
        "<div style='text-align:center;font-size:0.8rem;opacity:0.65;padding-bottom:0.5rem;'>"
        "© 2026 Logos 365 · Desenvolvido por Éldman de Oliveira Nunes · "
        "Texto bíblico: Bíblia Livre (CC-BY)"
        "</div>",
        unsafe_allow_html=True,
    )


def main() -> None:
    page_icon = str(LOGO_PATH) if LOGO_PATH.exists() else "📖"
    st.set_page_config(
        page_title="Logos 365 · Leitura Bíblica",
        page_icon=page_icon,
        layout="wide",
    )
    store, state = _resolve_store_and_state()

    font_size, paper_theme = _render_sidebar(store, state)
    st.markdown(build_reader_css(font_size, paper_theme), unsafe_allow_html=True)

    today_local = today_in_timezone(state.timezone)
    expected_day = compute_expected_day(state.plan_start_date, today_local)
    plan_map = get_plan_map(state.chosen_plan)

    _render_header(state, expected_day)
    tab_today, tab_plan, tab_browse, tab_diary, tab_search = st.tabs(
        [
            "📖 Hoje",
            "📅 Progresso",
            "📚 Bíblia",
            "📝 Diário",
            "🔍 Buscar",
        ]
    )
    with tab_today:
        _render_today_tab(store, state, plan_map, expected_day)
    with tab_plan:
        _render_plan_tab(store, state, plan_map, expected_day)
    with tab_browse:
        _render_browse_tab(store, state)
    with tab_diary:
        _render_diary_tab(store, state)
    with tab_search:
        _render_search_tab(store, state)

    _render_footer()


if __name__ == "__main__":
    main()
