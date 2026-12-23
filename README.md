# Cloud-Based Bus Pass System

A modern, cloud-ready **Digital Bus Pass Management Platform** built with **Python, Flask, PostgreSQL (Supabase), HTML5, CSS3, and JavaScript**, ready for deployment on **Render**.

Students and passengers can register, apply for transit passes with ID document upload, receive tamper-proof QR-enabled digital passes, download them as PNG or PDF, and have passes verified in real time by transit inspectors and administrators.

---

## Folder Structure

```text
Cloud-Based Bus Pass System/
├── app/
│   ├── __init__.py               # Flask app factory, error handlers, security headers
│   ├── decorators.py             # Role-based access control (@admin_required)
│   ├── extensions.py             # SQLAlchemy, Flask-Login, CSRFProtect instances
│   ├── forms.py                  # WTForms with strict server-side validation
│   ├── models.py                 # Database models (User, Route, BusPassApplication, BusPass, VerificationLog)
│   ├── services.py               # QR generation, PNG pass rendering, secure upload, expiry sync, seeding
│   ├── auth/
│   │   ├── __init__.py
│   │   └── routes.py             # /register, /login, /logout
│   ├── main/
│   │   ├── __init__.py
│   │   └── routes.py             # /, /health, /dashboard, /apply, /pass, /verify, /api/verify
│   ├── admin/
│   │   ├── __init__.py
│   │   └── routes.py             # /admin, approve/reject, revoke, user toggle, route management
│   ├── static/
│   │   ├── css/styles.css        # SaaS design system, animations, responsive layout, print styles
│   │   └── js/app.js             # Toast notifications, counters, password strength, fare estimator, modals
│   └── templates/
│       ├── base.html
│       ├── landing.html
│       ├── verify.html
│       ├── partials/dashboard_shell.html
│       ├── auth/{login.html, register.html}
│       ├── user/{dashboard.html, apply.html, digital_pass.html}
│       ├── admin/dashboard.html
│       └── errors/{403.html, 404.html, 413.html, 500.html}
├── tests/
│   └── test_app.py               # Automated pytest suite
├── uploads/                      # Stored identity proof uploads (authenticated access only)
├── .env.example                  # Sample environment variables
├── .gitignore
├── config.py                     # Development, Testing, and Production configurations
├── Procfile                      # Gunicorn start command for Render
├── render.yaml                   # Render Infrastructure-as-Code blueprint
├── requirements.txt              # Python dependencies
├── run.py                        # Local development entry point
├── schema.sql                    # PostgreSQL / Supabase DDL schema
└── wsgi.py                       # Production WSGI entry point
```

---

## Key Features & Security

- **Authentication & RBAC:** Werkzeug password hashing, Flask-Login session cookies (`HttpOnly`, `SameSite=Lax`), `@admin_required` route protection.
- **Online Ticket Booking & Bus Passes:** Instant single/round-trip/day-pass ticket booking (`/book-ticket`) alongside monthly-to-annual bus pass applications (`/apply`).
- **Prevention of Ticket Loss, Theft & Incorrect Pricing:**
  - *Loss Prevention:* Passes & tickets persist in cloud PostgreSQL (Supabase) and can be viewed or downloaded as PNG/PDF anytime.
  - *Theft Prevention:* Account-bound ownership checks (`403` for unauthorized access) + cryptographic `secrets.token_urlsafe` QR signatures (`secrets.compare_digest`).
  - *Pricing Integrity:* Authoritative server-side `Decimal` fare calculation from database route tariffs; client-side values are display-only.
- **Scalability & Dynamic Server Provisioning:** Stateless WSGI application (`gunicorn` multi-worker/thread config in `Procfile` & `render.yaml`), PostgreSQL connection pooling (`pool_size`, `max_overflow`, `pool_recycle`, `pool_pre_ping`), and `/health` readiness checks supporting horizontal autoscaling on Render.
- **CSRF & Secure Uploads:** Global `CSRFProtect`, extension + magic-byte validation, 5 MB cap, UUID filenames, and authenticated document access.
- **Automatic Expiry Tracking:** Automatically transitions passes & tickets past their validity date to `expired`.

---

## 1. Running in VS Code (Recommended)

1. **Extract** `Cloud-Based Bus Pass System.zip` and open the `Cloud-Based Bus Pass System` folder in **VS Code** (`File -> Open Folder...`).
2. Open the VS Code integrated terminal (`Ctrl + ~`) and create your virtual environment:
   - **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     pip install -r requirements.txt
     copy .env.example .env
     ```
   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     pip install -r requirements.txt
     cp .env.example .env
     ```
3. Press **`F5`** (or open **Run and Debug** -> **Run CloudBus Pass (Flask)**) — VS Code uses `.vscode/launch.json` to start the app automatically!
   *(Or run `python run.py` in the terminal.)*
4. Open `http://127.0.0.1:5000` in your browser.

### Default Admin Login (Local Dev)
- If using `.env.example` defaults:
  - **Email:** `admin@cloudbuspass.edu`
  - **Password:** `ChangeMeAdmin@2026`
  *(Change `ADMIN_PASSWORD` in `.env` and Render environment variables before deploying!)*

---

## 2. Running Automated Tests

Run the full `pytest` test suite:
```bash
pytest -v
```

---

## 3. Supabase PostgreSQL Setup

1. Create a free account at [Supabase](https://supabase.com/) and create a new project.
2. Open **SQL Editor** in your Supabase project, paste the contents of `schema.sql`, and click **Run** to create all tables and indexes.
3. Go to **Project Settings -> Database -> Connection string -> URI** (use the **Transaction / Session Pooler** URI for IPv4 compatibility on Render).
4. Append `?sslmode=require` if not already present, e.g.:
   ```text
   postgresql://postgres.<project-ref>:<your-db-password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
   ```
5. Put this URI in your `.env` as `DATABASE_URL` (and later in Render's Environment Variables).

---

## 4. Deploying to Render Cloud

1. **Push your code to GitHub:**
   ```bash
   git init
   git add .
   git commit -m "Initial commit: Cloud-Based Bus Pass System"
   git branch -M main
   git remote add origin https://github.com/<your-username>/cloud-bus-pass-system.git
   git push -u origin main
   ```
   *(Make sure `.env` is NOT committed — `.gitignore` already excludes it.)*

2. **Create a Web Service on Render:**
   - Sign in at [Render](https://render.com/) and click **New + -> Web Service**.
   - Connect your GitHub repository.
   - Configure the service (or use `render.yaml` Blueprint):
     - **Runtime:** Python 3
     - **Build Command:** `pip install -r requirements.txt`
     - **Start Command:** `gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60`
     - **Health Check Path:** `/health`

3. **Set Environment Variables in Render Dashboard:**
   - `FLASK_ENV` = `production`
   - `SECRET_KEY` = *(click Generate or enter a 32+ char random string)*
   - `DATABASE_URL` = *(your Supabase PostgreSQL URI with `?sslmode=require`)*
   - `ADMIN_EMAIL` = `admin@cloudbuspass.edu`
   - `ADMIN_PASSWORD` = *(a strong password)*
   - `APP_BASE_URL` = `https://<your-render-app-name>.onrender.com`

4. **Deploy:** Click **Create Web Service**. Once live, visit `https://<your-render-app-name>.onrender.com/health` to confirm `{"status":"ok","database":"connected"}`.
