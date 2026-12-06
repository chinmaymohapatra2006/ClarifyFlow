# ClarifyFlow — Frontend UI/UX Quality Checklist (Prompt 17)

Use this checklist to verify visual consistency, domain accuracy, accessibility, and responsiveness across all ClarifyFlow releases.

## 1. Visual Consistency & Design Tokens

- [ ] All colors, borders, surfaces, radii, shadows, and highlight states use `--cf-*` CSS variables in `src/styles/tokens.css` (both light and dark themes).
- [ ] No hardcoded decorative gradients, competing accent colors, or arbitrary card padding.
- [ ] Document and requirement body text stays within readable line widths (`--cf-reading-width: 68ch`) and comfortable line heights.
- [ ] Long unbroken tokens, IDs, or URLs wrap cleanly (`break-words`, `[overflow-wrap:anywhere]`) without horizontal overflow.

## 2. Navigation & Project Context

- [ ] Sidebar highlights the active route/workflow stage accurately (`aria-current="page"`).
- [ ] Active project context remains visible in the header and sidebar when switching between Requirements, Ambiguity Analysis, Clarifications, and Project Brief.
- [ ] Collapsed desktop sidebar preserves functionality and exposes accessible `title` tooltips.
- [ ] Mobile navigation drawer opens, traps/moves focus cleanly, closes on Escape/backdrop/route click, and exposes Sign Out controls.

## 3. Forms, Validation & Feedback

- [ ] Every form input has an explicit `<label>`, helpful description, required-field indicator, and `aria-describedby` linkage for errors.
- [ ] Recoverable submit errors preserve all typed user input (sources, clarification answers, reconciliation notes, brief narrative edits).
- [ ] Asynchronous actions disable duplicate clicks, show indeterminate loading indicators (no fake progress percentages), and announce status changes accessibly.
- [ ] Empty states are truthful and never populated with fabricated projects, deliverables, or statistics.

## 4. AI Workflow & Status Accuracy

- [ ] Navigation, tab switching, filtering, and copying never trigger automatic AI inference requests.
- [ ] Written client sources and freelancer-entered meeting notes remain visually distinguishable with accurate provenance labels.
- [ ] Processing completion (`Completed`) is visually distinct from client approval (`Not approved` / `Awaiting approval` / `Approved`).
- [ ] Engine 1 extracted candidates remain labeled as pending review; Engine 2 `Confirmed` items do not imply client approval.
- [ ] Engine 3 Decision Ownership options (`Client Will Specify`, `Developer Will Recommend`, `Decide Later`, `Not Required`) preserve approval boundaries.
- [ ] Engine 4 Project Brief keeps `Client-Approved Deliverables` strictly separate from `Preliminary Deliverables — Awaiting Approval`, `Explicit Exclusions`, and `Tentative Future Scope`.
- [ ] Stale warnings appear clearly when upstream sources change and block stale draft mutations cleanly.

## 5. Accessibility (WCAG 2.2 AA Practices)

- [ ] Skip-to-main-content link works on keyboard Tab.
- [ ] All interactive controls are keyboard-operable with visible focus rings.
- [ ] Modal dialogs trap `Tab` / `Shift+Tab` focus, close on `Escape`, and restore focus to the triggering element.
- [ ] Tabs support `ArrowLeft` / `ArrowRight` / `Home` / `End` navigation.
- [ ] Status badges always pair textual labels with icons rather than relying on color alone.

## 6. Responsive Verification

- [ ] Tested without horizontal page overflow at `320px`, `375px`, `390px`, `768px`, `1024px`, `1440px`, and `1920px`.
- [ ] All primary workflow actions (Add Source, Extract, Analyze, Copy, Save Decision, Reconcile, Generate/Edit Brief) remain reachable and usable on mobile.
