# VoiceNow Design System (`DESIGN.md`)

**Status:** Locked Canonical System (12 Dec 2026)  
**Scope:** Open-Source Self-Hosted App (`voicenow`) — aligned with the public `VoiceNow.id` web surface and compatible VoiceNow plugins.
**Mandatory Rule:** Every UI/UX change in this repository MUST read and follow this file, use **100% shadcn/ui (`new-york`) + Lucide icons**, and pass `node web/scripts/ui-gate.mjs` before completion.

---

## 1. Product Truth & Design Character

- **Product:** Self-hosted AI Receptionist for WhatsApp Business (chats, voice notes `STT → LLM → TTS`, built-in webchat, Human Inbox, RAG knowledge base, flows, and guided Meta BYO setup).
- **Channel honesty:** WhatsApp is the active third-party channel alongside built-in webchat. Live voice calls and disabled channel stubs (Messenger, Instagram, TikTok) must never be advertised as active in UI copy.
- **Character:** Modern minimalist B2B SaaS — crisp zinc neutrals, single VoiceNow Teal brand signal, hairline 1px borders, tabular numbers, zero decorative clutter, zero card-in-card nesting.
- **Anti-patterns (Forbidden):**
  - Ant Design (`antd`) or mixed component libraries outside shadcn/ui
  - Raw `#hex`, `rgb(...)`, or `rgba(...)` literals inside `web/components/` (all colors live in CSS tokens & `web/lib/design/tokens.ts`)
  - Heavy drop shadows (`shadow-lg`, `shadow-xl`, `shadow-2xl`, `shadow-[...]`) on standard cards
  - Card-inside-card nesting, decorative status dots (`●`) next to headings/tabs, or boxed segmented tracks around top-level feature tabs
  - `transition: all`, or animating `width` / `height` / `top` / `left` (animate `transform` and `opacity` only; obey `prefers-reduced-motion: reduce`)
  - `overflow-x: hidden` or `100vw` on `html`/`body` (use `overflow-x: clip`)

---

## 2. Color & Semantic Tokens (`web/app/globals.css` + `web/lib/design/tokens.ts`)

| Token | Hex | HSL / Role | Usage |
|---|---|---|---|
| `--background` | `#F4F4F5` | Zinc 100 | App canvas & subtle stage background |
| `--surface` / `--muted` | `#FAFAFA` | Zinc 50 | Slim icon rail, table headers, subtle panes |
| `--card` / `--popover` | `#FFFFFF` | Pure White | Primary cards, list panes, workspace detail panels, dialogs |
| `--foreground` | `#09090B` | Zinc 950 | Primary headings & body ink |
| `--muted-foreground` | `#52525B` | Zinc 600 | Secondary labels, captions, helper hints (WCAG AA compliant) |
| `--border` | `#E4E4E7` | Zinc 200 | 1px hairline borders on all cards, panes, and dividers |
| `--input` | `#D4D4D8` | Zinc 300 | Default form input & select border |
| `--primary` | `#0F766E` | VoiceNow Teal | Primary CTAs, active tabs, focus rings, primary chart series |
| `--primary-hover` | `#0D635C` | Deep Teal | Hover state on primary buttons |
| `--primary-foreground` | `#FFFFFF` | White | Text/icons on `--primary` |
| `--accent` (soft) | `#ECFDF9` | Teal Tint | Active rail item fill, selected radio-card fill, success/connected surface |
| `--accent-border` | `#99F6E4` | Teal 200 | Border on active rail icons & highlighted states |
| `--warning` / `--warning-soft` | `#B45309` / `#FEF3C7` | Amber | Pending staff review / verification waiting badges |
| `--destructive` / `--destructive-soft` | `#BE123C` / `#FFE4E6` | Rose | Errors, token expiry, destructive confirmations |

---

## 3. Typography & Scale

- **UI & Display Font:** `Instrument Sans` (loaded locally via `public/fonts/instrument-sans-latin.woff2` — zero external Google Font dependency for offline self-hosted Docker installs).
- **Mono Font:** `JetBrains Mono` (IDs, ports, webhook URLs, API scopes, terminal snippets, status counters).
- **Scale & Rules:**
  - App Page H1: `22px–26px`, weight `600`, `line-height: 1.25`, `letter-spacing: -0.02em`
  - Section H2: `18px–20px`, weight `600`, `line-height: 1.35`, `letter-spacing: -0.015em`
  - Body text: `14px–15px` (`>= 14px` for multi-line body copy), `line-height: 1.55–1.6`
  - UI Labels / Controls / Table cells: `12px–13.5px` (never `< 11px` on interactive or content-bearing UI text)
  - Numeric alignment: always apply `tabular-nums` on counts, timestamps, metrics, and table columns.

---

## 4. Shell Architecture (3-Pane Minimalist SaaS)

### Desktop (`> 900px`)
1. **Slim Icon Rail (`58px` fixed width):** `#FAFAFA` background, `1px solid #E4E4E7` right border. Contains workspace monogram mark (`VN`), icon navigation (`Inbox`, `Agents`, `Flows`, `Knowledge`, `Meta Setup`, `Settings`) with shadcn `Tooltip` labels on hover and `⌘B` / `⌘K` quick command support. Active icon uses `38px × 38px` (`rounded-[8px]`) with `#ECFDF9` fill and `#99F6E4` border.
2. **Contextual Secondary Pane (`240px–260px` via shadcn `Resizable`):** `#FCFCFD` / `#FFFFFF` with `1px` right border. Renders conversation queues on `/inbox`, sub-navigation on `/agents` & `/settings`, or collapses automatically on single-canvas routes (`/setup`, `/dashboard`).
3. **Main Detail Workspace (`1fr`):** Crisp `#FFFFFF` surface with compact `44px–48px` header (breadcrumb + primary action + `⌘K`). Only the inner workspace column scrolls cleanly.

### Mobile / Tablet (`<= 900px`)
- Slim rail moves into a left shadcn `Sheet` drawer (`280px`) triggered from the sticky topbar, paired with a compact bottom tab bar (`64px + env(safe-area-inset-bottom)`).
- Every viewport (`390px`, `604px`, `1024px`, `1440px`) must have zero horizontal overflow.

---

## 5. Components & Interaction States (100% shadcn/ui + Lucide)

### Buttons (`radius: 8px`, height `38px` in app, `40px` in auth/marketing)
- **Primary:** `--primary` (`#0F766E`), hover `#0D635C`, white text (`font-weight: 500`).
- **Secondary:** `#FFFFFF` background, `1px solid #E4E4E7` border, `#09090B` text.
- **Ghost:** Transparent, hover `#F4F4F5`.
- **Destructive:** `#BE123C` fill, white text.
- **Disabled:** `opacity: 0.6`, `cursor: not-allowed`.
- **Focus:** Instant `2px` ring in `--primary` (`focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2`).

### Form Fields, Onboarding & Settings Controls
- **Inputs & Selects:** `height: 38px`, `border-radius: 8px`, `1px solid #D4D4D8`, `14px` text, instant focus ring. Error states use `#BE123C` border + explicit error text below.
- **Textareas (System Prompt / Guardrails):** `min-height: 82px`, `border-radius: 8px`, `padding: 10px 12px`.
- **Tabs (Navigation / Settings):** **Clean Underline Tabs** only — transparent bar with `1px solid #E4E4E7` bottom hairline and `2px` `#0F766E` active bottom indicator (never boxed gray pill tracks).
- **Switches & Badges:** Standard shadcn `Switch` (`#0F766E` when active, `#D4D4D8` off) and rounded-full `Badge` (`12px` mono/sans, semantic tint).
- **Onboarding Stage (`/onboarding` & Meta BYO Wizard):** Focused sheet (`max-w-2xl`) centered over `#FAFAFA` canvas with subtle bottom wave (`StartWaves`), `3px` Teal progress bar, selectable radio-cards (`rounded-[8px]`, `#ECFDF9` active), and explicit step verification checklist (`Terverifikasi` / `Menunggu Verifikasi`).
- **Settings (`/settings`):** Clean Underline Tabs (`Umum & Consent`, `Prompt & Model`, `API & Agent Tokens`, `Privasi & Hapus Data`), inline `Switch` rows, `Table` for scoped agent tokens with revoke action, and soft rose `Danger Zone` (`#FFF1F2`, `#FECDD3` border).

### Cards & Data Visualization
- **Cards:** `background: #FFFFFF`, `border: 1px solid #E4E4E7`, `border-radius: 12px`, `padding: 18px` (`16px–20px`), no nested bordered cards inside cards.
- **Charts & Metrics:** Neutral zinc bars (`#E4E4E7`) for baseline periods, single `#0F766E` teal for active/selected series, `#D97706` amber strictly for items needing staff attention.

---

## 6. Blush Doodles & Natural Visuals (`/blush-doodles`)

- **Canonical Assets:** Local transparent `Small PNG` (`400px` height) stored strictly in `web/public/images/blush-*.png` (`Croods` with `#0F766E` teal clothing + `Hands - Phone` collection). Never call external Blush CDNs at runtime.
- **Placement Rules:**
  - Place PNG directly inside the main card or split empty-state layout (`height: 118px–144px`, `width: auto`, explicit `width`/`height` + `aspectRatio` to keep `CLS = 0`).
  - **Never** wrap a Blush Doodle in an inner bordered/tinted box (no card-in-card).
  - Use at most **one** focused illustration per empty state / onboarding step / marketing step.
  - Known inventory (`ConsoleIllustration`): `blush-onboarding.png`, `blush-empty.png`, `blush-voice.png`, `blush-start-unboxing.png`, `blush-connect-phone.png`, `blush-requests-waiting.png`, `blush-requests-coffee.png`, `blush-analytics-reading.png`, `blush-broadcast-empty.png`.

---

## 7. Verification Gates (Required Before Any UI Task Completes)

1. Run `node web/scripts/ui-gate.mjs` across `390x844`, `604x900`, `1024x768`, `1440x900`.
2. Run Impeccable detector (`impeccable detect`) and Hallmark `sloplint.mjs` when modifying UI files.
3. Run `npm --prefix web run typecheck`, `npm --prefix web run lint`, and `node --test web/tests/design-tokens-parity.test.mjs`.
