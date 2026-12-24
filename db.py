from contextlib import contextmanager
from datetime import datetime, timezone
import re
import sqlite3
import ssl
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import parse_qs, unquote, urlparse

from config import Config


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_postgres() -> bool:
    url = Config.DATABASE_URL.lower()
    return url.startswith("postgres://") or url.startswith("postgresql://")


def _connect_postgres():
    import pg8000.dbapi

    parsed = urlparse(Config.DATABASE_URL)
    query = parse_qs(parsed.query)
    sslmode = (query.get("sslmode", [""])[0] or "").lower()

    ssl_context = None
    if sslmode in {"require", "verify-ca", "verify-full"} or "neon.tech" in (parsed.hostname or ""):
        ssl_context = ssl.create_default_context()

    return pg8000.dbapi.connect(
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        host=parsed.hostname or "localhost",
        port=parsed.port or 5432,
        database=(parsed.path or "").lstrip("/"),
        ssl_context=ssl_context,
    )


@contextmanager
def get_connection():
    if _is_postgres():
        conn = _connect_postgres()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        Config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(Config.DATABASE_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _adapt_sql(sql: str) -> str:
    if _is_postgres():
        return sql.replace("?", "%s")
    return sql


def _execute(conn, sql: str, params: Sequence[Any] = ()):
    cur = conn.cursor()
    cur.execute(_adapt_sql(sql), params)
    return cur


def _fetchone_dict(cur) -> Optional[Dict[str, Any]]:
    row = cur.fetchone()
    if row is None:
        return None
    if isinstance(row, sqlite3.Row):
        return dict(row)
    cols = [desc[0] for desc in cur.description]
    return dict(zip(cols, row))


def _fetchall_dicts(cur) -> List[Dict[str, Any]]:
    rows = cur.fetchall()
    if not rows:
        return []
    if isinstance(rows[0], sqlite3.Row):
        return [dict(r) for r in rows]
    cols = [desc[0] for desc in cur.description]
    return [dict(zip(cols, r)) for r in rows]


def init_db() -> None:
    with get_connection() as conn:
        if _is_postgres():
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS apps (
                    id SERIAL PRIMARY KEY,
                    slug TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    developer TEXT NOT NULL,
                    package_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    version TEXT NOT NULL,
                    android_min TEXT NOT NULL DEFAULT '8.0+',
                    file_size_bytes BIGINT NOT NULL DEFAULT 0,
                    rating DOUBLE PRECISION NOT NULL DEFAULT 4.5,
                    download_count BIGINT NOT NULL DEFAULT 0,
                    featured INTEGER NOT NULL DEFAULT 0,
                    short_description TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    changelog TEXT NOT NULL DEFAULT '',
                    icon_path TEXT NOT NULL DEFAULT '',
                    banner_path TEXT NOT NULL DEFAULT '',
                    apk_path TEXT NOT NULL DEFAULT '',
                    apk_filename TEXT NOT NULL DEFAULT '',
                    video_url TEXT NOT NULL DEFAULT '',
                    video_type TEXT NOT NULL DEFAULT 'none',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
            )
            _execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS screenshots (
                    id SERIAL PRIMARY KEY,
                    app_id INTEGER NOT NULL REFERENCES apps(id) ON DELETE CASCADE,
                    image_path TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0
                )
                """,
            )
            _execute(conn, "CREATE INDEX IF NOT EXISTS idx_apps_category ON apps(category)")
            _execute(conn, "CREATE INDEX IF NOT EXISTS idx_apps_featured ON apps(featured)")
            _execute(conn, "CREATE INDEX IF NOT EXISTS idx_screenshots_app_id ON screenshots(app_id)")
        else:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS apps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    developer TEXT NOT NULL,
                    package_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    version TEXT NOT NULL,
                    android_min TEXT NOT NULL DEFAULT '8.0+',
                    file_size_bytes INTEGER NOT NULL DEFAULT 0,
                    rating REAL NOT NULL DEFAULT 4.5,
                    download_count INTEGER NOT NULL DEFAULT 0,
                    featured INTEGER NOT NULL DEFAULT 0,
                    short_description TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    changelog TEXT NOT NULL DEFAULT '',
                    icon_path TEXT NOT NULL DEFAULT '',
                    banner_path TEXT NOT NULL DEFAULT '',
                    apk_path TEXT NOT NULL DEFAULT '',
                    apk_filename TEXT NOT NULL DEFAULT '',
                    video_url TEXT NOT NULL DEFAULT '',
                    video_type TEXT NOT NULL DEFAULT 'none',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS screenshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    app_id INTEGER NOT NULL,
                    image_path TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (app_id) REFERENCES apps(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_apps_category ON apps(category);
                CREATE INDEX IF NOT EXISTS idx_apps_featured ON apps(featured);
                CREATE INDEX IF NOT EXISTS idx_screenshots_app_id ON screenshots(app_id);
                """
            )


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return cleaned or "app"


def _unique_slug(conn, base_title: str, exclude_id: Optional[int] = None) -> str:
    base = slugify(base_title)
    candidate = base
    suffix = 2
    while True:
        if exclude_id is not None:
            cur = _execute(
                conn, "SELECT id FROM apps WHERE slug = ? AND id != ?", (candidate, exclude_id)
            )
        else:
            cur = _execute(conn, "SELECT id FROM apps WHERE slug = ?", (candidate,))
        if cur.fetchone() is None:
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


def _hydrate_app(conn, app_dict: Dict[str, Any]) -> Dict[str, Any]:
    app_dict["featured"] = bool(app_dict["featured"])
    cur = _execute(
        conn,
        "SELECT id, image_path, sort_order FROM screenshots WHERE app_id = ? ORDER BY sort_order ASC, id ASC",
        (app_dict["id"],),
    )
    app_dict["screenshots"] = _fetchall_dicts(cur)
    return app_dict


def list_apps(search: str = "", category: str = "", sort: str = "featured") -> List[Dict[str, Any]]:
    query = "SELECT * FROM apps WHERE 1=1"
    params: List[Any] = []

    if category and category.lower() != "all":
        query += " AND LOWER(category) = LOWER(?)"
        params.append(category.strip())

    if search.strip():
        like = f"%{search.strip()}%"
        query += (
            " AND (LOWER(title) LIKE LOWER(?) OR LOWER(developer) LIKE LOWER(?) "
            "OR LOWER(package_name) LIKE LOWER(?) OR LOWER(short_description) LIKE LOWER(?) "
            "OR LOWER(description) LIKE LOWER(?))"
        )
        params.extend([like, like, like, like, like])

    sort_key = (sort or "featured").lower()
    if sort_key == "newest":
        query += " ORDER BY created_at DESC, id DESC"
    elif sort_key == "downloads":
        query += " ORDER BY download_count DESC, created_at DESC"
    else:
        query += " ORDER BY featured DESC, download_count DESC, created_at DESC"

    with get_connection() as conn:
        cur = _execute(conn, query, params)
        rows = _fetchall_dicts(cur)
        return [_hydrate_app(conn, r) for r in rows]


def get_app_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        cur = _execute(conn, "SELECT * FROM apps WHERE slug = ?", (slug,))
        row = _fetchone_dict(cur)
        return _hydrate_app(conn, row) if row else None


def get_app_by_id(app_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        cur = _execute(conn, "SELECT * FROM apps WHERE id = ?", (app_id,))
        row = _fetchone_dict(cur)
        return _hydrate_app(conn, row) if row else None


def create_app(data: Dict[str, Any], screenshot_paths: Optional[List[str]] = None) -> Dict[str, Any]:
    now = _utc_now_iso()
    with get_connection() as conn:
        slug = _unique_slug(conn, data["title"])
        values = (
            slug,
            data["title"],
            data["developer"],
            data["package_name"],
            data["category"],
            data["version"],
            data.get("android_min", "8.0+"),
            int(data.get("file_size_bytes", 0)),
            float(data.get("rating", 4.5)),
            int(data.get("download_count", 0)),
            1 if data.get("featured") else 0,
            data.get("short_description", ""),
            data.get("description", ""),
            data.get("changelog", ""),
            data.get("icon_path", ""),
            data.get("banner_path", ""),
            data.get("apk_path", ""),
            data.get("apk_filename", ""),
            data.get("video_url", ""),
            data.get("video_type", "none"),
            now,
            now,
        )
        if _is_postgres():
            cur = _execute(
                conn,
                """
                INSERT INTO apps (
                    slug, title, developer, package_name, category, version,
                    android_min, file_size_bytes, rating, download_count, featured,
                    short_description, description, changelog,
                    icon_path, banner_path, apk_path, apk_filename,
                    video_url, video_type, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                RETURNING id
                """,
                values,
            )
            app_id = int(cur.fetchone()[0])
        else:
            cur = _execute(
                conn,
                """
                INSERT INTO apps (
                    slug, title, developer, package_name, category, version,
                    android_min, file_size_bytes, rating, download_count, featured,
                    short_description, description, changelog,
                    icon_path, banner_path, apk_path, apk_filename,
                    video_url, video_type, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
            app_id = int(cur.lastrowid)

        for idx, path in enumerate(screenshot_paths or []):
            _execute(
                conn,
                "INSERT INTO screenshots (app_id, image_path, sort_order) VALUES (?, ?, ?)",
                (app_id, path, idx),
            )

        row_cur = _execute(conn, "SELECT * FROM apps WHERE id = ?", (app_id,))
        row = _fetchone_dict(row_cur)
        return _hydrate_app(conn, row)


def update_app(
    app_id: int,
    data: Dict[str, Any],
    new_screenshot_paths: Optional[List[str]] = None,
    replace_screenshots: bool = False,
    remove_screenshot_ids: Optional[List[int]] = None,
) -> Optional[Dict[str, Any]]:
    now = _utc_now_iso()
    with get_connection() as conn:
        existing_cur = _execute(conn, "SELECT * FROM apps WHERE id = ?", (app_id,))
        existing = _fetchone_dict(existing_cur)
        if not existing:
            return None

        title = data.get("title", existing["title"])
        slug = existing["slug"]
        if title != existing["title"]:
            slug = _unique_slug(conn, title, exclude_id=app_id)

        _execute(
            conn,
            """
            UPDATE apps SET
                slug = ?,
                title = ?,
                developer = ?,
                package_name = ?,
                category = ?,
                version = ?,
                android_min = ?,
                file_size_bytes = ?,
                rating = ?,
                featured = ?,
                short_description = ?,
                description = ?,
                changelog = ?,
                icon_path = ?,
                banner_path = ?,
                apk_path = ?,
                apk_filename = ?,
                video_url = ?,
                video_type = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                slug,
                title,
                data.get("developer", existing["developer"]),
                data.get("package_name", existing["package_name"]),
                data.get("category", existing["category"]),
                data.get("version", existing["version"]),
                data.get("android_min", existing["android_min"]),
                int(data.get("file_size_bytes", existing["file_size_bytes"])),
                float(data.get("rating", existing["rating"])),
                1 if data.get("featured", bool(existing["featured"])) else 0,
                data.get("short_description", existing["short_description"]),
                data.get("description", existing["description"]),
                data.get("changelog", existing["changelog"]),
                data.get("icon_path", existing["icon_path"]),
                data.get("banner_path", existing["banner_path"]),
                data.get("apk_path", existing["apk_path"]),
                data.get("apk_filename", existing["apk_filename"]),
                data.get("video_url", existing["video_url"]),
                data.get("video_type", existing["video_type"]),
                now,
                app_id,
            ),
        )

        if replace_screenshots:
            _execute(conn, "DELETE FROM screenshots WHERE app_id = ?", (app_id,))
        elif remove_screenshot_ids:
            placeholders = ",".join("?" for _ in remove_screenshot_ids)
            _execute(
                conn,
                f"DELETE FROM screenshots WHERE app_id = ? AND id IN ({placeholders})",
                [app_id, *remove_screenshot_ids],
            )

        if new_screenshot_paths:
            max_cur = _execute(
                conn,
                "SELECT COALESCE(MAX(sort_order), -1) FROM screenshots WHERE app_id = ?",
                (app_id,),
            )
            start_order = int(max_cur.fetchone()[0]) + 1
            for offset, path in enumerate(new_screenshot_paths):
                _execute(
                    conn,
                    "INSERT INTO screenshots (app_id, image_path, sort_order) VALUES (?, ?, ?)",
                    (app_id, path, start_order + offset),
                )

        row_cur = _execute(conn, "SELECT * FROM apps WHERE id = ?", (app_id,))
        row = _fetchone_dict(row_cur)
        return _hydrate_app(conn, row)


def delete_app(app_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        cur = _execute(conn, "SELECT * FROM apps WHERE id = ?", (app_id,))
        row = _fetchone_dict(cur)
        if not row:
            return None
        app_dict = _hydrate_app(conn, row)
        _execute(conn, "DELETE FROM apps WHERE id = ?", (app_id,))
        return app_dict


def increment_download_count(app_id: int) -> int:
    with get_connection() as conn:
        _execute(
            conn,
            "UPDATE apps SET download_count = download_count + 1 WHERE id = ?",
            (app_id,),
        )
        cur = _execute(conn, "SELECT download_count FROM apps WHERE id = ?", (app_id,))
        row = cur.fetchone()
        return int(row[0]) if row else 0
