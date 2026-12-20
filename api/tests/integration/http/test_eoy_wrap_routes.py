from adapters.inbound.http.dependencies import get_eoy_wrap_service


class FakeEoyWrapService:
    async def get_public(self, token):
        return {"year": 2026, "currency": "USD"}


def test_public_wrap_does_not_require_authentication(client):
    from main import app

    app.dependency_overrides[get_eoy_wrap_service] = FakeEoyWrapService

    response = client.get(f"/api/v1/public/eoy-wraps/{'a' * 43}")

    assert response.status_code == 200
    assert response.json() == {"year": 2026, "currency": "USD"}
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-robots-tag"] == "noindex, nofollow, noarchive"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_wrap_management_still_requires_authentication(client):
    response = client.get("/api/v1/eoy-wraps/")

    assert response.status_code == 401
