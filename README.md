# Shree Yoga Class — Private Yoga Video Platform

A production-ready, mobile-responsive private yoga video web application built with **Python + Flask**, **SQLite / PostgreSQL (SQLAlchemy)**, and **HTML5 / CSS3 / JavaScript**.

- **Website:** Shree Yoga Class  
- **Instructor:** Bhagyashree Nirmala Rajaram Gunjal (`Yoga Instructor, Power Yoga Instructor & Face Yoga Instructor`)  
- **Contact / WhatsApp:** `7977239767`  

Only the single administrator/instructor can log in to upload videos, organize classes, and generate private WhatsApp links. Clients do not have accounts or dashboards and can only watch the specific private video assigned to their cryptographically random token (`/watch/<token>`), enforced server-side with **one-time watch**, **interruption recovery**, **link expiration**, **revocation**, and **admin reset/reissue**.

---

## Project Structure

```text
shree-yoga-class/
├── app.py                   # Flask application factory & security headers
├── config.py                # Development / Production / Testing configuration
├── requirements.txt         # Python dependencies
├── .env.example             # Environment variable template
├── README.md                # Setup, usage & production deployment guide
├── instance/
│   └── database.db          # SQLite database (auto-created in local dev)
├── models/                  # SQLAlchemy models (Admin, YogaClass, Video, Client, PrivateVideoLink, WatchSession, ActivityLog, SiteSettings)
├── routes/                  # Flask Blueprints (auth, admin, classes, videos, links, watch, errors)
├── services/                # Business logic (auth, storage, link state machine, analytics, seeding)
├── templates/               # Jinja2 templates (admin, auth, client watch, error pages)
├── static/
│   ├── css/styles.css       # Mobile-first Forest Green, Cream & Gold theme
│   ├── js/admin.js          # Mobile drawer, upload progress, WhatsApp sync, copy tools
│   ├── js/player.js         # Client playback telemetry & server completion lock
│   └── images/              # Logo, hero banner, and class thumbnails
├── uploads/
│   ├── videos/              # Private dev video storage (NOT served publicly)
│   └── thumbnails/          # Managed uploaded thumbnails (admin-protected route)
└── tests/                   # Automated pytest suite & end-to-end acceptance test
```

---

## 1. Requirements

- **Python 3.11 or 3.12+** (tested on Python 3.12)
- **pip** / virtual environment (`venv`)
- **VS Code** (recommended)
- For production:
  - **PostgreSQL** database (`DATABASE_URL`)
  - **Cloudflare Stream** account (for signed private HLS/iframe streaming)
  - HTTPS reverse proxy (Nginx / Caddy / Render / Railway / Fly.io)

---

## 2. Python Installation & 3. Virtual Environment (VS Code Terminal)

Open the project folder in **VS Code**, open the integrated terminal (`Ctrl + ~`), and run:

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
```

---

## 4. Installing Dependencies

With your virtual environment activated:

```powershell
pip install -r requirements.txt
```

---

## 5. Environment Variables

Copy `.env.example` to `.env`:

### Windows (PowerShell)
```powershell
Copy-Item .env.example .env
```

### macOS / Linux
```bash
cp .env.example .env
```

Edit `.env` and set strong values before running:

| Variable | Purpose |
|---|---|
| `FLASK_ENV` | `development` locally, `production` when deployed |
| `SECRET_KEY` | Generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `APP_BASE_URL` | Public origin (e.g. `https://videos.shreeyogaclass.com`) used in WhatsApp links |
| `DATABASE_URL` | `sqlite:///database.db` locally, or `postgresql+psycopg://user:pass@host:5432/dbname` in production |
| `ADMIN_USERNAME` | Admin login username |
| `ADMIN_EMAIL` | Admin login email |
| `ADMIN_PASSWORD` | Strong initial admin password (never committed to git) |
| `VIDEO_STORAGE_PROVIDER` | `local` (dev) or `cloudflare_stream` (production) |
| `SEED_SAMPLE_DATA` | `true` for local dev sample videos/links, `false` for clean production |

---

## 6. Database Setup & 7. Running Locally

On startup, `app.py` automatically creates all tables, seeds the 6 core yoga classes, creates the admin account from `.env`, and (if `SEED_SAMPLE_DATA=true`) populates removable sample videos/links.

Run the development server in VS Code terminal:

```powershell
python app.py
```

Open your browser to:
- **Admin Login:** `http://127.0.0.1:5000/admin/login`

---

## 8. Admin Login Setup

1. Ensure `ADMIN_USERNAME`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD` are set in `.env` before the first run.
2. Sign in at `/admin/login` using either your username or email and password.
3. To change your password later or sign out all active devices, visit **Settings** in the admin sidebar.
4. To remove development sample videos when ready to publish real classes, click **Remove Sample Data** inside **Settings**.

---

## 9. Video Storage Setup (Development vs Production)

### Local Development (`VIDEO_STORAGE_PROVIDER=local`)
- Videos are saved in `uploads/videos/`, which is **outside** `static/` and has **no public route**.
- Playback happens exclusively through `/stream/<signed_stream_token>`, which verifies:
  1. Valid HMAC-SHA256 signature and short expiry (`SIGNED_STREAM_TTL_SECONDS`, default `120` seconds)
  2. Live database `PrivateVideoLink` state (`ACTIVE` or `WATCHING`, not `COMPLETED`, `EXPIRED`, or `REVOKED`)
  3. Active `WatchSession` token

### Production (`VIDEO_STORAGE_PROVIDER=cloudflare_stream`)
Configure these 5 environment variables in `.env` (or your hosting provider's secret manager):
1. `VIDEO_STORAGE_PROVIDER=cloudflare_stream`
2. `CLOUDFLARE_ACCOUNT_ID` — From Cloudflare Dashboard → Stream
3. `CLOUDFLARE_API_TOKEN` — API Token with **Stream:Edit** permission
4. `CLOUDFLARE_STREAM_CUSTOMER_SUBDOMAIN` — e.g. `customer-xxxxxxxxxxxx.cloudflarestream.com`
5. `CLOUDFLARE_STREAM_KEY_ID` & `CLOUDFLARE_STREAM_JWK` — Created via Cloudflare Stream Signing Keys API (`POST /accounts/{id}/stream/keys`)

Uploaded videos automatically set `requireSignedURLs: true`, and client playback URLs are signed RS256 JWTs with short expiration (`downloadable: false`).

> **Security Note:** While signed URLs, `nodownload`, disabled picture-in-picture, and one-time server locks prevent casual downloading and URL sharing, no web application can completely prevent OS-level or external camera screen recording on a user's device.

---

## 10. Production Deployment & 11. Security Configuration

1. Set `FLASK_ENV=production`, `SEED_SAMPLE_DATA=false`, and `SESSION_COOKIE_SECURE=true` (requires HTTPS).
2. Provision a PostgreSQL database and set `DATABASE_URL=postgresql+psycopg://...`.
3. Configure Cloudflare Stream credentials above.
4. Run behind Gunicorn + HTTPS reverse proxy:
   ```bash
   gunicorn -w 4 -b 0.0.0.0:8000 app:app
   ```
5. Built-in security protections include:
   - `scrypt` password hashing (`werkzeug.security`)
   - Flask-WTF CSRF protection on all forms and player progress heartbeats
   - HTTP-only, `SameSite=Lax`, `Secure` (in production) session cookies
   - `session_version` invalidation for "Logout All Sessions"
   - Rate limiting via `Flask-Limiter` on `/admin/login`, `/watch/<token>`, and `/api/watch/<token>/progress`
   - Security response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: no-store` on client watch responses)

---

## 12. Creating Classes & 13. Uploading Videos

The dashboard starts with your six core classes:
1. **Yoga Class**
2. **Face Yoga Class**
3. **Face Yoga Masterclass**
4. **Head Massage Class + Eye Exercise & Massage**
5. **Facial Session**
6. **Pranayam & Meditation**

- Click **+ Add New Class** on the Dashboard or **My Classes** to add more classes anytime.
- Click **+ Add Video** on any class card (or **Manage Videos → + Upload Video**) to upload MP4, WebM, MOV, or M4V videos with optional custom thumbnails and live upload progress.

---

## 14. Generating Private Links & WhatsApp Sharing

1. Open any video (or click **Generate Link** in the sidebar) and select **Generate Private Link**.
2. Enter **Client Name**, **Phone Number**, optional **Client ID**, **Expiry** (`1`, `3`, `7`, `15`, `30` days, or custom), and **Access Type** (defaults to `ONE_TIME`).
3. The server generates a 256-bit cryptographically random token (`secrets.token_urlsafe(32)`), e.g. `/watch/<secure-random-token>`.
4. Edit the pre-filled WhatsApp greeting if desired and click **Copy Link** or **Send on WhatsApp**.

---

## 15. How One-Time Watch & Admin Reset Work

1. Link begins in **`ACTIVE`** state.
2. When the client opens `/watch/<token>`, the server checks expiry, revocation, and completion status, then transitions **`ACTIVE → WATCHING`** and opens a `WatchSession`.
3. If the client accidentally closes their browser before reaching the completion threshold (default **90%**), the video is **not** falsely locked; reopening the link resumes from their furthest watched timestamp (up to `MAX_SESSION_RESTARTS=5` to prevent restart abuse).
4. Once the video reaches the completion threshold or finishes playing, `/api/watch/<token>/progress` transitions **`WATCHING → COMPLETED`** in the database.
5. Any subsequent refresh, reopen, or attempt from another phone/browser displays **Video Access Completed** (`403`) and refuses playback.
6. If a client had a genuine technical issue, open **Client Links** and click **Reset Access**. The old token is permanently marked **`REVOKED`**, a brand-new random token is generated as **`ACTIVE`**, and the reset is recorded in the Activity Log.

---

## Running Automated Tests

```powershell
pytest -v
```
