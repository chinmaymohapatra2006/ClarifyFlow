# ClarifyFlow — Live Demo Operator Runbook

Use this checklist before going on stage to verify servers, reset demo state cleanly, and fall back gracefully if external networks are restricted.

---

## 1. Pre-Demo Preparation Checklist (T-15 Minutes)

1. Confirm workspace branch and clean status:
   ```powershell
   git status --short
   ```
2. Run preflight configuration check:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe scripts\preflight_check.py
   ```
3. Decide Demo Provider & Storage Mode:
   - **Recommended Stage Demo (Offline-Safe & Zero Network Flake):**
     - `ENVIRONMENT=development`, `STORAGE_BACKEND=memory`, `AI_PRIMARY_PROVIDER=mock`, `AI_MOCK_MODE=true`
     - Deterministic, fast (`< 500 ms` per engine in automated verification), immune to Wi-Fi drops, rate limits, or quota exhaustion.
     - *Disclosure rule:* Explicitly state to judges if running deterministic local demo mode rather than live Gemini/Supabase network calls.
   - **Live AI / Supabase Mode (Only if Pre-Tested with Live Keys in Environment):**
     - Set `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `GEMINI_API_KEY`, optional `GROQ_API_KEY`, `AI_MOCK_MODE=false` in `backend/.env` (never committed).
     - Set `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_API_BASE_URL` in `frontend/.env.local`.
     - Verify `/api/health/ready` returns `200 OK` and `/api/health/ai` returns an active provider status *before* presenting.

---

## 2. Two-Terminal Local Startup Commands (Windows PowerShell)

**Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`)**
```powershell
cd c:\Users\ashra\Downloads\ClarifyFlow\ClarifyFlow\backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — React + Vite Frontend (`http://127.0.0.1:5173`)**
```powershell
cd c:\Users\ashra\Downloads\ClarifyFlow\ClarifyFlow\frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

---

## 3. Ready-to-Paste Synthetic Demo Inputs (`Clothing E-commerce Website`)

Keep this text open in a side note so you can paste cleanly without typos:

- **Project Title:** `Clothing E-commerce Website`
- **Category:** `website_development` (*Website Development*)
- **Written Client Request (`written_message`):**
  > I want an online clothing store where customers can browse products, search for clothing, and make online payments. The website must work on mobile devices. I will provide product photographs. We do not need a loyalty program.
- **Phone Call Notes (`phone_call_notes`):**
  > The client mentioned five main pages. They have not selected a payment gateway. Discount coupons might be added later. The website should be completed ASAP.
- **Follow-up Email / Virtual Meeting Notes (`email` or `virtual_meeting_notes`):**
  > We now expect six main pages instead of five. Include a contact form in the initial scope.
- **Client Clarification Reply (Engine 3 Response & Reconciliation):**
  > The client mentioned that the current website should use six main pages.

---

## 4. Fallback & Recovery Protocol

| Issue | Immediate Action |
|---|---|
| Stage Wi-Fi fails or Gemini rate-limits during live AI mode | Switch `AI_PRIMARY_PROVIDER=mock` and `AI_MOCK_MODE=true` in `backend/.env`, restart Uvicorn, reload browser, and explain transparently: *"We just switched to ClarifyFlow's built-in deterministic provider so network latency doesn't stall the walkthrough."* |
| Stale warning blocks brief edit/generation | Follow the inline prompt: click **Re-run Extraction -> Analyze Ambiguity -> Clarify / Generate Brief** (this showcases ClarifyFlow's staleness protection rather than a bug!). |
| Need automated fallback verification | Run `cd backend; .\.venv\Scripts\pytest.exe tests\test_final_e2e_demo.py -v -s` to show the entire 30-step Clothing E-commerce flow verified in code. |
| 429 Too Many Requests during rapid clicking | Wait `Retry-After` seconds (`SlidingWindowRateLimiter` protects AI endpoints cleanly). |
