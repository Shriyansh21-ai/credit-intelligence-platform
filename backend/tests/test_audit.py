""" tests: audit recording and searchable dashboard."""

import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.dependencies import get_current_user
from backend.app.core.dependencies import get_current_tenant_id
from backend.app.db.database import Base, get_db
from backend.app.models.application import Application  # noqa: F401
from backend.app.models import enterprise_assessment  # noqa: F401
from backend.app.models import rbac as rbac_model  # noqa: F401
from backend.app.models.audit import AuditLog  # noqa: F401
from backend.app.models.user import User
from backend.app.routes import audit as audit_routes
from backend.app.routes import applications as application_routes
from backend.app.services import audit
from backend.app.services.rbac import sync_rbac
from backend.app.services.rbac.seeding import assign_role
from backend.tests.tenant_test_utils import ensure_test_membership


class AuditTestBase(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.user_tenants = {}
        db = self.Session()
        sync_rbac(db)
        db.close()

    def _make_user(self, email, role):
        db = self.Session()
        try:
            user = User(email=email, password="x")
            db.add(user)
            db.commit()
            db.refresh(user)
            assign_role(db, user, role)
            self.user_tenants[user.id] = ensure_test_membership(
                db, user.id, user.email
            )
            return user.id
        finally:
            db.close()

    def _client(self, user_id):
        app = FastAPI()
        app.include_router(audit_routes.router)
        app.include_router(application_routes.router)

        def override_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        def override_user():
            db = self.Session()
            try:
                return db.query(User).filter(User.id == user_id).first()
            finally:
                db.close()

        def override_tenant():
            return self.user_tenants[user_id]

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        app.dependency_overrides[get_current_tenant_id] = override_tenant
        return TestClient(app)


class AuditRecorderTest(AuditTestBase):
    def test_record_persists(self):
        tenant_id = self._make_user("owner@x.com", "auditor")
        db = self.Session()
        entry = audit.record(
            db,
            tenant_id=tenant_id,
            action="application.transition",
            entity_type="application",
            entity_id=5,
            previous_value={"status": "draft"},
            new_value={"status": "submitted"},
            reason="Kickoff",
        )
        self.assertIsNotNone(entry.id)
        self.assertEqual(entry.scope, "tenant")
        self.assertEqual(entry.tenant_id, tenant_id)
        self.assertEqual(db.query(AuditLog).count(), 1)
        db.close()

    def test_record_safe_never_raises(self):
        db = self.Session()
        # Pass a non-serialisable actor-ish value; should not raise.
        result = audit.record_safe(db, action="x.y", new_value=object())
        self.assertIsNotNone(result)
        self.assertEqual(result.scope, "unknown")
        self.assertIsNone(result.tenant_id)
        db.close()

    def test_scope_requires_authoritative_tenant_and_explicit_platform_classification(self):
        tenant_id = self._make_user("scope@x.com", "auditor")
        db = self.Session()
        with self.assertRaises(ValueError):
            audit.record(db, action="tenant.missing", scope="tenant")
        tenant_event = audit.record(db, tenant_id=tenant_id, action="tenant.action")
        platform_event = audit.record(db, scope="platform", action="system.action")
        self.assertEqual((tenant_event.scope, tenant_event.tenant_id), ("tenant", tenant_id))
        self.assertEqual((platform_event.scope, platform_event.tenant_id), ("platform", None))
        db.close()

    def test_search_filters_and_paginates(self):
        tenant_id = self._make_user("search@x.com", "auditor")
        db = self.Session()
        for i in range(30):
            audit.record(
                db, tenant_id=tenant_id, action="api.request",
                entity_type="loan", entity_id=i,
            )
        audit.record(
            db, tenant_id=tenant_id, action="auth.login",
            status="failure", reason="Bad password",
        )
        audit.record(db, action="secret.unknown", scope="unknown")
        db.close()

        db = self.Session()
        page1 = audit.search_audit(db, tenant_id=tenant_id, page=1, page_size=10)
        self.assertEqual(page1["total"], 31)
        self.assertEqual(len(page1["items"]), 10)
        self.assertEqual(page1["pages"], 4)

        failures = audit.search_audit(db, tenant_id=tenant_id, status="failure")
        self.assertEqual(failures["total"], 1)

        logins = audit.search_audit(db, tenant_id=tenant_id, action="auth")
        self.assertEqual(logins["total"], 1)
        db.close()


class AuditApiTest(AuditTestBase):
    def _seed(self, tenant_id):
        db = self.Session()
        audit.record(
            db, tenant_id=tenant_id, action="auth.login",
            entity_type="user", entity_id=1,
        )
        audit.record(
            db, tenant_id=tenant_id, action="application.create",
            entity_type="application", entity_id=1,
        )
        db.close()

    def test_dashboard_requires_permission(self):
        uid = self._make_user("rm@x.com", "relationship_manager")
        client = self._client(uid)
        self.assertEqual(client.get("/api/audit").status_code, 403)

    def test_auditor_can_read(self):
        uid = self._make_user("auditor@x.com", "auditor")
        self._seed(self.user_tenants[uid])
        client = self._client(uid)
        resp = client.get("/api/audit")
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(resp.json()["total"], 2)

    def test_stats_and_actions(self):
        uid = self._make_user("auditor@x.com", "auditor")
        self._seed(self.user_tenants[uid])
        client = self._client(uid)
        stats = client.get("/api/audit/stats").json()
        self.assertIn("total", stats)
        actions = client.get("/api/audit/actions").json()["actions"]
        self.assertIn("auth.login", actions)

    def test_audit_search_aggregates_and_catalog_are_tenant_scoped(self):
        tenant_a_user = self._make_user("tenant-a@x.com", "auditor")
        tenant_b_user = self._make_user("tenant-b@x.com", "auditor")
        tenant_a = self.user_tenants[tenant_a_user]
        tenant_b = self.user_tenants[tenant_b_user]
        db = self.Session()
        audit.record(db, tenant_id=tenant_a, action="tenant-a.only")
        audit.record(db, tenant_id=tenant_b, action="tenant-b.secret")
        audit.record(db, action="historical.unknown", scope="unknown")
        audit.record(db, action="platform.secret", scope="platform")
        db.close()

        client_a = self._client(tenant_a_user)
        response = client_a.get("/api/audit", params={"q": "secret", "tenant_id": tenant_b})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)
        page = client_a.get("/api/audit", params={"page": 2, "page_size": 1}).json()
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["pages"], 1)
        self.assertEqual(page["items"], [])
        stats = client_a.get("/api/audit/stats").json()
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["by_action"], [{"action": "tenant-a.only", "count": 1}])
        self.assertEqual(stats["by_status"], [{"status": "success", "count": 1}])
        self.assertEqual(client_a.get("/api/audit/actions").json()["actions"], ["tenant-a.only"])

        client_b = self._client(tenant_b_user)
        own = client_b.get("/api/audit").json()
        self.assertEqual(own["total"], 1)
        self.assertEqual(own["items"][0]["action"], "tenant-b.secret")

    def test_platform_admin_still_has_no_cross_tenant_audit_bypass(self):
        platform_user = self._make_user("platform@x.com", "platform_admin")
        tenant_admin = self._make_user("tenant-admin@x.com", "administrator")
        other_user = self._make_user("other@x.com", "auditor")
        tenant_id = self.user_tenants[platform_user]
        tenant_admin_tenant = self.user_tenants[tenant_admin]
        other_tenant = self.user_tenants[other_user]
        db = self.Session()
        audit.record(db, tenant_id=tenant_id, action="own.event")
        audit.record(db, tenant_id=other_tenant, action="foreign.event")
        audit.record(db, tenant_id=tenant_admin_tenant, action="admin.own.event")
        audit.record(db, action="platform.event", scope="platform")
        db.close()

        client = self._client(platform_user)
        response = client.get("/api/audit")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["items"][0]["action"], "own.event")

        admin_client = self._client(tenant_admin)
        admin_response = admin_client.get("/api/audit")
        self.assertEqual(admin_response.status_code, 200)
        self.assertEqual(admin_response.json()["total"], 1)
        self.assertEqual(admin_response.json()["items"][0]["action"], "admin.own.event")

    def test_request_tenant_spoofing_cannot_change_created_event_attribution(self):
        tenant_a_user = self._make_user("creator-a@x.com", "auditor")
        tenant_b_user = self._make_user("creator-b@x.com", "auditor")
        db = self.Session()
        relationship_manager = db.query(rbac_model.Role).filter_by(
            name="relationship_manager"
        ).one()
        user = db.query(User).filter_by(id=tenant_a_user).one()
        user.roles.append(relationship_manager)
        db.commit()
        db.close()

        response = self._client(tenant_a_user).post(
            "/api/applications",
            json={
                "company_name": "Tenant A",
                "tenant_id": self.user_tenants[tenant_b_user],
            },
        )
        self.assertEqual(response.status_code, 201)
        db = self.Session()
        application = db.query(Application).filter_by(id=response.json()["id"]).one()
        event = db.query(AuditLog).filter_by(action="application.create").one()
        self.assertEqual(application.tenant_id, self.user_tenants[tenant_a_user])
        self.assertEqual(event.scope, "tenant")
        self.assertEqual(event.tenant_id, self.user_tenants[tenant_a_user])
        self.assertEqual(event.user_id, tenant_a_user)
        db.close()

    def test_unauthorized_application_write_does_not_create_success_audit(self):
        user_id = self._make_user("read-only@x.com", "auditor")
        response = self._client(user_id).post(
            "/api/applications",
            json={"company_name": "Unauthorized"},
        )
        self.assertEqual(response.status_code, 403)
        db = self.Session()
        self.assertEqual(
            db.query(AuditLog).filter_by(action="application.create").count(),
            0,
        )
        db.close()


if __name__ == "__main__":
    unittest.main()
