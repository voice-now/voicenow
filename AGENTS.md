# AGENTS.md — VoiceNow Open-Source App

## Mandatory UI/UX Design System Rule
Before creating, editing, or reviewing any UI/UX file under `web/`:
1. **Read [`DESIGN.md`](./DESIGN.md) first.** It is the single source of truth for palette, typography, shadcn/ui components, 3-pane `58px` shell, onboarding, settings, and Blush Doodles.
2. **Enforce:**
   - **100% shadcn/ui (`new-york`) + Lucide icons** (zero Ant Design, zero raw `#hex`/`rgb(` literals inside `web/components/`).
   - **Palette:** Crisp Light Zinc (`#F4F4F5` / `#FAFAFA` / `#FFFFFF` / `#E4E4E7` / `#09090B`) + single **VoiceNow Teal** (`#0F766E`, soft `#ECFDF9`).
   - **Typography:** `Instrument Sans` (local `.woff2`) + `JetBrains Mono`, `tabular-nums`, body `>= 14px`, controls `>= 12px`.
   - **Navigation & Tabs:** Clean Underline Tabs (`border-b` + `2px` `#0F766E` active line); `58px` slim icon rail + `240px–260px` contextual pane + detail workspace (`<= 900px` sheet + bottom bar).
   - **Illustrations:** Local Blush Doodles (`web/public/images/blush-*.png`, zero card-in-card).
   - **Channel honesty:** Keep UI copy honest (WhatsApp, built-in webchat, manual Messenger via Meta Page, and manual Instagram DM for Page-linked Professional accounts are active; Instagram Login without a Page, TikTok, and live voice calls are not implemented yet).
3. **Mandatory Verification Gates:**
   - `node web/scripts/ui-gate.mjs` (4 viewports: `390x844`, `604x900`, `1024x768`, `1440x900`)
   - `impeccable detect` & Hallmark `sloplint.mjs`
   - `npm --prefix web run typecheck`, `npm --prefix web run lint`, and `node --test web/tests/design-tokens-parity.test.mjs`
