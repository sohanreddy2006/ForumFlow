create extension if not exists vector;
create extension if not exists pgcrypto;

create table public.guilds (
  guild_id        bigint primary key,
  guild_name      text not null,
  added_by        bigint not null,
  added_at        timestamptz not null default now(),
  premium         boolean not null default false,
  locale          text not null default 'en',
  embedding_model text not null default 'text-embedding-3-small'
);

create table public.forum_configs (
  id                bigserial primary key,
  guild_id          bigint not null references public.guilds(guild_id) on delete cascade,
  channel_id        bigint not null,
  solved_tag_id     bigint,
  unanswered_tag_id bigint,
  staff_role_ids    bigint[] not null default '{}',
  auto_close_hours  int not null default 72,
  rep_enabled       boolean not null default true,
  search_enabled    boolean not null default true,
  created_at        timestamptz not null default now(),
  unique (guild_id, channel_id)
);

create table public.threads (
  thread_id        bigint primary key,
  guild_id         bigint not null references public.guilds(guild_id) on delete cascade,
  channel_id       bigint not null,
  author_id        bigint not null,
  title            text not null,
  status           text not null default 'open'
                     check (status in ('open', 'solved', 'closed', 'duplicate')),
  solver_id        bigint,
  solved_at        timestamptz,
  duplicate_of     bigint references public.threads(thread_id) on delete set null,
  last_activity_at timestamptz not null default now(),
  created_at       timestamptz not null default now()
);

create table public.kb_chunks (
  id          bigserial primary key,
  guild_id    bigint not null references public.guilds(guild_id) on delete cascade,
  thread_id   bigint not null references public.threads(thread_id) on delete cascade,
  message_id  bigint not null,
  author_id   bigint not null,
  content     text not null,
  is_solution boolean not null default false,
  created_at  timestamptz not null default now(),
  embedding   vector(1536)
);

create table public.reputation (
  guild_id        bigint not null references public.guilds(guild_id) on delete cascade,
  user_id         bigint not null,
  solves          int not null default 0,
  thanks_received int not null default 0,
  streak_weeks    int not null default 0,
  last_solve_at   timestamptz,
  primary key (guild_id, user_id)
);

create index threads_guild_status_idx
  on public.threads(guild_id, status);

create index threads_last_activity_idx
  on public.threads(guild_id, last_activity_at desc);

create index kb_chunks_guild_idx
  on public.kb_chunks(guild_id);

create index kb_chunks_embedding_idx
  on public.kb_chunks using hnsw (embedding vector_cosine_ops);

create index rep_leaderboard_idx
  on public.reputation(guild_id, solves desc);

create or replace function public.match_kb(
  p_guild_id bigint,
  p_query vector(1536),
  p_threshold float default 0.72,
  p_limit int default 5,
  p_solved_only boolean default false
)
returns table (
  thread_id bigint,
  message_id bigint,
  content text,
  similarity float,
  is_solution boolean
)
language sql
stable
as $$
  select
    c.thread_id,
    c.message_id,
    c.content,
    1 - (c.embedding <=> p_query) as similarity,
    c.is_solution
  from public.kb_chunks c
  join public.threads t on t.thread_id = c.thread_id
  where c.guild_id = p_guild_id
    and (not p_solved_only or t.status = 'solved')
    and 1 - (c.embedding <=> p_query) > p_threshold
  order by c.embedding <=> p_query asc
  limit p_limit;
$$;

alter table public.guilds enable row level security;
alter table public.forum_configs enable row level security;
alter table public.threads enable row level security;
alter table public.kb_chunks enable row level security;
alter table public.reputation enable row level security;
