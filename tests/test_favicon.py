"""Favicon route and icon response."""


def test_favicon_returns_ico(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.mimetype in ("image/vnd.microsoft.icon", "image/x-icon")
    assert response.data.startswith(b"\x00\x00\x01\x00")
