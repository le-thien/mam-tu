-- ============================================================================
-- Mầm Từ — PostgreSQL Migration 001: Lược đồ dữ liệu cốt lõi, Shadowing & RLS
-- Tuân thủ chuẩn hiệu năng & bảo mật PostgreSQL / Supabase
-- ============================================================================

create extension if not exists pgcrypto;

-- 1. Người học (learners)
create table if not exists public.learners (
  user_id uuid primary key default gen_random_uuid(),
  email text not null unique,
  password_hash text not null,
  timezone text not null default 'Asia/Ho_Chi_Minh',
  preferred_accent text not null default 'en-US' check (preferred_accent in ('en-GB', 'en-US')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Bảng phiên đăng nhập phía máy chủ (không lưu token nhạy cảm phía client)
create table if not exists public.auth_sessions (
  session_id text primary key,
  user_id uuid not null references public.learners(user_id) on delete cascade,
  csrf_token text not null,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);
create index if not exists idx_auth_sessions_user_id on public.auth_sessions(user_id);

-- Bảng lưu OAuth token Google phía máy chủ (tách biệt hoàn toàn khỏi dữ liệu trả về client)
create table if not exists public.google_oauth_tokens (
  user_id uuid primary key references public.learners(user_id) on delete cascade,
  google_email text not null,
  access_token text not null,
  refresh_token text,
  expires_at timestamptz,
  scopes text not null,
  updated_at timestamptz not null default now()
);

-- 2. Buổi học (lessons) — duy nhất theo (user_id, local_date)
create table if not exists public.lessons (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.learners(user_id) on delete cascade,
  local_date date not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint uq_lessons_user_date unique (user_id, local_date)
);
create index if not exists idx_lessons_user_date_desc on public.lessons(user_id, local_date desc);

-- 3. Mục từ & dạng từ (lesson_words)
create table if not exists public.lesson_words (
  id uuid primary key default gen_random_uuid(),
  lesson_id uuid not null references public.lessons(id) on delete cascade,
  user_id uuid not null references public.learners(user_id) on delete cascade,
  parent_id uuid references public.lesson_words(id) on delete cascade,
  term text not null,
  normalized_term text not null,
  pos text not null default '',
  ipa_gb text not null default '',
  ipa_us text not null default '',
  meaning_vi text not null default '',
  meaning_en text not null default '',
  examples_json jsonb not null default '[]'::jsonb,
  audio_gb_url text not null default '',
  audio_us_url text not null default '',
  source_name text not null default 'manual',
  license_note text not null default '',
  completed_round smallint not null default 0 check (completed_round between 0 and 3),
  wrong_count integer not null default 0,
  next_review_date date,
  sort_order integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index if not exists uq_lesson_words_dedup
  on public.lesson_words(lesson_id, coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), normalized_term, pos);
create index if not exists idx_lesson_words_lesson_id on public.lesson_words(lesson_id, sort_order);
create index if not exists idx_lesson_words_user_review on public.lesson_words(user_id, next_review_date);

-- 4. Lượt học (study_attempts) — chống ghi trùng bằng operation_id
create table if not exists public.study_attempts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.learners(user_id) on delete cascade,
  lesson_word_id uuid not null references public.lesson_words(id) on delete cascade,
  round smallint not null check (round between 1 and 3),
  outcome text not null check (outcome in ('correct', 'wrong')),
  typed_text text not null default '',
  attempted_at timestamptz not null default now(),
  operation_id text not null unique
);
create index if not exists idx_study_attempts_word on public.study_attempts(lesson_word_id, attempted_at desc);

-- 5. Lượt đọc (pronunciation_attempts)
create table if not exists public.pronunciation_attempts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.learners(user_id) on delete cascade,
  lesson_word_id uuid not null references public.lesson_words(id) on delete cascade,
  mode text not null check (mode in ('word', 'sentence')),
  locale text not null check (locale in ('en-GB', 'en-US')),
  example_text text not null default '',
  score numeric(5,2) not null check (score between 0 and 100),
  score_type text not null check (score_type in ('pronunciation', 'transcript_match')),
  feedback_json jsonb not null default '{}'::jsonb,
  operation_id text not null unique,
  created_at timestamptz not null default now()
);
create index if not exists idx_pron_attempts_word on public.pronunciation_attempts(lesson_word_id, created_at desc);

-- 6. Shadowing hằng ngày (shadowing_sets, shadowing_sentences, shadowing_attempts)
create table if not exists public.shadowing_sets (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.learners(user_id) on delete cascade,
  local_date date not null,
  title_en text not null,
  topic text not null,
  source text not null check (source in ('gemini', 'curated')),
  version smallint not null default 1,
  created_at timestamptz not null default now(),
  constraint uq_shadowing_user_date unique (user_id, local_date)
);
create index if not exists idx_shadowing_sets_user_date on public.shadowing_sets(user_id, local_date desc);

create table if not exists public.shadowing_sentences (
  id uuid primary key default gen_random_uuid(),
  set_id uuid not null references public.shadowing_sets(id) on delete cascade,
  position smallint not null check (position >= 1),
  text_en text not null,
  chunked_en text not null default '',
  translation_vi text not null,
  context_note text not null default '',
  review_terms_json jsonb not null default '[]'::jsonb,
  audio_gb_url text not null default '',
  audio_us_url text not null default '',
  typing_status text not null default 'untested' check (typing_status in ('untested', 'matched', 'mismatch')),
  answer_revealed boolean not null default false,
  constraint uq_shadowing_sentence_pos unique (set_id, position)
);
create index if not exists idx_shadowing_sentences_set on public.shadowing_sentences(set_id, position);

create table if not exists public.shadowing_attempts (
  id uuid primary key default gen_random_uuid(),
  sentence_id uuid not null references public.shadowing_sentences(id) on delete cascade,
  user_id uuid not null references public.learners(user_id) on delete cascade,
  locale text not null check (locale in ('en-GB', 'en-US')),
  score_type text not null check (score_type in ('pronunciation', 'transcript_match')),
  score numeric(5,2) not null check (score between 0 and 100),
  feedback_json jsonb not null default '{}'::jsonb,
  operation_id text not null unique,
  created_at timestamptz not null default now()
);
create index if not exists idx_shadowing_attempts_sentence on public.shadowing_attempts(sentence_id, created_at desc);

-- 7. Lần xuất Google Docs (doc_exports)
create table if not exists public.doc_exports (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.learners(user_id) on delete cascade,
  lesson_id uuid not null references public.lessons(id) on delete cascade,
  recipient_email text not null,
  creator_email text not null default '',
  status text not null check (status in ('pending', 'created_share_failed', 'completed', 'failed')),
  doc_id text not null default '',
  doc_url text not null default '',
  error_code text not null default '',
  error_message text not null default '',
  operation_id text not null unique,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists idx_doc_exports_user_lesson on public.doc_exports(user_id, lesson_id, created_at desc);

-- Khóa chống trùng chung cho thao tác lưu buổi học idempotent
create table if not exists public.idempotency_keys (
  operation_id text primary key,
  user_id uuid not null references public.learners(user_id) on delete cascade,
  scope text not null,
  response_json jsonb not null,
  created_at timestamptz not null default now()
);

-- Row Level Security (RLS) chuẩn Supabase
alter table public.learners enable row level security;
alter table public.auth_sessions enable row level security;
alter table public.google_oauth_tokens enable row level security;
alter table public.lessons enable row level security;
alter table public.lesson_words enable row level security;
alter table public.study_attempts enable row level security;
alter table public.pronunciation_attempts enable row level security;
alter table public.shadowing_sets enable row level security;
alter table public.shadowing_sentences enable row level security;
alter table public.shadowing_attempts enable row level security;
alter table public.doc_exports enable row level security;
alter table public.idempotency_keys enable row level security;

create policy "learners_own_row" on public.learners
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "lessons_own_rows" on public.lessons
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "lesson_words_own_rows" on public.lesson_words
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "study_attempts_own_rows" on public.study_attempts
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "pronunciation_attempts_own_rows" on public.pronunciation_attempts
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "shadowing_sets_own_rows" on public.shadowing_sets
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "shadowing_sentences_own_rows" on public.shadowing_sentences
  for all to authenticated
  using (exists (
    select 1 from public.shadowing_sets s
    where s.id = set_id and s.user_id = (select auth.uid())
  ))
  with check (exists (
    select 1 from public.shadowing_sets s
    where s.id = set_id and s.user_id = (select auth.uid())
  ));

create policy "shadowing_attempts_own_rows" on public.shadowing_attempts
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "doc_exports_own_rows" on public.doc_exports
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

