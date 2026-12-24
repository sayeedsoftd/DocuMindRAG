r"""End-to-end verification script for Stage 2 authentication & data isolation.

Uses an isolated temporary SQLite database file so development data stays clean.
Run from backend/: .\.venv\Scripts\python.exe tests/test_auth_integration.py
"""

import os
from pathlib import Path
import sys
import tempfile

# Ensure backend/ is on sys.path when executed directly
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

# Create a dedicated temp SQLite file to verify real disk persistence
_tmp_dir = tempfile.TemporaryDirectory()
_test_db_path = Path(_tmp_dir.name) / "test_auth.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_test_db_path.as_posix()}"

from app.core.config import get_settings

get_settings.cache_clear()

from app.db.base import Base
from app.db.session import engine, get_db
from app.main import app
from app.models import AuthSession, Document, User


def run_tests() -> None:
    Base.metadata.create_all(bind=engine)

    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # 1. Verify /api/v1/health reports secret configured & auth_sessions table present
    client = TestClient(app)
    health = client.get("/api/v1/health")
    assert health.status_code == 200, health.text
    h_json = health.json()
    assert h_json["config"]["auth_secret_configured"] is True, h_json
    assert "auth_sessions" in h_json["database"]["tables"], h_json

    # 2. Protected routes reject unauthenticated & invalid token requests
    assert client.get("/api/auth/me").status_code == 401
    assert client.put("/api/auth/profile", json={"full_name": "Nope"}).status_code == 401
    assert client.get("/api/v1/documents").status_code == 401
    assert client.get("/api/v1/chat/conversations").status_code == 401
    assert (
        client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code
        == 401
    )

    # 3. Validation errors on weak password / bad email
    bad_reg = client.post(
        "/api/auth/register",
        json={"name": "Bad", "email": "not-an-email", "password": "short"},
    )
    assert bad_reg.status_code == 422, bad_reg.text
    assert bad_reg.json()["error"]["code"] == "VALIDATION_ERROR"

    # 4. Register User A using "name" alias
    reg_a = client.post(
        "/api/auth/register",
        json={"name": "Alice Mercer", "email": "Alice@Example.com", "password": "Password123"},
    )
    assert reg_a.status_code == 201, reg_a.text
    data_a = reg_a.json()
    token_a = data_a["access_token"]
    assert data_a["user"]["email"] == "alice@example.com"
    assert "password_hash" not in data_a["user"]
    assert "rag_refresh_token" in reg_a.cookies
    set_cookie_hdr = reg_a.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie_hdr, set_cookie_hdr

    # 5. Verify Argon2id hash stored in SQLite (never plaintext!)
    with TestSession() as db:
        stored_a = db.execute(select(User).where(User.email == "alice@example.com")).scalar_one()
        assert stored_a.password_hash != "Password123"
        assert stored_a.password_hash.startswith("$argon2id$"), stored_a.password_hash
        user_a_id = stored_a.id
        # Seed a document owned by Alice to test document isolation
        doc_a = Document(
            user_id=user_a_id,
            filename="alice-secret.pdf",
            original_filename="alice-secret.pdf",
            file_path="uploads/alice-secret.pdf",
            mime_type="application/pdf",
            file_size_bytes=1024,
            file_hash="a" * 64,
        )
        db.add(doc_a)
        db.commit()
        db.refresh(doc_a)
        doc_a_id = doc_a.id

    # 6. Duplicate registration returns 409 Conflict
    dup = client.post(
        "/api/auth/register",
        json={"full_name": "Alice Dup", "email": "alice@example.com", "password": "Password123"},
    )
    assert dup.status_code == 409, dup.text
    assert dup.json()["error"]["code"] == "CONFLICT"

    # 7. Invalid credentials return 401
    bad_pw = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword99"},
    )
    assert bad_pw.status_code == 401, bad_pw.text
    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "ghost@example.com", "password": "Password123"},
    )
    assert unknown_email.status_code == 401, unknown_email.text

    # 8. Login with valid credentials
    client_a = TestClient(app)
    login_a = client_a.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "Password123"},
    )
    assert login_a.status_code == 200, login_a.text
    token_a = login_a.json()["access_token"]
    old_refresh_a = login_a.cookies["rag_refresh_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 9. GET /api/auth/me & PUT /api/auth/profile (and privilege escalation blocked)
    me_a = client_a.get("/api/auth/me", headers=headers_a)
    assert me_a.status_code == 200, me_a.text
    assert me_a.json()["full_name"] == "Alice Mercer"

    upd_a = client_a.put(
        "/api/auth/profile",
        headers=headers_a,
        json={
            "full_name": "Alice M. Updated",
            "bio": "Building custom RAG from scratch.",
            "preferred_theme": "dark",
            "role": "admin",          # must be ignored
            "is_verified": True,      # must be ignored
        },
    )
    assert upd_a.status_code == 200, upd_a.text
    upd_json = upd_a.json()
    assert upd_json["full_name"] == "Alice M. Updated"
    assert upd_json["bio"] == "Building custom RAG from scratch."
    assert upd_json["preferred_theme"] == "dark"
    assert upd_json["role"] == "user"
    assert upd_json["is_verified"] is False

    # 10. User A creates a conversation & lists own resources
    conv_a = client_a.post(
        "/api/v1/chat/conversations",
        headers=headers_a,
        json={"title": "Alice Private Research"},
    )
    assert conv_a.status_code == 201, conv_a.text
    conv_a_id = conv_a.json()["id"]
    assert len(client_a.get("/api/v1/documents", headers=headers_a).json()) == 1
    assert len(client_a.get("/api/v1/chat/conversations", headers=headers_a).json()) == 1

    # 11. Register User B and verify strict user data isolation
    client_b = TestClient(app)
    reg_b = client_b.post(
        "/api/auth/register",
        json={"full_name": "Bob Vance", "email": "bob@example.com", "password": "BobPassword456"},
    )
    assert reg_b.status_code == 201, reg_b.text
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    assert client_b.get("/api/v1/documents", headers=headers_b).json() == []
    assert client_b.get("/api/v1/chat/conversations", headers=headers_b).json() == []
    assert client_b.get(f"/api/v1/documents/{doc_a_id}", headers=headers_b).status_code == 404
    assert client_b.delete(f"/api/v1/documents/{doc_a_id}", headers=headers_b).status_code == 404
    assert (
        client_b.get(f"/api/v1/chat/conversations/{conv_a_id}", headers=headers_b).status_code
        == 404
    )

    # 12. Refresh token rotation works and old refresh token is revoked
    refresh_res = client_a.post("/api/auth/refresh")
    assert refresh_res.status_code == 200, refresh_res.text
    new_token_a = refresh_res.json()["access_token"]
    new_headers_a = {"Authorization": f"Bearer {new_token_a}"}
    assert client_a.get("/api/auth/me", headers=new_headers_a).status_code == 200

    # Attempt to reuse the consumed old refresh cookie -> 401
    replay_client = TestClient(app)
    replay_client.cookies.set("rag_refresh_token", old_refresh_a, path="/api")
    assert replay_client.post("/api/auth/refresh").status_code == 401

    # 13. Logout revokes session server-side in SQLite (access token & refresh both dead)
    logout_res = client_a.post("/api/auth/logout", headers=new_headers_a)
    assert logout_res.status_code == 200, logout_res.text
    assert client_a.get("/api/auth/me", headers=new_headers_a).status_code == 401
    assert client_a.post("/api/auth/refresh").status_code == 401

    # 14. Existing /api/v1/auth/me alias also works for Bob
    assert client_b.get("/api/v1/auth/me", headers=headers_b).status_code == 200
    assert client_b.get("/api/v1/users/me", headers=headers_b).status_code == 200

    # 15. Verify persistence using a brand-new SQLAlchemy engine against the same SQLite file
    fresh_engine = create_engine(f"sqlite:///{_test_db_path.as_posix()}", future=True)
    FreshSession = sessionmaker(bind=fresh_engine)
    with FreshSession() as fresh_db:
        persisted_alice = fresh_db.execute(
            select(User).where(User.email == "alice@example.com")
        ).scalar_one()
        assert persisted_alice.full_name == "Alice M. Updated"
        assert persisted_alice.bio == "Building custom RAG from scratch."
        assert persisted_alice.preferred_theme == "dark"
        revoked_count = len(
            fresh_db.execute(
                select(AuthSession).where(
                    AuthSession.user_id == user_a_id,
                    AuthSession.revoked_at.is_not(None),
                )
            ).scalars().all()
        )
        assert revoked_count >= 2
    fresh_engine.dispose()

    app.dependency_overrides.clear()
    engine.dispose()
    _tmp_dir.cleanup()
    print("ALL 15 AUTH, ISOLATION, ROTATION, LOGOUT & PERSISTENCE TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
