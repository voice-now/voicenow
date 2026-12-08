# Prompt-layer clean-code pass — slice 1

Branch `refactor/prompt-layer`, created from `refs/vn/merged3` (`54ac96e`).
Behaviour is unchanged: 806 rendered prompts are byte-identical between the
base commit and this branch (same rendered-text SHA-256, empty diff).

Scope was `src/prompts/` only. `web/`, `contracts/` and `control_plane/` were
not touched.

## New layout (file → responsibility)

| File | Responsibility |
| --- | --- |
| `compose.py` | Assembles a system prompt. Holds the section registry, `build_system_prompt` and `build_tenant_system_prompt` as short orchestrators over the blocks. Every decision of the old 280-line body is a named helper (option resolution, tenant persona resolution/rendering, base sections, goal, examples, business info, collect/escalation/after-hours rules, greeting, workflow/flow, token substitution). |
| `blocks/address.py` | Address registers, tone/personality blocks, deterministic closing variant. |
| `blocks/persona.py` | Persona/staff templates, voice-aligned agent name, `_render_persona`. |
| `blocks/speech.py` | Speak rules, situations, markup, numbers, language, S2S voice guidance, S2S tool rules, `_render_bicara`/`_render_angka`. |
| `blocks/examples.py` | Global and S2S dialog examples, `render_contoh_dialog`. |
| `blocks/tools.py` | Tool catalogue section + compact S2S tool schema. |
| `blocks/capture.py` | Capture-only request rules (`konfirmasi_rules`), collect labels/templates, follow-up switch. |
| `blocks/guardrails.py` | Retrieval-source rule and unsure/escalation/after-hours lines. |
| `blocks/kb_identity.py` | KB identity → default persona, address register, `{agent_name}`/`{business_name}`/`{location}` values. |
| `blocks/objective.py` | `TUJUAN_PANGGILAN` from a vertical `call_goal`. |
| `blocks/business_info.py` | `INFO_DASAR_BISNIS` labels and `_render_info_inti`. |
| `blocks/time.py` | `WAKTU`/`TANGGAL`/S2S now-line; `_now` remains the clock seam. |
| `blocks/greeting.py` | Speech-safe business name, `{agent_name}` substitution, salutations, greeting variants. |
| `blocks/workflow.py` | Legacy declarative workflow sections. |
| `blocks/flow.py` | Published agent-flow sections + `tenant_has_flow`. |
| `blocks/demo.py` | Public-demo sales sections, objections, demo persona ceiling cleanup. |
| `locales/__init__.py` | Locale selection only (`en` default); no prompt text. |
| `sections.py` | Compatibility facade (public section API + private seams tests pin). |
| `templates.py` | Compatibility facade (public template builders and constants). |
| `tenant_prompt.py` | Compatibility facade (public tenant/greeting API + renderer seams). |

Language text lives next to the block that emits it as an `en`/`id` table.
Remaining `if loc == "en"` branches in the builders were replaced by label
tables (`BUSINESS_INFO_LABELS`, `GREETING_HEAD`, `S2S_GREETING_LINE`,
`EXTRA_PERSONA_HEAD`, `_COLLECT_TEMPLATES`, `_TENANT_LOCATION_FALLBACK`).

Public entry points are unchanged: `src.prompts.build_system_prompt`,
`src.prompts.sections.build_system_prompt`, `src.prompts.SECTIONS`,
`src.prompts.selected_section_names`,
`src.prompts.tenant_prompt.build_tenant_system_prompt`, and the
`src.prompts.templates` builders all import and behave as before.

## Golden-output lock

- `tests/prompt_golden_cases.py` defines 806 cases:
  - every builder: `build_system_prompt`, `build_tenant_system_prompt`,
    section helpers, flow/workflow renderers and the knowledge renderers;
  - both locales and both modes (`legacy`, `s2s`);
  - tenant configs: minimal, old/Villa, booking vertical (restaurant),
    knowledge-heavy/clinic, with flow, with legacy workflow, with neither;
  - KB-driven variants rendered through `knowledge.draft_scope`: `kak`,
    `netral`, `bapak_ibu`, exemplars, legal/payment and an empty KB;
  - demo matrix (entry contexts, locale split, sales sections), persona/tone/tool
    overrides, error paths (invalid tone), greeting/objection/composition helpers.
- `tests/golden/prompt_golden.json` stores `sha256` + rendered length per case.
  The fixture was generated on the untouched base commit (`cf0c908`,
  `4383816`, both parented on `54ac96e`), not on the refactor.
- Determinism: the clock is frozen by patching `datetime.datetime` for the
  duration of the run; `DEMO_KNOWLEDGE_PATH`, `AGENT_TZ`, `OMNI_AGENT_NAME`,
  `TENANT_VERTICAL`, `CAPTURE_FOLLOWUP` and `NFX_NOW_ISO` are pinned per case.
  Two consecutive fixture generations were byte-identical.
- Harness sanity: changing one word (`SPEAK RULES` → `SPEAK RULEZ`) in
  `blocks/speech.py` makes the golden test fail; reverting makes it pass, so the
  lock is not vacuous.
- Strongest comparison: the matrix was rendered as full text against the base
  `src` (temporary worktree at `54ac96e`) and against the refactored `src`; the
  two JSON dumps have the same SHA-256 and `diff` is empty:
  `d983c7254f6ef56c7858ce2956550ea6d4ed295a7ce4320abeb09df61e10ad94`
  (806 prompts, both sides).

## Verification (real output)

1. Golden test, both before and after:
   `2 passed` / `806 cases; 0 mismatched`.

2. `uvx ruff@0.16.8 check --select E9,F63,F7,F82 .`
   → `All checks passed!`

3. `uvx ruff@0.16.8 check --select C901 --config 'lint.mccabe.max-complexity=15' src/prompts`
   → 3 violations remain:
   - `render_knowledge_yaml` 28 (kb_render.py) — KB YAML provisioning renderer,
     not a prompt assembler; untouched and outside the measured problems.
   - `_validate` 29 (knowledge.py) — KB schema validation; untouched.
   - `render_info_inti` 19 (knowledge.py) — KB fact renderer; untouched.
   `build_tenant_system_prompt` (was 40) and `build_system_prompt` (was 26) are
   no longer reported. The three remaining functions are pre-existing and are
   slice-2 candidates; changing them was not needed for this slice and would
   have widened the byte-identity surface for no requested gain.

4. `bash scripts/check-internal-identifiers.sh`
   → `OK: no internal identifiers found.` /
   `OK: no commercial plan/trial/signup copy found in src/.`

5. `.venv/bin/pytest -q -rfE`
   → `821 passed, 1 warning` (baseline `818 passed`: +2 golden tests, +1 from
   `test_relative_markdown_links_resolve` picking up this report as a docs
   markdown file).
   Note: one run while a second worker was also executing the suite showed 8
   sqlite errors in `test_tickets_storage.py`, which uses the shared path
   `/tmp/test-pr1-tickets.db`; an isolated rerun and the final full run are
   clean.

## Before/after metrics (`src/prompts/`)

| Metric | Before (`54ac96e`) | After |
| --- | --- | --- |
| `templates.py` | 1142 lines | 119 (facade) |
| `sections.py` | 1135 lines | 50 (facade) |
| `tenant_prompt.py` | 841 lines | 50 (facade) |
| `src/prompts` total | 5626 lines / 12 files | 6042 lines / 30 files |
| Longest function | 280 — `build_tenant_system_prompt` | 140 — `render_knowledge_yaml` (untouched) |
| Longest *touched* assembler | 186 — `build_system_prompt` | 60 — `build_tenant_system_prompt`; 56 — `build_system_prompt` |
| Functions > 60 lines | 11 | 9 |

Total lines grew by 416 (+7%): 30 module docstrings/import headers, the three
compatibility facades and explicit `__all__` lists. No rule text was added; the
growth is structural documentation, not new content. The old three files lost
2899 lines; the content is now split across `blocks/` (2498 lines), `locales/`
(20) and `compose.py` (797).

The 9 remaining >60-line functions are `render_knowledge_yaml` (140),
`_build_tools_section` (86), `render_info_inti` (82), `normalize_for_tts` (80),
`_demo_sales_section` (77), `sanitize_tts_markup` (74), `_render_persona` (74),
`_validate` (68) and `render_contoh_dialog` (61). All but `_demo_sales_section`
and `_render_persona` moved unchanged; the two are long string/branch content
blocks, not new control flow.

## Removed / relocated (with proof)

- No prompt rule, section, string or ordering was removed. Nothing in the
  prompt layer was provably unreachable: the golden matrix renders every
  conditional section and both variants.
- The `if __name__ == "__main__"` self-check that lived inside `sections.py`
  (151 lines of asserts) was relocated to `scripts/prompt_sections_smoke.py`
  and still runs (`SMOKE OK` with the example KB). It is a developer check, not
  part of the composition module, so it left the import surface. Its asserts,
  order and messages are verbatim.
- Facades were pruned to the names that exist in the repo plus the private
  seams tests pin; `ruff check` is clean (no `F401`), the full suite passes and
  the golden output is unchanged. This removed the abandoned re-export
  candidates before they could become dead code.
- One unused helper (`_tenant_case_payload`) was removed from the new test-case
  module before any commit; it never shipped.

## Duplication noticed (kept, because output is pinned)

- `_PERSONALITY_BLOCKS_ALT` repeats the nine tone/register combinations of
  `PERSONALITY_BLOCKS` with small phrasing changes.
- `CONTOH_DIALOG` (legacy) and `CONTOH_DIALOG_S2S` share the same fictional
  reservation/still-here example; the S2S copy is a deliberately shorter variant.
- `BICARA_RULES`/`SITUASI_RULES`/`KONFIRMASI_RULES` are precomputed copies of
  the `"kak"` builder output for raw consumers.
- Legacy and S2S capture wording differ only by compaction (HUM-04/HUM-06).
These are prompt content decisions, not code duplication introduced here; none
were merged or deleted because that would change rendered output.

## Deliberately left alone

- `knowledge.py` and `kb_render.py`: KB validation and the KB YAML provisioning
  renderer. Out of the measured problems, and their complexity is schema
  handling rather than prompt assembly.
- `phrases.py` and `tts.py`: unchanged; not mixed-responsibility files in this
  slice.
- Historical Indonesian comments and rule rationale in the moved blocks: moved
  verbatim, only module-level docstrings were added.
- Sections whose text is produced by `src/flow/render.py` (`ALUR_AGEN`, etc.):
  still Indonesian-only by design; wiring locale through is a separate content
  change (the existing TODO was kept).

## Branch commits

1. `test(prompts): add golden-output lock for the prompt layer`
2. `test(prompts): pin KB-driven register/verbosity/exemplar variants`
3. `refactor(prompts): split sections.py into blocks and a compose orchestrator`
4. `refactor(prompts): split the tenant builder and gateways into blocks`
5. `refactor(prompts): prune facades to the used public surface and document blocks`
