# ClarifyFlow — Live Demo Script (3–5 Minutes)

**Team:** Zero Dimension (Six Members)  
**Target Duration:** ~4 minutes (with 60-second ultra-short opener option)  
**Core Scenario:** Official synthetic **Clothing E-commerce Website** client engagement (written email + phone call notes + virtual meeting notes).

---

## 60-Second Opener (If Time-Constrained)

> "Clients rarely send clean specifications — they send vague emails, followed by a quick phone call and a messy virtual meeting. When developers guess the missing details, projects suffer scope creep and disputes.
> **ClarifyFlow** solves this with a structured four-engine pipeline: **Engine 1** extracts requirement candidates strictly anchored to exact quotes from client sources; **Engine 2** separates Confirmed specs from Unclear items, missing category decisions, and cross-source contradictions; **Engine 3** turns gaps into prioritized clarification questions with explicit **Decision Ownership** (`Client Will Specify`, `Developer Will Recommend`, `Decide Later`, `Not Required`) and diffs client answers back into the draft; and **Engine 4** generates a versioned Project Brief that keeps **Client-Approved Deliverables** strictly separate from **Preliminary Deliverables — Awaiting Approval**."

---

## Step-by-Step 4-Minute Live Presenter Script

### Minute 0:00–0:45 — Problem & Project Creation (`/projects/new`)
1. Open ClarifyFlow on `/` (`Overview`) or `/projects/new?new=1` (`New Project Intake`).
   - Show the **Storage Mode & Connectivity Badge** in the header (`Memory Test Mode` when running offline/local demo, or `Supabase Persistent Mode` when live backend auth & PostgreSQL are active).
2. Under **1. Capture Project & Sources**, create a project:
   - **Title:** `Clothing E-commerce Website`
   - **Category:** `website_development` (*Website Development*)
   - Add three realistic sources using **Written Client Request** and **Call & Meeting Notes**:
     - *Source 1 (`written_message`)*: *"I want an online clothing store where customers can browse products, search for clothing, and make online payments. The website must work on mobile devices. I will provide product photographs. We do not need a loyalty program."*
     - *Source 2 (`phone_call_notes`)*: *"The client mentioned five main pages. They have not selected a payment gateway. Discount coupons might be added later. The website should be completed ASAP."*
     - *Source 3 (`email` or `virtual_meeting_notes`)*: *"We now expect six main pages instead of five. Include a contact form in the initial scope."*
3. Save and open **2. Review Information (3)**, note the distinct provenance labels (**Client Direct** vs. **Freelancer Meeting Notes · Unverified**), and click **Complete Intake Validation**.

### Minute 0:45–1:30 — Engine 1: Evidence-Anchored Extraction (`3. Extract Requirements`)
1. Switch to **3. Extract Requirements** and click **Extract Requirements**.
2. Point out the key trust safeguards:
   - Each extracted candidate shows its **Classification** (`Requirements`, `Tentative`, or `Exclusions`) and exact **Evidence Quote** pinned to `Source 1`, `Source 2`, or `Source 3`.
   - Show the **Exclusions** filter (`"We do not need a loyalty program"`) and **Tentative** (`"Discount coupons might be added later"`).
   - Emphasize: *Engine 1 extracts candidates only — every extracted item still says `Not approved` / `Pending review`, never approved.*

### Minute 1:30–2:15 — Engine 2: Ambiguity & Contradiction Analysis (`4. Analyze Ambiguity`)
1. Click **Proceed to Ambiguity Analysis**, then **Run Analysis** (or **Re-run Analysis**).
2. Walk judges through the filters:
   - **Confirmed vs. Unclear**: Clearly phrased items move to Confirmed (*Clear wording; still unapproved!*), while vague expectations (e.g., `"completed ASAP"`) stay flagged as **Unclear**.
   - **Missing Decisions**: Highlight domain-aware gaps (e.g., unselected payment gateway), while suppressed exclusions like `"loyalty program"` do NOT spam missing-decision alerts.
   - **Conflicts**: Point out the cross-source tension detected between *five main pages* (call notes) and *six main pages* (follow-up email).

### Minute 2:15–3:15 — Engine 3: Clarifications, Decision Ownership & Reconciliation (`5. Clarify Decisions`)
1. Click **Proceed to Clarifications** and click **Generate Clarification Questions**.
2. Point out prioritization badges (**Blocking**, **Important**, **Preference**) and **Decision Ownership** choices on the payment gateway question:
   - Select **`Developer Will Recommend`**, enter a recommendation note (e.g., *"Recommend Stripe Checkout for online card & wallet payments."*), and click **Save Decision & Response** -> point out **`Awaiting Approval`** (never auto-approved).
3. Click **Copy All Prioritized** (or **Copy Selected**) to demonstrate zero-friction client follow-up over email/Slack.
4. On the conflicting page-count question, record a follow-up answer (*"The client mentioned that the current website should use six main pages."*), click **Save Decision & Response**, then **Reconcile Answer** to preview **Reconciliation Proposals (Before / After Review)** cleanly before accepting into the working draft.

### Minute 3:15–4:00 — Engine 4: Honest, Versioned Project Brief (`6. Project Brief`)
1. Switch to **6. Project Brief** and click **Generate Project Brief**.
2. Scroll through the structured brief sections:
   - **Client-Approved Deliverables** (remains empty when no formal client sign-off provenance exists) vs. **Preliminary Deliverables — Awaiting Approval** (explicitly labeled as drafts).
   - **Explicit Exclusions** (`No loyalty program`) and **Tentative Future Scope** (`Discount coupons might be added later`).
   - **Unresolved Decisions / Open Questions** preserving remaining unresolved gaps (`To be confirmed`).
3. Click **Edit Brief** on Overview/Timeline, save Revision 2, toggle **Markdown Preview**, and click **Copy Brief** or **Copy Markdown**.
4. Wrap up with the core takeaway:
   > *"ClarifyFlow doesn't pretend messy notes are clear — it exposes ambiguity early, tracks who owns each decision, keeps unapproved drafts separate from confirmed agreements, and produces an editable, versioned brief both client and developer can trust."*
