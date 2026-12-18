"""Private link generation, expiry, revocation, and invalid token tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from models import IST, PrivateVideoLink, Video, YogaClass, db, to_ist, utcnow
from models.private_link import LinkStatus
from tests.conftest import extract_csrf_token, login_as_admin, make_dummy_mp4, unlock_client_video


def _upload_test_video(app, client, class_name: str, title: str) -> int:
    csrf = extract_csrf_token(client.get("/admin/videos/upload").data)
    with app.app_context():
        yc = YogaClass.query.filter_by(name=class_name).first()
        cid = yc.id

    client.post(
        "/admin/videos/upload",
        data={
            "csrf_token": csrf,
            "class_id": str(cid),
            "title": title,
            "duration_seconds": "120",
            "video": (make_dummy_mp4(), "session.mp4"),
        },
        follow_redirects=True,
    )
    with app.app_context():
        return Video.query.filter_by(title=title).first().id


def test_private_link_generation_is_cryptographically_random(app, client):
    login_as_admin(client)
    vid_id = _upload_test_video(app, client, "Yoga Class", "Power Flow 1")

    csrf = extract_csrf_token(client.get(f"/admin/links/generate?video_id={vid_id}").data)
    resp = client.post(
        "/admin/links/generate",
        data={
            "csrf_token": csrf,
            "client_name": "Meera Patil",
            "phone": "9876543210",
            "external_client_id": "SYC-500",
            "video_id": str(vid_id),
            "expiry_preset": "7",
            "access_type": "ONE_TIME",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Private client link generated successfully" in resp.data
    assert b"Send on WhatsApp" in resp.data

    with app.app_context():
        link = PrivateVideoLink.query.first()
        assert link is not None
        assert len(link.token) >= 32
        assert link.token != str(link.id)
        assert link.status == LinkStatus.ACTIVE.value


def test_invalid_expired_and_revoked_tokens(app, client):
    login_as_admin(client)
    vid_id = _upload_test_video(app, client, "Pranayam & Meditation", "Morning Breath")

    csrf = extract_csrf_token(client.get("/admin/links/generate").data)
    client.post(
        "/admin/links/generate",
        data={
            "csrf_token": csrf,
            "client_name": "Riya Sharma",
            "phone": "9123456789",
            "video_id": str(vid_id),
            "expiry_preset": "1",
            "access_type": "ONE_TIME",
        },
        follow_redirects=True,
    )
    with app.app_context():
        link = PrivateVideoLink.query.first()
        token = link.token
        link_id = link.id

    # Logout so requests behave as an external client
    client.post("/admin/logout", data={"csrf_token": csrf})

    # 1. Invalid token
    bad = client.get("/watch/non-existent-random-token-12345")
    assert bad.status_code == 404
    assert b"Invalid Private Link" in bad.data

    # 2. Expired token
    with app.app_context():
        l = db.session.get(PrivateVideoLink, link_id)
        l.expires_at = utcnow() - timedelta(minutes=5)
        db.session.commit()

    exp = client.get(f"/watch/{token}")
    assert exp.status_code == 410
    assert b"This private link has expired." in exp.data

    # 3. Revoked token
    with app.app_context():
        l = db.session.get(PrivateVideoLink, link_id)
        l.expires_at = utcnow() + timedelta(days=3)
        l.status = LinkStatus.ACTIVE.value
        db.session.commit()

    login_as_admin(client)
    csrf2 = extract_csrf_token(client.get(f"/admin/links/{link_id}").data)
    client.post(f"/admin/links/{link_id}/revoke", data={"csrf_token": csrf2})
    client.post("/admin/logout", data={"csrf_token": csrf2})

    rev = client.get(f"/watch/{token}")
    assert rev.status_code == 403
    assert b"Access Revoked" in rev.data


def test_private_links_display_as_clickable_hyperlinks(app, client):
    import re

    login_as_admin(client)
    vid_id = _upload_test_video(app, client, "Yoga Class", "Hyperlink Flow")

    csrf = extract_csrf_token(client.get(f"/admin/links/generate?video_id={vid_id}").data)
    detail_resp = client.post(
        "/admin/links/generate",
        data={
            "csrf_token": csrf,
            "client_name": "Kavita Joshi",
            "phone": "9822001122",
            "video_id": str(vid_id),
            "expiry_preset": "7",
            "access_type": "ONE_TIME",
        },
        follow_redirects=True,
    )
    assert detail_resp.status_code == 200

    with app.app_context():
        link = PrivateVideoLink.query.first()
        assert link is not None
        token = link.token

    # 1. Link detail page uses <a href="..." target="_blank"> instead of non-clickable <input>
    detail_html = detail_resp.data.decode("utf-8")
    assert f'<a\n        id="privateWatchUrl"' in detail_html or 'id="privateWatchUrl"' in detail_html
    assert '<input type="text" id="privateWatchUrl"' not in detail_html
    link_matches = re.findall(
        rf'<a[^>]+href="(https?://[^"]+/watch/{re.escape(token)})"[^>]*target="_blank"',
        detail_html,
    )
    assert len(link_matches) >= 2  # Main link box + shared message preview

    # 2. Client Links page displays the blue clickable hyperlink in the row
    links_html = client.get("/admin/links/", follow_redirects=True).data.decode("utf-8")
    assert re.search(
        rf'<a[^>]+href="https?://[^"]+/watch/{re.escape(token)}"[^>]*target="_blank"[^>]*class="private-watch-hyperlink"',
        links_html,
    )

    # 3. Admin Dashboard Recent Client Links displays the blue clickable hyperlink
    dash_html = client.get("/admin/dashboard").data.decode("utf-8")
    assert re.search(
        rf'<a[^>]+href="https?://[^"]+/watch/{re.escape(token)}"[^>]*target="_blank"[^>]*class="private-watch-hyperlink',
        dash_html,
    )

    # 4. Clicking the hyperlink opens the private client introduction page immediately
    client.post("/admin/logout", data={"csrf_token": extract_csrf_token(detail_resp.data)})
    opened = client.get(f"/watch/{token}")
    assert opened.status_code == 200
    assert b"Hyperlink Flow" in opened.data


def test_ist_timezone_display_and_custom_expiry(app, client):
    """Verify stored UTC timestamps render in IST (UTC+05:30) and custom expiry parses IST."""
    # Direct filter & helper checks across UTC midnight boundary
    dt_utc_evening = datetime(2026, 12, 18, 12, 45, tzinfo=timezone.utc)  # 06:15 PM IST
    dt_utc_late = datetime(2026, 12, 18, 20, 0, tzinfo=timezone.utc)      # 19 Dec 01:30 AM IST
    assert to_ist(dt_utc_evening).tzinfo == IST
    assert app.jinja_env.filters["local_dt"](dt_utc_evening) == "18 Dec 2026, 06:15 PM IST"
    assert app.jinja_env.filters["local_dt"](dt_utc_late) == "19 Dec 2026, 01:30 AM IST"

    login_as_admin(client)
    vid_id = _upload_test_video(app, client, "Yoga Class", "IST Schedule Check")
    csrf = extract_csrf_token(client.get(f"/admin/links/generate?video_id={vid_id}").data)

    # Admin enters 2030-05-10 04:00 PM IST in Custom Expiry Date & Time
    detail_resp = client.post(
        "/admin/links/generate",
        data={
            "csrf_token": csrf,
            "client_name": "Meera Kulkarni",
            "phone": "9822003344",
            "video_id": str(vid_id),
            "expiry_preset": "custom",
            "custom_expiry": "2030-05-10T16:00",
            "access_type": "MULTI_WATCH",
        },
        follow_redirects=True,
    )
    assert detail_resp.status_code == 200
    detail_html = detail_resp.data.decode("utf-8")
    assert "10 May 2030, 04:00 PM IST" in detail_html

    with app.app_context():
        link = PrivateVideoLink.query.first()
        assert link is not None
        # Stored in UTC as 10:30 UTC (= 16:00 IST)
        exp_utc = link.expires_at
        if exp_utc.tzinfo is None:
            exp_utc = exp_utc.replace(tzinfo=timezone.utc)
        assert exp_utc.hour == 10 and exp_utc.minute == 30
        token = link.token

    links_html = client.get("/admin/links/").data.decode("utf-8")
    assert "04:00 PM IST" in links_html

    # Check client pages show IST expiry for multi-watch link
    client.post("/admin/logout", data={"csrf_token": extract_csrf_token(detail_resp.data)})
    intro_html = client.get(f"/watch/{token}").data.decode("utf-8")
    assert "10 May 2030, 04:00 PM IST" in intro_html

    pwd_html = client.get(f"/watch/{token}/play").data.decode("utf-8")
    assert "10 May 2030, 04:00 PM IST" in pwd_html

    watch_resp = unlock_client_video(client, token)
    assert watch_resp.status_code == 200
    assert "10 May 2030, 04:00 PM IST" in watch_resp.data.decode("utf-8")
