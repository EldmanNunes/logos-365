-- ============================================================================
-- Logos 365 - Esquema Supabase (PostgreSQL + RLS)
-- ============================================================================

-- 1. Função auxiliar para atualizar updated_at automaticamente
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

-- 2. Perfis vinculados ao Supabase Auth (auth.users)
CREATE TABLE public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    chosen_plan TEXT NOT NULL DEFAULT 'cronologico'
        CHECK (chosen_plan IN ('cronologico', 'sequencial')),
    plan_start_date DATE NOT NULL DEFAULT CURRENT_DATE,
    timezone TEXT NOT NULL DEFAULT 'America/Sao_Paulo',
    notify_email BOOLEAN NOT NULL DEFAULT TRUE,
    notify_telegram BOOLEAN NOT NULL DEFAULT FALSE,
    telegram_chat_id BIGINT,
    notification_hour SMALLINT NOT NULL DEFAULT 6
        CHECK (notification_hour BETWEEN 0 AND 23),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TRIGGER trg_profiles_updated_at
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Cria o perfil automaticamente quando um novo usuário se cadastra no Auth
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    INSERT INTO public.profiles (id, email)
    VALUES (NEW.id, COALESCE(NEW.email, ''))
    ON CONFLICT (id) DO NOTHING;
    RETURN NEW;
END;
$$;

CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- 3. Progresso de leitura (com data local explícita para cálculo exato de ofensiva)
CREATE TABLE public.user_progress (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    plan_type TEXT NOT NULL CHECK (plan_type IN ('cronologico', 'sequencial')),
    day_number SMALLINT NOT NULL CHECK (day_number BETWEEN 1 AND 365),
    read_on_local_date DATE NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, plan_type, day_number)
);

CREATE INDEX idx_user_progress_lookup
    ON public.user_progress (user_id, plan_type, read_on_local_date DESC);

-- 4. Diário de reflexões (separado por plano e dia)
CREATE TABLE public.reflections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    plan_type TEXT NOT NULL CHECK (plan_type IN ('cronologico', 'sequencial')),
    day_number SMALLINT NOT NULL CHECK (day_number BETWEEN 1 AND 365),
    raw_reference TEXT NOT NULL,
    note_text TEXT NOT NULL CHECK (char_length(note_text) <= 10000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, plan_type, day_number)
);

CREATE TRIGGER trg_reflections_updated_at
    BEFORE UPDATE ON public.reflections
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- 5. Versículos favoritos
CREATE TABLE public.favorites (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    reference_label TEXT NOT NULL,
    verse_text TEXT NOT NULL,
    saved_on DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, reference_label)
);

-- 6. Log idempotente de notificações (impede envio duplicado no GitHub Actions)
CREATE TABLE public.notification_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    channel TEXT NOT NULL CHECK (channel IN ('email', 'telegram')),
    target_local_date DATE NOT NULL,
    day_number SMALLINT NOT NULL CHECK (day_number BETWEEN 1 AND 365),
    sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, channel, target_local_date)
);

-- 7. Segurança: Row Level Security (RLS) em todas as tabelas
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_progress ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reflections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.favorites ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notification_logs ENABLE ROW LEVEL SECURITY;

CREATE POLICY "profiles_self_access" ON public.profiles
    FOR ALL USING (auth.uid() = id) WITH CHECK (auth.uid() = id);

CREATE POLICY "progress_self_access" ON public.user_progress
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "reflections_self_access" ON public.reflections
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "favorites_self_access" ON public.favorites
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "notification_logs_self_read" ON public.notification_logs
    FOR SELECT USING (auth.uid() = user_id);
