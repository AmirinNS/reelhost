"""Embed page access, CSP allowlists and owner domain editing."""
import re

import pytest

from modules import videos


def test_private_embed_needs_a_token(client, ready_video):
    assert client.get(f"/embed/{ready_video['_id']}").status_code == 403


def test_empty_allowlist_blocks_framing(client, ready_video):
    from modules import signing

    token = signing.sign(str(ready_video["_id"]), signing.expires_in(3600))
    response = client.get(f"/embed/{ready_video['_id']}", query_string={"t": token})
    assert response.status_code == 200
    assert response.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
    assert b"cdn.jsdelivr.net/npm/hls.js" in response.data
    assert b'id="player"' in response.data
    assert b'class="rh-nav"' not in response.data
    assert b'id="footer"' not in response.data


def test_allowed_domains_are_in_csp(client, db, ready_video):
    videos.set_embed_domains(db, ready_video["_id"], ["learn.example.com", "localhost:5075"])
    from modules import signing

    token = signing.sign(str(ready_video["_id"]), signing.expires_in(3600))
    response = client.get(f"/embed/{ready_video['_id']}", query_string={"t": token})
    assert response.headers["Content-Security-Policy"] == (
        "frame-ancestors learn.example.com localhost:5075"
    )


def test_owner_can_add_and_remove_domains(owner_client, db, ready_video):
    url = f"/videos/{ready_video['_id']}/embed-domains"
    response = owner_client.post(url, data={"domain": "Learn.Example.com"},
                                 headers={"X-Requested-With": "XMLHttpRequest"})
    assert response.status_code == 200
    assert response.get_json()["embed_domains"] == ["learn.example.com"]
    response = owner_client.post(url, data={"domain": "learn.example.com", "action": "remove"},
                                 headers={"X-Requested-With": "XMLHttpRequest"})
    assert response.get_json()["embed_domains"] == []
    assert videos.get_video(db, ready_video["_id"])["embed_domains"] == []


@pytest.mark.parametrize("domain", ["", "https://example.com", "example.com/path", "*.example.com",
                                    "example.com; script-src *", "example.com:99999", "bad domain"])
def test_invalid_domains_are_refused(owner_client, db, ready_video, domain):
    response = owner_client.post(
        f"/videos/{ready_video['_id']}/embed-domains",
        data={"domain": domain}, headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert response.status_code == 400
    assert videos.get_video(db, ready_video["_id"])["embed_domains"] == []


def test_stranger_cannot_edit_embed_domains(client, db, ready_video):
    from modules import users

    users.create_user(db, "stranger@example.com", "password123")
    client.post("/login", data={"email": "stranger@example.com", "password": "password123"})
    response = client.post(f"/videos/{ready_video['_id']}/embed-domains",
                           data={"domain": "example.com"})
    assert response.status_code == 404


def test_watch_has_the_embed_tab_and_snippet(owner_client, ready_video):
    body = owner_client.get(f"/watch/{ready_video['_id']}").data.decode()
    assert 'id="tab-embed"' in body
    assert "Allowed sites" in body
    assert 'id="embed-code"' in body
    assert "allowfullscreen" in body
    assert 'id="embed-size"' in body
    snippet = re.search(r'<textarea[^>]*id="embed-code"[^>]*>(.*?)</textarea>', body, re.DOTALL)
    assert snippet
    assert "/embed/" in snippet.group(1)
    assert "?t=" in snippet.group(1)
    assert "&lt;iframe" in body  # Jinja escapes the snippet's HTML


def test_pages_other_than_embed_refuse_cross_site_framing(client):
    response = client.get("/login")
    assert response.headers["Content-Security-Policy"] == "frame-ancestors 'self'"
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
