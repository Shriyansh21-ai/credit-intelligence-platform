/**
 * Client-side Demo Mode (Stage 2 · M8).
 *
 * Additive and OFF by default. When enabled, the API client short-circuits a
 * curated set of READ endpoints with representative sample data so dashboards
 * are populated for demos/evaluation — WITHOUT any backend, DB or migration
 * change. When off, behaviour is byte-for-byte unchanged and every request hits
 * the live backend. Writes (POST/PUT/PATCH/DELETE) are NEVER intercepted, in
 * demo mode or otherwise.
 */

const KEY = "aicredit.demo";
export const DEMO_EVENT = "aicredit:demo-changed";

/**
 * Build-time default for Demo Mode, for dedicated demo/evaluation deployments.
 * A normal install leaves this unset, so Demo Mode is OFF and the UI shows live
 * backend data. Set `VITE_DEMO_MODE=1` (or `true`) at build time to make a
 * deployment demo-by-default. An explicit per-browser choice (the Topbar
 * toggle) always overrides this.
 */
function envDefault(): boolean {
  try {
    const v = (import.meta as { env?: Record<string, unknown> }).env?.VITE_DEMO_MODE;
    return v === "1" || v === "true" || v === true;
  } catch {
    return false;
  }
}

/**
 * Demo Mode is OFF by default: a normal setup shows live backend data. It is
 * enabled only by an explicit choice — the persisted Topbar toggle ("1"), or a
 * `VITE_DEMO_MODE` build-time default for demo deployments. Any storage/parse
 * error fails safe to OFF (live data), so fixtures are never served by accident.
 */
export function isDemoMode(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const stored = localStorage.getItem(KEY);
    if (stored === "1") return true; // explicit opt-in
    if (stored === "0") return false; // explicit opt-out
    return envDefault(); // no explicit choice -> deployment default (OFF unless configured)
  } catch {
    return false;
  }
}

export function setDemoMode(on: boolean): void {
  try {
    // Persist an explicit choice either way so it overrides the env default and
    // survives reloads.
    localStorage.setItem(KEY, on ? "1" : "0");
  } catch {
    /* ignore */
  }
  if (typeof window !== "undefined") window.dispatchEvent(new Event(DEMO_EVENT));
}

export function toggleDemoMode(): boolean {
  const next = !isDemoMode();
  setDemoMode(next);
  return next;
}
