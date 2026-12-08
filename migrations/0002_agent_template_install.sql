-- ---------------------------------------------------------------------------
-- 0002 — Agent template installation
--
-- The API installs an agent template (onboarding "Choose an agent template"
-- step and the Flow page) through the single RPC `apply_agent_template_draft`.
-- Without it every template install answers 503 and onboarding stops at step 2,
-- so the baseline alone is not a working install.
--
-- Idempotent: `docker compose` re-runs every migration on each `db-init`.
-- ---------------------------------------------------------------------------

-- Existing automations may be customized or active. Only an installation
-- managed by the agent-template picker is unique; owners may keep independent
-- copies of the same template.
alter table public.automations add column if not exists install_origin text not null default 'manual';
alter table public.automations drop constraint if exists automations_install_origin_check;
alter table public.automations add constraint automations_install_origin_check
  check (install_origin in ('legacy','manual','agent_template'));

create unique index if not exists automations_agent_preset_once
  on public.automations (tenant_id, template_id)
  where install_origin = 'agent_template';

-- One row per (tenant, request) so a retried install replays the same outcome
-- instead of installing a second copy.
create table if not exists public.agent_template_applications (
  tenant_id    uuid not null references public.tenants(id) on delete cascade,
  request_id   uuid not null,
  request_hash bytea not null,
  outcome      jsonb not null,
  primary key (tenant_id, request_id)
);

alter table public.agent_template_applications enable row level security;
revoke all on public.agent_template_applications from public, anon, authenticated;
grant select, insert on public.agent_template_applications to service_role;

create or replace function public.apply_agent_template_draft(
  p_tenant uuid, p_request uuid, p_template text, p_vertical text, p_flow jsonb,
  p_presets jsonb, p_links jsonb, p_phone text, p_replace boolean
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  cfg jsonb;
  published jsonb;
  current_flow jsonb;
  new_flow jsonb;
  spec jsonb;
  preset text;
  row_id uuid;
  candidates uuid[];
  active_count integer;
  linked_ids text[];
  notes text[] := '{}';
  installed jsonb := '{}'::jsonb;
  prior public.agent_template_applications%rowtype;
  fingerprint bytea := sha256(convert_to(jsonb_build_array(p_template,p_vertical,p_phone,p_replace)::text,'UTF8'));
  result jsonb;
begin
  select agent_config_draft, agent_config into strict cfg, published
    from public.tenants where id=p_tenant for update;
  current_flow := cfg->'flow';
  select * into prior from public.agent_template_applications
    where tenant_id=p_tenant and request_id=p_request;
  if found then
    if prior.request_hash <> fingerprint then
      raise exception using errcode='22023', message='template request conflict';
    end if;
    -- A lost reply may be retried after the owner edited or replaced the draft.
    return prior.outcome || jsonb_build_object('draft', current_flow);
  end if;
  new_flow := case when not p_replace and current_flow->>'template'=p_template
                   then current_flow else p_flow end;
  for spec in select value from jsonb_array_elements(p_presets) loop
    preset := spec->>'template_id';
    select array_agg(n->>'automation') into linked_ids
      from jsonb_array_elements(coalesce(current_flow->'needs','[]') ||
                                coalesce(published->'flow'->'needs','[]')) n
      where coalesce(n->>'automation','') <> '';
    select array_agg(id order by (install_origin='agent_template') desc,
                     coalesce(id::text=any(linked_ids),false) desc,
                     (status='active') desc, created_at, id),
           count(*) filter (where status='active')
      into candidates, active_count from public.automations
      where tenant_id=p_tenant and template_id=preset and install_origin in ('agent_template','legacy');
    row_id := candidates[1];
    if active_count > 1 or (cardinality(candidates)>1 and not exists (
      select 1 from public.automations where id=row_id
        and (install_origin='agent_template' or id::text=any(linked_ids) or status='active'))) then
      notes := array_append(notes,format('Several versions of %s exist. Choose the one used in Automations.',spec->'version'->>'name'));
      continue;
    end if;
    if row_id is null then
      insert into public.automations(tenant_id,template_id,install_origin,status,audience,live,draft)
        values (p_tenant,preset,'agent_template','draft',spec->>'audience',spec->'version',spec->'version')
        returning id into row_id;
      if (spec->>'activate')::boolean and spec->>'audience'='team' and not exists
          (select 1 from public.automations where tenant_id=p_tenant and template_id=preset and status='active') then
        update public.automations set status='active',activated_at=now() where id=row_id;
      elsif spec->>'audience'='team' then
        notes := array_append(notes,format('Review %s in Automations before activating it.',spec->'version'->>'name'));
      end if;
    else
      -- Claim only the existing record. An owner's edited content, off switch
      -- and published version are never reset when a preset is reused.
      update public.automations set install_origin='agent_template' where id=row_id and install_origin='legacy';
    end if;
    installed := installed || jsonb_build_object(preset,row_id);
  end loop;
  new_flow := jsonb_set(new_flow,'{needs}',coalesce((
    select jsonb_agg(case when coalesce(n->>'automation','')='' and installed ? (p_links->>(n->>'lib'))
                      then n || jsonb_build_object('automation',installed->>(p_links->>(n->>'lib')))
                      else n end order by ord)
    from jsonb_array_elements(new_flow->'needs') with ordinality items(n,ord)
  ),'[]'::jsonb));
  cfg := coalesce(cfg,'{}') || jsonb_build_object('flow',new_flow);
  if p_phone <> '' then cfg := cfg || jsonb_build_object('admin_phone',p_phone); end if;
  update public.tenants set agent_config_draft=cfg where id=p_tenant;
  result := jsonb_build_object('automations_installed', array(select jsonb_object_keys(installed) order by 1),
                               'notes',notes);
  insert into public.agent_template_applications values (p_tenant,p_request,fingerprint,result);
  return result || jsonb_build_object('draft',new_flow);
end $$;

revoke all on function public.apply_agent_template_draft(uuid,uuid,text,text,jsonb,jsonb,jsonb,text,boolean)
  from public, anon, authenticated;
grant execute on function public.apply_agent_template_draft(uuid,uuid,text,text,jsonb,jsonb,jsonb,text,boolean)
  to service_role;
