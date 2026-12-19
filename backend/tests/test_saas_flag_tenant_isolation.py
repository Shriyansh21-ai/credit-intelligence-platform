"""Regression tests for H-1: SaaS feature-flag tenant isolation.

Before the fix, ``GET /api/saas/flags/evaluate`` and ``GET /api/saas/flags/{key}``
accepted a caller-supplied ``tenant_id`` query parameter and relied only on an
authenticated user, so any user could read another tenant's evaluated flag
state. The fix resolves the tenant from the authenticated user's membership
(``get_current_tenant_id``) and ignores any caller-supplied value.

These tests prove:
  * a user can only evaluate their OWN tenant's flags;
  * forging another tenant's id via ``?tenant_id=`` does not expose that
    tenant's override state;
  * unauthenticated requests are rejected;
  * legitimate own-tenant evaluation (including overrides) still works.
"""

import unittest
import warnings

warnings.filterwarnings("ignore")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.dependencies import get_current_user
from backend.app.db.database import get_db
from backend.app.models.user import User
from backend.app.services.saas.flags import service as flags_svc
from backend.app.services.saas.provisioning import resolve_user_tenant
from backend.tests._saas_helpers import client_for, fresh_session, make_user, seed_all

_FLAG = "customer360_v2"  # a seeded, globally-disabled flag


class FlagTenantIsolationTest(unittest.TestCase):
    def setUp(self):
        self.engine, self.Session = fresh_session()
        db = self.Session()
        seed_all(db)
        db.close()
        # Two independent, unprivileged users -> two independent tenants.
        self.user_a = make_user(self.Session, "alice@flags", "viewer")
        self.user_b = make_user(self.Session, "bob@flags", "viewer")
        self.tid_a = self._resolve(self.user_a)
        self.tid_b = self._resolve(self.user_b)
        self.assertNotEqual(self.tid_a, self.tid_b)

    def _resolve(self, uid):
        db = self.Session()
        try:
            u = db.query(User).filter(User.id == uid).first()
            tid = resolve_user_tenant(db, u).id
            db.commit()
            return tid
        finally:
            db.close()

    def _enable_for(self, tenant_id):
        """Enable the flag for a specific tenant via a direct service override."""
        db = self.Session()
        try:
            flags_svc.set_override(db, _FLAG, tenant_id, True, reason="test")
            db.commit()
        finally:
            db.close()

    # -- The exploit must no longer work -------------------------------
    def test_cannot_read_other_tenants_flag_via_key(self):
        # Flag is enabled ONLY for tenant B.
        self._enable_for(self.tid_b)
        c = client_for(self.Session, self.user_a)
        # Alice forges Bob's tenant id; the param must be ignored and she must
        # see only her own tenant's state (flag disabled for her).
        g = c.get(f"/api/saas/flags/{_FLAG}?tenant_id={self.tid_b}")
        self.assertEqual(g.status_code, 200)
        self.assertFalse(g.json()["enabled"],
                         "Alice must not observe Bob's enabled override")

    def test_cannot_read_other_tenants_flag_via_evaluate(self):
        self._enable_for(self.tid_b)
        c = client_for(self.Session, self.user_a)
        ev = c.get(f"/api/saas/flags/evaluate?tenant_id={self.tid_b}")
        self.assertEqual(ev.status_code, 200)
        self.assertFalse(ev.json().get(_FLAG, False),
                         "evaluate must reflect Alice's tenant, not Bob's")

    # -- Legitimate behavior must remain intact ------------------------
    def test_user_sees_own_tenant_override(self):
        self._enable_for(self.tid_a)
        c = client_for(self.Session, self.user_a)
        self.assertTrue(c.get(f"/api/saas/flags/{_FLAG}").json()["enabled"])
        self.assertTrue(c.get("/api/saas/flags/evaluate").json()[_FLAG])

    def test_override_isolation_is_symmetric(self):
        # Enabling for A must not leak to B's own evaluation.
        self._enable_for(self.tid_a)
        cb = client_for(self.Session, self.user_b)
        self.assertFalse(cb.get(f"/api/saas/flags/{_FLAG}").json()["enabled"])

    # -- Authentication is still required ------------------------------
    def test_unauthenticated_is_rejected(self):
        # Build a client with NO get_current_user override -> real auth runs and
        # rejects the anonymous request.
        from backend.app.routes.saas import ROUTERS
        app = FastAPI()
        for r in ROUTERS:
            app.include_router(r)

        def override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_db
        anon = TestClient(app)
        self.assertIn(anon.get("/api/saas/flags/evaluate").status_code, (401, 403))
        self.assertIn(anon.get(f"/api/saas/flags/{_FLAG}").status_code, (401, 403))


if __name__ == "__main__":
    unittest.main()
