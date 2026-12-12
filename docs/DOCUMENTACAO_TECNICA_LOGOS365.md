# Documentação Técnica — Logos 365

> **Projeto:** Logos 365 (`logos-365`)  
> **URL de Produção:** `https://logos365.streamlit.app/`  
> **Repositório GitHub:** `https://github.com/EldmanNunes/logos-365` (branch `main`)  
> **Ambiente Local (Referência):** Windows + PowerShell + Zed Editor (`C:\Users\Eldmam\GitHub\logos-365`)  
> **Versão da Documentação:** 1.0 (Dezembro/2026)

---

## 1. Objetivo do Projeto

O **Logos 365** é uma aplicação web simples, leve, visualmente agradável e motivadora para **leitura anual da Bíblia em 365 dias**, combinada com **consulta livre de qualquer capítulo bíblico**, diário espiritual, versículos favoritos, busca textual instantânea e lembretes diários automatizados por **E-mail** e **Telegram**.

### Princípios de Design e Engenharia adotados (v1 Enxuta)
- **Custo operacional zero (Free Tier sustentável):** Streamlit Community Cloud + Supabase Free + GitHub Actions + Gmail SMTP + Telegram Bot API.
- **Texto bíblico local e aberto:** tradução única de licença aberta (**Bíblia Livre — `PorBLivreTR`, CC-BY**), compilada em banco SQLite somente leitura (`assets/bible_blivre.db`) com busca full-text **FTS5**, eliminando tráfego e custos de leitura na nuvem.
- **Baixa complexidade de manutenção:** sem dependências pesadas (sem `pandas`, sem `edge-tts`, sem APIs pagas de WhatsApp) e código estritamente tipado (`mypy --strict`, `ruff` e `pytest`).

---

## 2. Funcionalidades Implementadas

### 2.1 Autenticação e Multi-usuário
- Tela de **Entrar / Criar conta** integrada ao **Supabase Auth** (e-mail e senha), com fallback local (`LocalProgressStore`) caso `.streamlit/secrets.toml` não exista em ambiente offline.
- Criação automática de perfil na tabela `public.profiles` via trigger PostgreSQL (`on_auth_user_created`).

### 2.2 Interface Principal (5 Abas + Barra Lateral)
1. **`📖 Hoje` (Leitura Diária do Plano):**
   - Exibição da passagem do dia em formato editorial com **1 versículo por linha** (numeração alinhada à esquerda).
   - Tempo estimado de leitura (`~X min`), navegação (`Anterior`, `Próximo`, `Hoje`) e link externo para comparar a passagem em outra tradução.
   - Botão **Concluir Leitura do Dia** (e opção **Desfazer**).
   - Expander **Guardar ou copiar um versículo** (com botão de favoritar/desfavoritar).
   - Expander **Minha Reflexão do Dia** (salva separadamente por plano e dia).
2. **`📅 Progresso` (Acompanhamento & 66 Livros):**
   - Cálculo de **ofensiva atual (*streak*)** e **recorde histórico** baseado na data local real da leitura (`read_on_local_date`), além de marcos (`7`, `30`, `100` e `365` dias).
   - Lista de dias pendentes para colocar a leitura em dia.
   - Botão sem culpa **Reajustar plano para retomar de hoje** (recalcula `plan_start_date` mantendo os dias já lidos).
   - Botão seguro **Reiniciar ciclo deste plano** (limpa progresso do plano escolhido sem apagar favoritos).
   - Mapa visual dos **66 livros da Bíblia**, organizados nas **10 divisões clássicas** (5 do Antigo Testamento + 5 do Novo Testamento em seções expansíveis).
3. **`📚 Bíblia` (Consulta Livre):**
   - Seleção por **Testamento** (`Antigo Testamento` / `Novo Testamento`), **Livro** (em ordem canônica) e **Capítulo**.
   - Navegação contínua `⬅️ Anterior` / `Próximo ➡️` (inclusive cruzando fronteiras de livros, ex.: Gênesis 50 → Êxodo 1).
   - Mesmo visual de **1 versículo por linha**, temas e fonte da leitura diária, além de poder copiar/favoritar versículos **sem alterar o progresso do plano anual**.
4. **`📝 Diário` (Reflexões & Favoritos):**
   - Lista de todas as reflexões salvas com botão de **exportação em Markdown (`.md`)**.
   - Lista de versículos favoritos com texto pronto para copiar e botão individual **`🗑️`** para exclusão direta sincronizada com o Supabase.
5. **`🔍 Buscar` (Busca Textual FTS5):**
   - Pesquisa instantânea por palavras ou frases em toda a Bíblia (`verses_fts`), com filtro por escopo (`Todos`, `AT`, `NT`), contagem total de ocorrências e paginação (`25`, `50`, `100` ou `Todas`).
6. **Barra Lateral (Configurações e Lembretes):**
   - Logo oficial PNG transparente (`assets/images/logo.png`).
   - Conta conectada + botões **`🔄 Sync`** (recarrega estado da nuvem) e **`Sair`**.
   - Escolha do plano (**Cronológico** ou **Sequencial**), data de início e fuso horário (ex.: `America/Sao_Paulo`).
   - Configuração de lembretes diários: **Receber por E-mail**, **Receber por Telegram**, campo **`telegram_chat_id`** e **horário preferido (`0` a `23h`)**.
   - Aparência da leitura: temas de papel (**Claro**, **Sépia**, **Escuro**) e controle deslizante de **tamanho da fonte**.

### 2.3 Notificações Diárias Automatizadas
- Executadas de hora em hora pelo **GitHub Actions** (`.github/workflows/daily_notifications.yml`).
- Respeitam o **fuso horário** e o **horário escolhido** de cada usuário (`local_now.hour >= notification_hour`).
- Enviam o resumo da leitura esperada do dia, tempo estimado, primeiro versículo da passagem e link direto para `https://logos365.streamlit.app`.
- **Idempotência garantida:** verifica e grava em `public.notification_logs` com restrição `UNIQUE (user_id, channel, target_local_date)`, impedindo envios duplicados no mesmo dia.

---

## 3. Arquitetura do Sistema

```text
+-----------------------------------------------------------------------+
|                       USUÁRIO (Navegador Web/Mobile)                  |
+-----------------------------------+-----------------------------------+
                                    | HTTPS
                                    v
+-----------------------------------------------------------------------+
|              STREAMLIT COMMUNITY CLOUD (logos365.streamlit.app)       |
|  - streamlit_app.py (UI + Orquestração por sessão)                    |
|  - src/biblia_app/domain/   (Regras puras: modelos, parser, streak)   |
|  - src/biblia_app/ui/       (CSS editorial e temas Claro/Sépia/Escuro)|
|  - src/biblia_app/adapters/ (SQLite local + Supabase por JWT)         |
|  - assets/bible_blivre.db   (SQLite RO + FTS5)                        |
|  - assets/plans/*.json      (Planos Cronológico e Sequencial - 365d)  |
+-------------------+---------------------------------------------------+
                    | HTTPS + JWT do usuário (RLS ativo)
                    v
+-----------------------------------------------------------------------+
|                   SUPABASE (PostgreSQL + Auth + RLS)                  |
|  Tabelas: profiles | user_progress | reflections | favorites          |
|           notification_logs                                           |
+-------------------+---------------------------------------------------+
                    ^
                    | HTTPS + SUPABASE_SECRET_KEY (bypass RLS no worker)
+-------------------+---------------------------------------------------+
|            GITHUB ACTIONS (cron: "0 * * * *" + manual)                |
|  - scripts/send_daily_notifications.py                                |
|  - src/biblia_app/adapters/notifier.py                                |
|  - Lê assets/plans/*.json e assets/bible_blivre.db do próprio repo    |
+-------------------+-------------------------------+-------------------+
                    | SMTP_SSL (porta 465)          | HTTPS POST (httpx)
                    v                               v
          +-------------------+           +-------------------+
          |    Gmail SMTP     |           | Telegram Bot API  |
          | (Senha de App)    |           | (@BotFather)      |
          +-------------------+           +-------------------+
```

### Decisões Arquiteturais Críticas (Não Alterar Sem Atenção)
1. **Isolamento de sessão no Supabase:** `SupabaseProgressStore` é instanciado **por sessão de usuário** (autenticado com `postgrest.auth(session.access_token)`). **Nunca** usar `@st.cache_resource` no cliente autenticado do Supabase, pois isso misturaria sessões entre usuários simultâneos.
2. **Pasta `sql/` (e não `supabase/`):** a pasta de esquema SQL foi nomeada `sql/` intencionalmente para evitar sombreamento de importação (*namespace shadowing*) do pacote Python `supabase`.
3. **`requirements.txt` com `-e .`:** o Streamlit Community Cloud faz cache de `site-packages` entre deploys. Usar `-e .` garante instalação em modo editável apontando direto para `src/biblia_app/`, evitando código antigo em cache ao atualizar arquivos em `src/`.
4. **SQLite somente leitura multiplataforma:** `SQLiteBibleRepository` abre o banco usando `f"{db_path.resolve().as_uri()}?mode=ro"`, garantindo compatibilidade tanto no Windows quanto no Linux (Streamlit Cloud e GitHub Actions).
5. **Privacidade nos logs:** `send_daily_notifications.py` registra apenas o UUID (`user_id`), nunca imprimindo endereços de e-mail ou `telegram_chat_id` nos logs públicos do GitHub Actions.
6. **Manutenção automática do Supabase Free:** a execução horária do GitHub Actions consulta o Supabase continuamente, impedindo que o projeto gratuito seja pausado após 7 dias de inatividade.

---

## 4. Estrutura Completa de Arquivos do Repositório

```text
logos-365/
├── .github/
│   └── workflows/
│       └── daily_notifications.yml      # Cron horário + disparo manual das notificações
├── .streamlit/
│   ├── config.toml                      # Tema visual claro editorial (#FAF8F5 / #2D6A4F)
│   └── secrets.toml                     # [GITIGNORED] Chaves locais SUPABASE_URL e SUPABASE_KEY
├── assets/
│   ├── bible_blivre.db                  # Banco SQLite RO + FTS5 (Bíblia Livre, ~9,7 MB)
│   ├── images/
│   │   └── logo.png                     # Logo oficial PNG circular com fundo transparente
│   └── plans/
│       ├── cronologico.json             # Plano cronológico compilado (365 dias, 66 livros)
│       └── sequencial.json              # Plano sequencial balanceado (365 dias, 66 livros)
├── data_raw/                            # Fontes originais usadas para compilar os assets
│   ├── blivre.json                      # JSON PorBLivreTR (scrollmapper/bible_databases)
│   └── plano_leitura_cronologica.pdf    # PDF original do plano cronológico
├── docs/
│   └── DOCUMENTACAO_TECNICA_LOGOS365.md # Documentação técnica completa de manutenção
├── scripts/
│   ├── build_bible_assets.py            # Compila bible_blivre.db e plans/*.json + auditoria
│   └── send_daily_notifications.py      # Worker CLI executado pelo GitHub Actions
├── sql/
│   └── schema.sql                       # DDL completo das 5 tabelas, triggers e políticas RLS
├── src/
│   └── biblia_app/
│       ├── __init__.py
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── models.py                # DayNumber, BookCode, PlanType, Verse, DailyPlanEntry...
│       │   ├── progress.py              # Streak, progresso de livros, 10 divisões, recalibração
│       │   └── reference_parser.py      # Parser de referências bíblicas (66 livros e aliases)
│       ├── adapters/
│       │   ├── __init__.py
│       │   ├── bible_sqlite.py          # SQLiteBibleRepository (livros, capítulos, FTS5)
│       │   ├── local_store.py           # LocalUserState, fallback local JSON e load_plan_entries
│       │   ├── notifier.py              # Envio Gmail SMTP_SSL e Telegram Bot API (HTML seguro)
│       │   └── supabase_store.py        # Auth (sign_in/sign_up) e SupabaseProgressStore
│       └── ui/
│           ├── __init__.py
│           └── theme.py                 # PaperTheme (Claro/Sépia/Escuro) e CSS do leitor
├── tests/
│   └── unit/
│       ├── test_notifier.py             # Testes de formatação HTML, escape, SMTP e Telegram mock
│       ├── test_progress.py             # Testes de ofensiva (incl. Hypothesis) e recalibração
│       └── test_reference_parser.py     # Testes de casos-limite de parsing de referências
├── .gitignore                           # Ignora .venv/, .env*, .streamlit/secrets.toml, .local_data/
├── .python-version                      # Fixa Python 3.13
├── pyproject.toml                       # Metadados, dependências, Ruff e Mypy (strict)
├── requirements.txt                     # Contém "-e ." para deploy no Streamlit Cloud
└── streamlit_app.py                     # Ponto de entrada da aplicação web
```

---

## 5. Recursos, Tecnologias e Serviços Utilizados

| Camada | Tecnologia / Serviço | Papel no Projeto |
| :--- | :--- | :--- |
| **Linguagem** | Python `3.13` | Runtime principal (tipagem moderna `type`, `StrEnum`, `Protocol`, `zoneinfo`) |
| **Frontend / App** | Streamlit `>=1.41,<2.0` | Interface web responsiva hospedada no Streamlit Community Cloud |
| **Validação / Modelos** | Pydantic `>=2.10,<3.0` | Modelos de estado do usuário e validação de dados |
| **HTTP Client** | `httpx >=0.28,<1.0` | Chamadas à API do Telegram Bot |
| **Banco Bíblico** | SQLite 3 + FTS5 (`assets/bible_blivre.db`) | Leitura rápida de capítulos/segmentos e pesquisa textual local |
| **Banco de Usuário & Auth** | Supabase (`supabase >=2.10,<3.0`) | PostgreSQL na nuvem, autenticação e Row Level Security (RLS) |
| **Hospedagem Web** | Streamlit Community Cloud | Deploy automático a cada push na branch `main` (`logos365.streamlit.app`) |
| **Automação / Cron** | GitHub Actions | Execução horária do worker `scripts/send_daily_notifications.py` |
| **E-mail** | Google Gmail SMTP (`smtp.gmail.com:465`) | Envio transacional dos lembretes diários via `SMTP_SSL` + Senha de App |
| **Mensageria** | Telegram Bot API (`@BotFather`) | Envio gratuito de lembretes diários em HTML formatado |
| **Qualidade de Código** | `pytest`, `hypothesis`, `ruff`, `mypy` | Testes unitários/propriedade, lint/segurança e checagem estrita de tipos |
| **Compilação de Assets** | `pymupdf` (dev only) | Extração única do PDF do plano cronológico em `build_bible_assets.py` |

---

## 6. Banco de Dados Supabase (`sql/schema.sql`)

Todas as tabelas possuem **Row Level Security (RLS)** habilitado, permitindo acesso apenas ao dono dos dados (`auth.uid() = id` ou `auth.uid() = user_id`):

1. **`public.profiles`:** vinculada a `auth.users(id)` (`ON DELETE CASCADE`). Campos: `email`, `chosen_plan` (`cronologico`/`sequencial`), `plan_start_date`, `timezone`, `notify_email`, `notify_telegram`, `telegram_chat_id`, `notification_hour` (`0–23`). Trigger `on_auth_user_created` cria a linha automaticamente no cadastro.
2. **`public.user_progress`:** progresso por `(user_id, plan_type, day_number)` com `read_on_local_date` (usado para cálculo exato de ofensiva) e índice `idx_user_progress_lookup`.
3. **`public.reflections`:** reflexões por `(user_id, plan_type, day_number)` com limite de `10.000` caracteres e `updated_at` automático.
4. **`public.favorites`:** versículos favoritos por `(user_id, reference_label)` com `verse_text` e `saved_on`.
5. **`public.notification_logs`:** controle idempotente de envios por `(user_id, channel, target_local_date)`, onde `channel IN ('email', 'telegram')`. Política RLS de usuário permite apenas `SELECT`; inserções são feitas exclusivamente pelo worker com `SUPABASE_SECRET_KEY`.

### Configuração obrigatória no Painel do Supabase
- **Authentication → URL Configuration → Site URL:** `https://logos365.streamlit.app`
- *(Atenção ao limite do SMTP embutido do Supabase Auth: ~2 e-mails/hora no plano gratuito. Caso muitos usuários se cadastrem ao mesmo tempo, recomenda-se desativar "Confirm email" ou configurar Custom SMTP, ex.: Resend com domínio próprio.)*

---

## 7. Mapa de Chaves e Secrets (Segurança)

> **Regra de ouro:** nenhum arquivo de segredo jamais deve ser commitado no Git. Apenas `SUPABASE_URL` e a chave pública (`sb_publishable_...`) vão no frontend/Streamlit; chaves administrativas e senhas ficam exclusivamente no GitHub Actions Secrets.

| Secret / Variável | Onde Configurar | Formato / Origem |
| :--- | :--- | :--- |
| `SUPABASE_URL` | `.streamlit/secrets.toml`, Streamlit Cloud Secrets e GitHub Actions Secrets | URL do projeto Supabase (`https://<id>.supabase.co`) |
| `SUPABASE_KEY` | `.streamlit/secrets.toml` e Streamlit Cloud Secrets | Chave **Publishable** (`sb_publishable_...`) do Supabase |
| `SUPABASE_SECRET_KEY` | **Apenas** GitHub Actions Secrets | Chave **Secret** (`sb_secret_...` / `service_role`) do Supabase |
| `APP_URL` | GitHub Actions Secrets | `https://logos365.streamlit.app` |
| `SMTP_USER` | GitHub Actions Secrets | Conta Gmail remetente (ex.: `logos365.app@gmail.com`) |
| `SMTP_PASSWORD` | GitHub Actions Secrets | Senha de App de 16 caracteres do Google (com 2FA ativo) |
| `TELEGRAM_BOT_TOKEN` | GitHub Actions Secrets | Token HTTP API gerado pelo `@BotFather` |

*(Observação: no `.streamlit/secrets.toml` e Streamlit Cloud usa-se formato TOML **com aspas**; no GitHub Actions Secrets os valores são colados **sem aspas**.)*

---

## 8. Guia de Manutenção e Operação

### 8.1 Ambiente Local (Windows / PowerShell)
Sempre que abrir um novo terminal no Zed/PowerShell:
```powershell
.venv\Scripts\Activate.ps1
```

### 8.2 Checklist Antes de Qualquer Commit / Push
```powershell
python -m ruff check .
python -m mypy src scripts tests streamlit_app.py
python -m pytest -v
```
Para testar a interface localmente:
```powershell
streamlit run streamlit_app.py
```

### 8.3 Publicar Alterações no Streamlit Cloud
```powershell
git add <arquivos>
git commit -m "feat: descrição clara da mudança"
git push origin main
```
O Streamlit Cloud detecta o push em `main` e atualiza `https://logos365.streamlit.app/` automaticamente (~1 minuto).  
Se alguma alteração em `src/` ou em `@st.cache_resource` parecer em cache, acesse **Manage app (canto inferior direito) → `⋮` → Reboot app**.

### 8.4 Trocar a Conta Gmail Remetente (ex.: para `logos365.app@gmail.com`)
1. Ative a **Verificação em 2 etapas** na nova conta Google.
2. Gere uma **Senha de App (16 letras)** em `https://myaccount.google.com/apppasswords`.
3. Atualize `SMTP_USER` e `SMTP_PASSWORD` em `GitHub → Settings → Secrets and variables → Actions`.
4. Revogue a Senha de App antiga na conta anterior.

### 8.5 Testar Notificações Manualmente
1. *(Se já recebeu hoje)* Apague a linha correspondente na tabela **`notification_logs`** no Table Editor do Supabase.
2. Acesse `GitHub → Actions → Daily Bible Notifications → Run workflow`.
3. Confira o log de `Send daily reading reminders` (esperado: `enviados=N, falhas=0`).

### 8.6 Reconstruir os Assets Bíblicos (caso altere planos ou fonte)
```powershell
python scripts/build_bible_assets.py
```
- Reconstrói `assets/bible_blivre.db`, `assets/plans/cronologico.json` e `assets/plans/sequencial.json` com auditoria automática de **365 dias** e **66/66 livros**.
- *Nota histórica:* o PDF cronológico original contém `Dia 343` duplicado (`Filipenses 1-4` e `Colossenses 1-4`), terminando em `Dia 364`. O script já reindexa automaticamente de `Colossenses 1-4` (Dia 344) até `Apocalipse 19-22` (Dia 365).

### 8.7 Reconstrução Completa do Zero em Outra Máquina
1. Instale **Python 3.13** e **Git**.
2. Clone o repositório e crie o ambiente virtual:
   ```powershell
   git clone https://github.com/EldmanNunes/logos-365.git
   cd logos-365
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```
3. Crie um projeto novo no **Supabase** e execute `sql/schema.sql` no SQL Editor.
4. Crie `.streamlit/secrets.toml` com `SUPABASE_URL` e `SUPABASE_KEY` (entre aspas).
5. Publique no **Streamlit Community Cloud** apontando para `streamlit_app.py` (Python 3.13) e adicione os mesmos secrets.
6. Configure os 6 Secrets no **GitHub Actions** conforme a Seção 7.

---

## 9. Solução de Problemas Comuns (Troubleshooting)

| Sintoma | Causa Provável | Solução |
| :--- | :--- | :--- |
| `ERR_CONNECTION_REFUSED` em `localhost:3000` ao confirmar e-mail | `Site URL` padrão do Supabase não atualizada | Ajustar `Site URL` para `https://logos365.streamlit.app` em *Supabase → Auth → URL Configuration* |
| `AttributeError` no Streamlit Cloud após alterar arquivo em `src/` | Cache de pacote ou `@st.cache_resource` antigo | Garantir `-e .` em `requirements.txt` e rodar *Manage app → `⋮` → Reboot app* |
| Notificação não enviada no teste manual | Já existe registro na data local de hoje em `notification_logs`, ou `local_now.hour < notification_hour` | Conferir horário configurado na barra lateral e/ou remover a linha de hoje em `notification_logs` |
| Telegram retorna HTTP `400` ou `403` | Usuário não enviou `/start` ao bot ou `chat_id` inválido | Abrir o bot (`t.me/<seu_bot>`), clicar em **Iniciar (`/start`)** e conferir o `Id` via `@userinfobot` |
| App dorme no Streamlit Cloud (*"Zzzz"*) | ~12h sem sessões ativas no plano gratuito | Comportamento normal do free tier; clicar no botão acorda em ~15s (o banco Supabase permanece sempre ativo pelo cron horário) |
| Erro de `ruff` / `python` não encontrado no Windows | Novo terminal aberto sem `.venv` ativo | Rodar `.venv\Scripts\Activate.ps1` e usar `python -m <ferramenta>` |
