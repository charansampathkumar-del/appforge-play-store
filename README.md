# AppForge Store — Play Store-Style APK Publishing & Storefront

A full-stack Android app & game storefront built with **Python + Flask + SQLite** and a responsive Play Store-inspired frontend. Creators can upload `.apk` binaries, icons, banners, screenshots, and promo videos via a passcode-protected portal, while visitors can browse, search, filter, preview media, and download APKs with Android installation instructions.

---

## Features

- **Storefront & Discovery (`/`)**:
  - Live search across app titles, developers, package names, and descriptions.
  - Category filters (`All`, `Games`, `Productivity`, `Tools`, `Entertainment`, `Social`).
  - Sorting (`Featured`, `Newest`, `Most Downloaded`) and Featured Spotlight cards.
- **App & Game Detail Pages (`/apps/<slug>`)**:
  - App icon, feature banner, developer, package name, version, file size, Android requirement, star rating, and live download counter.
  - Interactive media gallery with screenshot lightbox and uploaded (`.mp4`/`.webm`) or embedded (YouTube/Vimeo) promo video playback.
  - Prominent **Download APK** button serving `application/vnd.android.package-archive` with `Content-Disposition: attachment` and atomic download counting.
  - Built-in **"How to Install APK on Android"** guide modal.
- **Creator / Admin Portal (`/admin`)**:
  - Passcode-protected session authentication (`ADMIN_PASSCODE`, default `admin123`).
  - Create, edit, and delete listings with automatic APK file size calculation and file type/size validation.
- **Sample Seed Data**:
  - Automatically seeds 4 sample apps/games (*Nebula Drift*, *FocusFlow Notes*, *NetPulse Toolbox*, *BeatWave Radio*) with placeholder media and sample `.apk` packages on first run.

---

## Local Setup & Running

1. **Create and activate a virtual environment**:
   ```powershell
   cd C:\Users\user\.gemini\antigravity\scratch\play-store-app
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
3. **Run the application**:
   ```powershell
   python app.py
   ```
4. Open **http://127.0.0.1:5000** in your browser.

---

## Uploading APKs & Media

1. Click the discreet circular **CR** monogram badge in the bottom-right corner of any page.
2. Sign in with your admin password (configured via `ADMIN_PASSWORD`, default: `Ch994586`).
3. Once signed in, an HTTP-only session cookie unlocks the **Creator Dashboard** (`/admin`) as well as inline **Edit** and **Delete App** controls on storefront cards and app detail pages.
4. Click **+ Publish New App** and fill in:
   - **Title, Developer, Package Name, Category, Version, Min Android Version**
   - **APK File (`.apk`)**: up to 200 MB; size is computed automatically on upload.
   - **Icon & Screenshots (`.png`, `.jpg`, `.webp`)**: up to 10 MB each.
   - **Promo Video**: upload an `.mp4`/`.webm` (up to 100 MB) or paste a YouTube/Vimeo URL.
4. Click **Save & Publish**. You can edit or delete any listing from the Creator Portal table.

---

## Configuration (Environment Variables)

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | `dev-secret-change-in-production` | Flask session signing key |
| `ADMIN_PASSWORD` | `Ch994586` | Admin password for the CR login modal and `/admin` |
| `DATABASE_PATH` | `./store.db` | SQLite database file path |
| `UPLOAD_ROOT` | `./uploads` | Local directory for APKs and media |
| `MAX_CONTENT_LENGTH` | `262144000` (250 MB) | Max multipart upload size |
| `HOST` | `127.0.0.1` | Server bind host |
| `PORT` | `5000` | Server port |

---

## Deployment & Scaling Storage

- **Production WSGI Server**: Run behind Gunicorn (Linux) or Waitress (Windows/Linux):
  ```bash
  gunicorn -w 4 -b 0.0.0.0:8000 "app:app"
  ```
- **Large APKs & Videos (Object Storage)**:
  - `storage.py` defines a `StorageBackend` abstract base class (`save_file`, `delete_file`, `resolve_local_path`).
  - To deploy on serverless or ephemeral-disk hosts (Render, Fly.io, Cloud Run), implement a `S3StorageBackend` or `R2StorageBackend` (using `boto3` for AWS S3 / Cloudflare R2 or `firebase-admin` for Firebase Storage) and return signed/CDN download URLs from `/api/apps/<id>/download` after incrementing the download counter.
