# Run 3d — Architect parity for the graph form editor

Branch: `run3d-architect-parity` (base `refs/vn/main-3a`). Code commit: `e010475`.
Form editor only: `web/app/(app)/agents/alur/graf` and `web/components/flow/graph-editor`.
The `web/app/(app)/agents/alur/page.tsx` step-list editor is untouched.

## File tree (changed files, line counts after the run)

```
web/app/(app)/agents/alur/graf/page.tsx                 73   unchanged
web/components/flow/graph-editor/
  GraphEditorShell.tsx                                210   rewritten layout + state
  Inspector.tsx                                       173   new: header + 4 tabs
  NodeList.tsx                                        182   rewritten as node cards
  NodePalette.tsx                                     117   new: anchored add menu
  EditorToolbar.tsx                                    62   new: Save/count/validation line
  ProblemsPill.tsx                                    101   new: pinned problems pill
  MessageField.tsx                                    178   new: mode + variables picker
  NodeForm.tsx                                         57   header moved to Inspector
  NodeFields.tsx                                      187   Say/Prompt use MessageField
  node-icons.ts                                        25   new shared type icons
  model-palette.ts                                     55   new pure palette order/keys
  model-errors.ts                                     106   problem helpers
  model-expressions.ts                                154   insertVariable helper
  model.ts                                             16   re-exports model-palette
  ValidationBanner.tsx                                 --   deleted (pill + count replace it)
web/components/ui/popover.tsx                          31   new Radix popover wrapper
web/lib/i18n/dictionaries/graph-editor.en.ts          279
web/lib/i18n/dictionaries/graph-editor.id.ts          478
web/tests/graph-editor-model.test.mjs                 443
```

All component files are ≤ 300 lines and the page is 73 lines (limit 400).

## Reference patterns implemented

- **Inspector tabs**: `General | Knowledge | Tests | Edges`, active tab has a dark
  underline; arrow keys and Home/End move between tabs (Radix Tabs), focus ring visible.
- **Inspector header**: `<node id> · <type>` with duplicate and delete icon buttons at the
  right; selecting a different node resets the inspector to General.
- **Node cards in the list**: hairline-bordered rounded card, type icon, id, type label,
  one-line summary, footer with a black circular `+` handle and move-first/duplicate/delete.
  When the server refused the save the card gets a red outline, a red reason line and a
  count badge.
- **Palette as a menu**: 200 px floating panel anchored to a card's `+` handle, one column,
  icon + label only, no headings/dividers/descriptions, our seven types in the order
  Say, Prompt agent, Tool, Update state, Handoff, Wait, End. Arrow keys/Home/End/Enter work;
  Escape closes and returns focus to the handle; the active row is highlighted and the
  trigger + handle have visible focus rings.
- **Problems in three places, one state**: card outline + reason, the pinned bottom-left
  `N problems` pill (opens a jump list, including graph-wide messages), and the count next
  to Save in the slim toolbar; field errors stay inline under their field.
- **Say message editor**: `Literal | Prompt` segmented control. Per the coordinator's
  decision, **Prompt is disabled** with an inline note because the engine cannot execute it
  yet; an existing `mode: "prompt"` document still opens with the segment selected (muted)
  and can be switched back to Literal without losing the text.
- **Variables**: helper line under the textarea opens a picker popover; choosing a variable
  inserts the engine's token at the caret (replacing a typed brace, and replacing a
  selection). Empty picker states are honest ("No variables yet…").
- **Prompt agent**: keeps the same textarea and variable picker as Say, without the mode
  control (the node has no message mode in the schema).
- **Knowledge / Tests**: honest not-built empty states with an icon, a title and an
  explanation; no controls that would pretend to store something. Nothing is invented.
- **Layout**: node list left, inspector right at a fixed 380 px, slim toolbar above the list
  (Save, same problems count, "server validation" sentence), pill pinned at the bottom left.
  Below `xl` the panes stack; no horizontal overflow at 420 px.

## Deferred (not built in this run, by the spec)

Canvas and dotted background, floating canvas toolbar, top bar (`{ } Vars`, Preview,
Publish), Tools page, Agent page, voice rows / Realtime mode, node groups, Subagent and
phone-transfer nodes, drag-and-drop wiring, and any Knowledge/Tests feature. Node ids are
not renameable in this run (unchanged from 3a).

## Problems pipeline

```
POST/PATCH 400 {errors:[{path,message}]}
  → lib/flow/graph-api.parseGraphErrors         (unchanged)
  → mapServerErrors(errorDoc, errors)           stable snapshot of the refused document
      MappedErrors { byNode, graph, total }
  → node row     nodeProblemReasons / nodeProblemCount
  → toolbar      problems = mapped.total
  → pill         same mapped; problemGroups(order) in flow order + mapped.graph
  → field        messagesAt(mapped, selectedId, path) (unchanged)
  → node level   nodeLevelMessages (paths with no field, shown at the top of General)
```

The mapping uses the document that produced the errors, so editing or adding nodes after a
refused save cannot move a message onto a different node. The pill and the count both read
`mapped.total`; they cannot disagree.

## Verification

- `npm run typecheck` — pass (exit 0).
- `npm run lint` — pass (0 errors; the repo's 98 pre-existing warnings, none in the changed
  files).
- `npm run build` — pass (exit 0), `/agents/alur/graf` compiled.
- `node --test tests/graph-editor-model.test.mjs tests/graph-editor-api.test.mjs` — 31/31
  pass, including the unchanged round-trip identity and the new coverage: problems map to
  the row/field/group, palette order and key grammar, `{name}` insertion at the caret.
- `node --test` (whole web suite) — 244 pass, 1 pre-existing failure:
  `tests/policy-reader.test.mjs` asserts `lib/env.ts` contains `NEXT_PUBLIC_API_BASE_URL`,
  but `lib/env.ts` now re-exports `lib/runtime-env`; neither file is touched by this run.
- Browser QA (real page component with a mocked flow API, Chromium 1440×980 and 420×900):
  4 tabs and keyboard tab movement; palette order, ArrowDown/Home/End/Enter, Escape with
  focus returned to the handle; exactly 380 px inspector; a refused save shows the red row,
  reason, inline message, toolbar count and pill; pill jump selects the node and closes the
  panel; variable insert at the caret; no console/page errors; no horizontal overflow.

## Known mismatches / follow-ups

- **Engine: say prompt mode** — the schema declares `message.mode = "prompt"` but
  `src/flow/graph/validate.py` (`RUN1_SAY_MODES = ("literal",)`) still refuses it. The
  control is disabled with an honest note instead of letting a tenant write an unsavable
  document; do not enable the segment until the validator and compiler run prompt mode.
- **Placeholder syntax differs from the reference**: ElevenLabs uses `{{name}}`, the engine's
  `compile._fill` substitutes single-brace `{name}`. Following the coordinator's decision,
  the helper and picker insert `{name}` so the editor writes what the engine executes; decide
  later whether to teach `_fill` to accept both syntaxes.
- Live server validation was not exercised (no backend/tenant running here); the save-refusal
  envelope came from a mocked API in browser QA. The Python validator and the browser QA
  should be re-run against a live tenant.
- Edge list copy `{n} edges` reads "1 edges"; this is pre-existing copy, left untouched.

## Commit

`e010475 feat(flow): Architect-style inspector and node palette (run 3d)`
