# ClarifyFlow Supabase Database Migrations

## Migration Order

1. `migrations/0001_initial_projects_and_sources.sql` — Creates `public.projects`, `public.project_sources`, indexes, `FORCE ROW LEVEL SECURITY` policies, staleness trigger, and the `SECURITY INVOKER` `create_project_with_sources` RPC.

## Security Model

- All user-facing reads and writes execute through FastAPI using the authenticated user's verified Supabase JWT (`Authorization: Bearer <access_token>`) and the Supabase publishable key (`apikey`).
- `SUPABASE_SERVICE_ROLE_KEY` is never used for ordinary project or source CRUD operations.
- PostgreSQL Row Level Security (`owner_id = auth.uid()`) ensures User A can never read, modify, delete, or attach sources to User B's projects.
- `create_project_with_sources` uses `SECURITY INVOKER` so PostgreSQL executes the atomic transaction under the caller's `auth.uid()` and enforces RLS.

## Future Private Storage (Deferred)

- Document uploads in later prompts will use a **private** Supabase Storage bucket with path prefixes scoped to `{owner_id}/{project_id}/...` and RLS storage policies verifying project ownership. Never create a public bucket for confidential client files.

## Applying Migrations to a Development Project

Using Supabase CLI (linked to a **development** project only — never reset a production database without explicit approval and backups):

```powershell
supabase db push
```

Or execute `supabase/migrations/0001_initial_projects_and_sources.sql` inside the Supabase Dashboard SQL Editor for your development project.
