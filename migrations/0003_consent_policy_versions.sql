-- ---------------------------------------------------------------------------
-- 0003 — Consent policy versions must match the shipped policy metadata
--
-- `has_current_consent()` (and therefore `begin_console_agent_publish`) accepts
-- only a `public.consents` row whose doc/terms/privacy versions equal
-- `current_consent_versions()`. The baseline pinned 'c1'/'v1'/'v1', while the
-- dashboard writes whatever `GET /api/policy` reports
-- (src/policy_metadata.py: c1.6 / v1.9 / v1.7). The two drifted apart, so a
-- consent accepted in the real UI never satisfied the publish gate and every
-- publish answered 409 consent_required.
--
-- Keep these three values in sync with src/policy_metadata.py.
-- tests/test_consent_versions_match_policy.py fails when they drift again.
-- ---------------------------------------------------------------------------

create or replace function public.current_consent_versions()
returns table (doc_version text, terms_version text, privacy_version text)
language sql
immutable
as $$
  select 'c1.6'::text as doc_version,
         'v1.9'::text as terms_version,
         'v1.7'::text as privacy_version
$$;

revoke all on function public.current_consent_versions() from public, anon, authenticated;
grant execute on function public.current_consent_versions() to service_role;
