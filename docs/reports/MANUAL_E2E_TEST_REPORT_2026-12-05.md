# Manual End-to-End Test Report

**Run date:** 2026-12-05  
**Environment:** Local Windows workstation; Vite frontend at `http://127.0.0.1:5173`, FastAPI at `http://127.0.0.1:8001`, isolated SQLite database  
**Result:** Core workflows passed; several permissions and runtime limitations prevented complete validation.

## Scope and approach

The app was exercised in the integrated browser as a user, using a disposable account and synthetic financial data. The test database was migrated separately from the repository's existing databases. All 106 frontend route modules were opened by URL for a smoke pass; the signup route was also covered in the dedicated signup/login flow.

Route navigation is not the same as testing every action on every page. Functional interaction focused on authentication, dashboard data, credit/fraud scoring, enterprise assessment, profile settings, and document upload/review. Workflows requiring elevated roles or external credentials were not executed.

## Test data

- Account: `e2e-credit-20261205-1118@example.test` (credit analyst role; no password recorded here).
- Organization: `Example Test Bank`.
- Portfolio: dashboard-generated synthetic portfolio of 50 companies.
- Assessment/document fields: synthetic revenue, profit, liquidity, debt, and fiscal-year values. No real customer information was used.

## Results

| Area | Result | Observed outcome |
| --- | --- | --- |
| Signup | **Passed** | Account creation succeeded and issued a session; the app redirected to the dashboard. |
| Logout and login | **Passed** | Logout returned to `/login`; valid credentials logged in and returned to the dashboard. |
| Invalid credentials | **Passed** | Invalid password was rejected with `success: false` and `Invalid credentials`. |
| Dashboard | **Passed** | Dashboard rendered its KPIs, charts, activity feed, and quick actions. |
| Demo portfolio | **Passed** | Loading synthetic data completed; UI confirmed 50 companies persisted and showed summary metrics. |
| Credit prediction | **Passed** | Prediction and analyst report rendered. Example output: score 51, Medium risk, 51.0% probability, approved; report status `ready`. |
| Fraud detection | **Passed with observation** | Detection completed. UI showed fraud detected `Yes`, fraud score 25.7%, anomaly score 4.5%, and risk level `Low` at the same time. This may reflect different thresholds, but the mixed signal should be reviewed for user clarity. |
| Enterprise assessment | **Passed** | Synthetic assessment produced score 787 / grade AA, PD 0.17%, and an `Approve` recommendation with ratios and financial-health explanations. |
| Profile and account settings | **Passed** | Profile edit saved and persisted; account tab showed the `credit_analyst` role and 115 effective permissions. Full-screen appearance toggle changed state and was restored. |
| Document upload and extraction | **Passed** | Synthetic PDF uploaded; extraction returned financial-year and numeric fields with high confidence. Review changes saved and document history reflected the reviewed status. |
| Document approval and deletion | **Role-blocked** | Approval returned HTTP 403, `Missing required permission: approvals.approve`; deletion returned HTTP 403. These actions were not validated with an elevated-role account. |
| ML feature importance | **Passed** | The page rendered feature importance data after loading. |
| Route smoke pass | **Visited; not a functional certification** | All 106 route modules were opened. Primary actions on every route were not individually exercised. |

The first PDF intentionally began with a synthetic-data disclaimer. Extraction classified that first line as the company-name field at low confidence (50%); numeric fields were extracted at high confidence. Treat this as a test-fixture observation, not a general extraction-accuracy result.

## Findings and environment limitations

1. **Fraud result presentation:** `Fraud Detected: Yes` appeared alongside `Risk Level: Low` for the same 25.7% score. Confirm whether the binary detection threshold and the displayed risk-band thresholds are intentionally different; if so, explain that distinction in the UI.
2. **Dialog accessibility warnings:** The browser repeatedly logged Radix's `DialogContent requires a DialogTitle` warning during navigation. Review dialogs in [OnboardingDialog.tsx](../../frontend/src/features/onboarding/OnboardingDialog.tsx) and [command.tsx](../../frontend/src/components/ui/command.tsx) for accessible titles.
3. **Realtime updates were not validated:** Dashboard websocket connection attempts received 404 responses. The local Uvicorn runtime also logged that no supported WebSocket library was installed, so realtime behavior remains untested in this environment.
4. **Role-specific actions remain unverified:** Document approval/deletion were denied as expected for the test account's available permissions. Re-test those actions with an authorized role before claiming end-to-end coverage of the full document lifecycle.
5. **No production integrations were exercised:** Connectors and any workflow requiring third-party credentials or external services were outside this isolated run.

## Validation record

- `.\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head` — **passed** against the isolated SQLite database.
- `GET http://127.0.0.1:8001/health` — **200**, database connected.
- Manual browser flows — results recorded above.
- Automated pytest, frontend lint, typecheck, and production build — **not run**; this was a manual E2E session and no application code was changed.

## Production and deployment status

### Ratings

| Dimension | Rating | Assessment |
|---|---:|---|
| Core workflows exercised in this manual run | **7/10** | The tested user journey worked end to end, with role limits, a fraud-result wording concern, and accessibility/runtime warnings. This is not a score for every product feature. |
| Production readiness | **4/10** | Useful engineering and historical validation evidence exists, but key production controls are either listed as prerequisites, unchecked, or not verified in this run. Do not treat this as approval for public production use. |
| Deployment readiness | **2/10** | Deployment assets are reported in the repository, but the inspected deployment checklist is entirely unchecked and no staging or production rollout was verified. The app was tested locally only. |

These are evidence-based readiness estimates, not a formal certification. The repository's [release-readiness assessment](RELEASE_READINESS.md) and [test validation report](TEST_REPORT.md) are dated 2026-08-01; they report 1,442 backend tests passing, frontend typecheck/build passing, and load/resilience validation. Those results were not rerun or independently verified during the 2026-12-05 manual run. The [deployment checklist](DEPLOYMENT_CHECKLIST.md) and [production checklist](PRODUCTION_CHECKLIST.md) were also inspected; all listed items remain unchecked in those documents.

### What is working, based on current and historical evidence

- **Current manual evidence:** Signup/login, invalid-credential rejection, dashboard rendering, loading a 50-company synthetic portfolio, credit prediction, fraud detection, enterprise assessment, profile changes, document upload/extraction/review, and ML feature-importance rendering worked in the local test environment.
- **Local database path:** The isolated SQLite database migrated successfully, and the backend health endpoint reported the database connected. This does not establish production PostgreSQL readiness.
- **Historical automated validation:** The August assessment reports 1,442 backend tests passing, frontend typecheck and production build passing, and successful load/stress/chaos exercises in a single-process SQLite harness. Treat these as historical repository claims until rerun against the current revision and production-like stack.
- **Deployment building blocks:** The August assessment reports Docker, Kubernetes, and compose assets and migration-managed schemas. Their presence is not proof of correct production configuration or a successful deployment.

### Production blockers and unverified controls

- Production profile, secrets-manager integration, secret rotation, explicit production CORS, TLS/HSTS, and HTTP-to-HTTPS enforcement were not verified.
- PostgreSQL provisioning, connection pooling, production migrations, and tenant-isolation verification were not exercised; this run used isolated SQLite.
- Monitoring, centralized logs/traces, operational alerting, on-call ownership, edge rate limiting, and incident response were not verified.
- Scheduled backups, point-in-time recovery, restore rehearsal, disaster-recovery ownership, and production rollback were not verified.
- Production image provenance, pinned dependencies/lockfiles, and a current vulnerability scan were not verified.
- Kubernetes/compose rollout settings (replicas, workers, resource limits, probes, ingress, and rollback) were not deployed or exercised.
- Websocket/realtime behavior was unavailable in the local run; document approval/deletion were not verified with an elevated-role account.
- The fraud UI showed `Fraud Detected: Yes` with `Risk Level: Low`; dialog-title accessibility warnings were observed. Resolve or formally accept these before sign-off.

### Recommended release gates

1. Complete and evidence every applicable item in the production and deployment checklists.
2. Deploy to staging using the intended production database, secrets, ingress/TLS, workers, probes, and monitoring.
3. Rerun the automated backend suite, frontend typecheck/build, dependency/security scans, and targeted end-to-end flows against the release candidate.
4. Verify backup restoration and rollback in staging; document the release artifact/image digest and migration head.
5. Resolve the fraud-result clarity and dialog accessibility findings, and validate role-authorized document lifecycle actions.
6. Only then make a production go/no-go decision with an accountable operator.

## Overall assessment

The main user journey from account creation through login, dashboard use, scoring, assessment, profile changes, and document extraction/review worked with synthetic data. This run is not a production-readiness certification: the fraud-result wording should be reviewed, dialog accessibility warnings remain, realtime websocket behavior was unavailable locally, and elevated-role document actions need a separate authorized test.
