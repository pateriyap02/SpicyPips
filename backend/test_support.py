"""Authenticated HTTP fixtures; broker tests still pass through the admin guard."""
from backend.admin_access import Credentials

EMAIL = "owner@example.com"
PASSWORD = "test-only-owner-password-123"
ORIGIN = "http://127.0.0.1:5173"


def sign_in_owner(client):
    access = client.app.state.admin
    if not access.configured():
        access.create_owner(Credentials(email=EMAIL, password=PASSWORD))
    client.headers["Origin"] = ORIGIN
    response = client.post("/api/admin/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
