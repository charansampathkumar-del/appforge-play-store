from functools import wraps
import re
from typing import Any, Dict, List

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
)
from xml.sax.saxutils import escape as xml_escape
from werkzeug.exceptions import RequestEntityTooLarge

from config import Config
from db import (
    create_app as db_create_app,
    delete_app as db_delete_app,
    get_app_by_id,
    get_app_by_slug,
    increment_download_count,
    init_db,
    list_apps,
    update_app as db_update_app,
)
from seed import seed_if_empty
from storage import StorageBackend, StorageValidationError, get_storage_backend

PRESIGN_RULES = {
    "apk": ("apks", Config.ALLOWED_APK_EXTENSIONS, Config.MAX_APK_SIZE_BYTES),
    "icon": ("icons", Config.ALLOWED_IMAGE_EXTENSIONS, Config.MAX_IMAGE_SIZE_BYTES),
    "banner": ("banners", Config.ALLOWED_IMAGE_EXTENSIONS, Config.MAX_IMAGE_SIZE_BYTES),
    "screenshot": ("screenshots", Config.ALLOWED_IMAGE_EXTENSIONS, Config.MAX_IMAGE_SIZE_BYTES),
    "video": ("videos", Config.ALLOWED_VIDEO_EXTENSIONS, Config.MAX_VIDEO_SIZE_BYTES),
}


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024
    if kb < 1024:
        return f"{kb:.1f} KB"
    mb = kb / 1024
    if mb < 1024:
        return f"{mb:.1f} MB"
    gb = mb / 1024
    return f"{gb:.2f} GB"


def _format_downloads(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M+"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K+"
    return str(count)


def _normalize_embed_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        return ""
    yt_match = re.match(
        r"^https?://(?:www\.)?(?:youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{6,})",
        url,
    )
    if yt_match:
        return f"https://www.youtube.com/embed/{yt_match.group(1)}"
    vimeo_match = re.match(r"^https?://(?:www\.)?vimeo\.com/(\d+)", url)
    if vimeo_match:
        return f"https://player.vimeo.com/video/{vimeo_match.group(1)}"
    return url


def _serialize_app(app_dict: Dict[str, Any], storage: StorageBackend) -> Dict[str, Any]:
    out = dict(app_dict)
    out["file_size_formatted"] = _format_size(out.get("file_size_bytes", 0))
    out["download_count_formatted"] = _format_downloads(out.get("download_count", 0))
    out["icon_url"] = storage.public_url(out["icon_path"]) if out.get("icon_path") else ""
    out["banner_url"] = storage.public_url(out["banner_path"]) if out.get("banner_path") else ""
    out["video_src"] = (
        storage.public_url(out["video_url"])
        if out.get("video_type") == "upload" and out.get("video_url")
        else out.get("video_url", "")
    )
    out["screenshots"] = [
        {
            "id": s["id"],
            "image_path": s["image_path"],
            "url": storage.public_url(s["image_path"]),
            "sort_order": s["sort_order"],
        }
        for s in out.get("screenshots", [])
    ]
    return out


def create_flask_app() -> Flask:
    flask_app = Flask(__name__)
    flask_app.config.from_object(Config)

    storage = get_storage_backend()
    init_db()
    seed_if_empty(storage)

    def admin_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("is_admin"):
                return jsonify({"error": "Admin authentication required."}), 401
            return fn(*args, **kwargs)

        return wrapper

    @flask_app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err):
        max_mb = Config.MAX_CONTENT_LENGTH // (1024 * 1024)
        return jsonify({"error": f"Upload exceeds maximum request size ({max_mb} MB)."}), 413

    @flask_app.context_processor
    def inject_site_globals():
        base_url = Config.SITE_URL or request.url_root.rstrip("/")
        return {
            "site_name": Config.SITE_NAME,
            "site_url": base_url,
            "google_site_verification": Config.GOOGLE_SITE_VERIFICATION,
        }

    # -------------------- Health, SEO & Pages --------------------
    @flask_app.route("/health")
    def health_check():
        return jsonify({"status": "ok", "storage": Config.STORAGE_BACKEND})

    @flask_app.route("/robots.txt")
    def robots_txt():
        base_url = Config.SITE_URL or request.url_root.rstrip("/")
        body = (
            "User-agent: *\n"
            "Allow: /\n"
            "Disallow: /admin\n"
            "Disallow: /api/\n\n"
            f"Sitemap: {base_url}/sitemap.xml\n"
        )
        return Response(body, mimetype="text/plain")

    @flask_app.route("/sitemap.xml")
    def sitemap_xml():
        base_url = Config.SITE_URL or request.url_root.rstrip("/")
        apps = list_apps(sort="newest")
        urls = [
            f"  <url><loc>{xml_escape(base_url)}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>"
        ]
        for a in apps:
            loc = xml_escape(f"{base_url}/apps/{a['slug']}")
            lastmod = xml_escape((a.get("updated_at") or "")[:10])
            lastmod_tag = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
            urls.append(
                f"  <url><loc>{loc}</loc>{lastmod_tag}<changefreq>weekly</changefreq><priority>0.8</priority></url>"
            )
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(urls)
            + "\n</urlset>\n"
        )
        return Response(xml, mimetype="application/xml")

    @flask_app.route("/")
    def index_page():
        return render_template(
            "index.html",
            categories=Config.CATEGORIES,
            is_admin=bool(session.get("is_admin")),
        )

    @flask_app.route("/apps/<slug>")
    def detail_page(slug: str):
        app_row = get_app_by_slug(slug)
        if not app_row:
            abort(404)
        return render_template(
            "detail.html",
            app=_serialize_app(app_row, storage),
            is_admin=bool(session.get("is_admin")),
        )

    @flask_app.route("/admin")
    def admin_page():
        return render_template(
            "admin.html",
            categories=Config.CATEGORIES,
            is_admin=bool(session.get("is_admin")),
        )

    @flask_app.route("/uploads/<path:filename>")
    def serve_upload(filename: str):
        return send_from_directory(Config.UPLOAD_ROOT, filename)

    @flask_app.route("/favicon.ico")
    def favicon():
        return ("", 204)

    # -------------------- Public API --------------------
    @flask_app.route("/api/apps", methods=["GET"])
    def api_list_apps():
        search = request.args.get("q", "")
        category = request.args.get("category", "")
        sort = request.args.get("sort", "featured")
        rows = list_apps(search=search, category=category, sort=sort)
        return jsonify(
            {
                "apps": [_serialize_app(r, storage) for r in rows],
                "categories": Config.CATEGORIES,
            }
        )

    @flask_app.route("/api/apps/<int:app_id>", methods=["GET"])
    def api_get_app(app_id: int):
        row = get_app_by_id(app_id)
        if not row:
            return jsonify({"error": "App not found."}), 404
        return jsonify({"app": _serialize_app(row, storage)})

    @flask_app.route("/api/apps/<int:app_id>/download", methods=["GET"])
    def api_download_apk(app_id: int):
        row = get_app_by_id(app_id)
        if not row or not row.get("apk_path"):
            return jsonify({"error": "APK file not found for this app."}), 404

        download_name = row.get("apk_filename") or f"{row['slug']}.apk"

        if storage.is_cloud:
            cloud_url = storage.get_download_url(row["apk_path"], download_name)
            if not cloud_url:
                return jsonify({"error": "APK file is missing from cloud storage."}), 404
            increment_download_count(app_id)
            return redirect(cloud_url, code=302)

        local_path = storage.resolve_local_path(row["apk_path"])
        if not local_path or not local_path.is_file():
            return jsonify({"error": "APK file is missing from storage."}), 404

        increment_download_count(app_id)
        return send_from_directory(
            local_path.parent,
            local_path.name,
            mimetype="application/vnd.android.package-archive",
            as_attachment=True,
            download_name=download_name,
        )

    # -------------------- Admin Auth & Storage Presign --------------------
    @flask_app.route("/api/admin/login", methods=["POST"])
    def api_admin_login():
        payload = request.get_json(silent=True) or {}
        passcode = str(payload.get("password") or payload.get("passcode") or "")
        if passcode == Config.ADMIN_PASSWORD:
            session["is_admin"] = True
            return jsonify({"ok": True})
        return jsonify({"error": "Invalid admin password."}), 403

    @flask_app.route("/api/admin/logout", methods=["POST"])
    def api_admin_logout():
        session.pop("is_admin", None)
        return jsonify({"ok": True})

    @flask_app.route("/api/admin/storage-info", methods=["GET"])
    @admin_required
    def api_storage_info():
        used_bytes = storage.get_used_bytes()
        max_bytes = Config.MAX_STORAGE_BYTES
        percent = round((used_bytes / max_bytes) * 100, 2) if max_bytes > 0 else 0
        return jsonify(
            {
                "mode": "r2" if storage.is_cloud else "local",
                "used_bytes": used_bytes,
                "max_bytes": max_bytes,
                "used_formatted": _format_size(used_bytes),
                "max_formatted": _format_size(max_bytes),
                "percent_used": min(100, percent),
            }
        )

    @flask_app.route("/api/admin/presign", methods=["POST"])
    @admin_required
    def api_presign_upload():
        if not storage.is_cloud:
            return jsonify({"error": "Presigned uploads require Cloudflare R2 storage."}), 400
        payload = request.get_json(silent=True) or {}
        kind = str(payload.get("kind", "")).lower()
        if kind not in PRESIGN_RULES:
            return jsonify({"error": f"Unsupported upload kind '{kind}'."}), 400
        folder, allowed_exts, max_bytes = PRESIGN_RULES[kind]
        try:
            presigned = storage.generate_presigned_upload(
                folder=folder,
                filename=str(payload.get("filename", "")),
                content_type=str(payload.get("content_type", "application/octet-stream")),
                size_bytes=int(payload.get("size_bytes", 0)),
                allowed_exts=allowed_exts,
                max_bytes=max_bytes,
            )
            return jsonify(presigned)
        except StorageValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            return jsonify({"error": f"Failed to presign upload: {exc}"}), 500

    # -------------------- Admin CRUD --------------------
    def _validate_metadata(form) -> Dict[str, Any]:
        title = (form.get("title") or "").strip()
        developer = (form.get("developer") or "").strip()
        package_name = (form.get("package_name") or "").strip()
        category = (form.get("category") or "").strip()
        version = (form.get("version") or "").strip()
        android_min = (form.get("android_min") or "8.0+").strip()
        short_description = (form.get("short_description") or "").strip()
        description = (form.get("description") or "").strip()
        changelog = (form.get("changelog") or "").strip()
        featured = str(form.get("featured", "")).lower() in {"1", "true", "on", "yes"}

        if not title or not developer or not package_name or not version:
            raise StorageValidationError(
                "Title, Developer, Package Name, and Version are required."
            )
        if category not in Config.CATEGORIES:
            raise StorageValidationError(
                f"Invalid category '{category}'. Choose one of: {', '.join(Config.CATEGORIES)}."
            )
        try:
            rating = float(form.get("rating") or 4.5)
            rating = max(1.0, min(5.0, round(rating, 1)))
        except ValueError:
            raise StorageValidationError("Rating must be a number between 1.0 and 5.0.")

        return {
            "title": title,
            "developer": developer,
            "package_name": package_name,
            "category": category,
            "version": version,
            "android_min": android_min or "8.0+",
            "rating": rating,
            "featured": featured,
            "short_description": short_description,
            "description": description,
            "changelog": changelog,
        }

    @flask_app.route("/api/admin/apps", methods=["POST"])
    @admin_required
    def api_create_app():
        saved_paths: List[str] = []
        try:
            meta = _validate_metadata(request.form)

            # Support either direct-R2 keys or multipart file uploads
            apk_key = (request.form.get("apk_key") or "").strip()
            if apk_key:
                apk_path = apk_key
                apk_filename = (request.form.get("apk_filename") or "app.apk").strip()
                apk_size = int(request.form.get("apk_size_bytes") or 0)
            else:
                apk_file = request.files.get("apk")
                if not apk_file or not apk_file.filename:
                    raise StorageValidationError("An .apk file is required when creating a listing.")
                stored_apk = storage.save_file(
                    apk_file, "apks", Config.ALLOWED_APK_EXTENSIONS, Config.MAX_APK_SIZE_BYTES
                )
                apk_path = stored_apk.relative_path
                apk_filename = stored_apk.original_name
                apk_size = stored_apk.size_bytes
                saved_paths.append(apk_path)

            icon_key = (request.form.get("icon_key") or "").strip()
            if icon_key:
                icon_path = icon_key
            else:
                icon_file = request.files.get("icon")
                if not icon_file or not icon_file.filename:
                    raise StorageValidationError("An app icon image is required.")
                stored_icon = storage.save_file(
                    icon_file, "icons", Config.ALLOWED_IMAGE_EXTENSIONS, Config.MAX_IMAGE_SIZE_BYTES
                )
                icon_path = stored_icon.relative_path
                saved_paths.append(icon_path)

            banner_path = (request.form.get("banner_key") or "").strip()
            if not banner_path:
                banner_file = request.files.get("banner")
                if banner_file and banner_file.filename:
                    stored_banner = storage.save_file(
                        banner_file,
                        "banners",
                        Config.ALLOWED_IMAGE_EXTENSIONS,
                        Config.MAX_IMAGE_SIZE_BYTES,
                    )
                    banner_path = stored_banner.relative_path
                    saved_paths.append(banner_path)

            screenshot_paths: List[str] = [
                k.strip() for k in request.form.getlist("screenshot_keys") if k.strip()
            ]
            for shot_file in request.files.getlist("screenshots"):
                if shot_file and shot_file.filename:
                    stored_shot = storage.save_file(
                        shot_file,
                        "screenshots",
                        Config.ALLOWED_IMAGE_EXTENSIONS,
                        Config.MAX_IMAGE_SIZE_BYTES,
                    )
                    screenshot_paths.append(stored_shot.relative_path)
                    saved_paths.append(stored_shot.relative_path)

            video_type = "none"
            video_url = ""
            video_key = (request.form.get("video_key") or "").strip()
            video_file = request.files.get("video_file")
            embed_input = (request.form.get("video_embed_url") or "").strip()
            if video_key:
                video_type = "upload"
                video_url = video_key
            elif video_file and video_file.filename:
                stored_video = storage.save_file(
                    video_file,
                    "videos",
                    Config.ALLOWED_VIDEO_EXTENSIONS,
                    Config.MAX_VIDEO_SIZE_BYTES,
                )
                video_type = "upload"
                video_url = stored_video.relative_path
                saved_paths.append(video_url)
            elif embed_input:
                video_type = "embed"
                video_url = _normalize_embed_url(embed_input)

            meta.update(
                {
                    "apk_path": apk_path,
                    "apk_filename": apk_filename,
                    "file_size_bytes": apk_size,
                    "icon_path": icon_path,
                    "banner_path": banner_path,
                    "video_type": video_type,
                    "video_url": video_url,
                }
            )
            created = db_create_app(meta, screenshot_paths=screenshot_paths)
            return jsonify({"app": _serialize_app(created, storage)}), 201
        except StorageValidationError as exc:
            for p in saved_paths:
                storage.delete_file(p)
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            for p in saved_paths:
                storage.delete_file(p)
            return jsonify({"error": f"Failed to create app listing: {exc}"}), 500

    @flask_app.route("/api/admin/apps/<int:app_id>", methods=["PUT", "PATCH"])
    @admin_required
    def api_update_app(app_id: int):
        existing = get_app_by_id(app_id)
        if not existing:
            return jsonify({"error": "App not found."}), 404

        newly_saved: List[str] = []
        to_delete_after: List[str] = []
        try:
            meta = _validate_metadata(request.form)

            apk_key = (request.form.get("apk_key") or "").strip()
            apk_file = request.files.get("apk")
            if apk_key:
                if existing.get("apk_path"):
                    to_delete_after.append(existing["apk_path"])
                meta["apk_path"] = apk_key
                meta["apk_filename"] = (request.form.get("apk_filename") or "app.apk").strip()
                meta["file_size_bytes"] = int(request.form.get("apk_size_bytes") or 0)
            elif apk_file and apk_file.filename:
                stored_apk = storage.save_file(
                    apk_file, "apks", Config.ALLOWED_APK_EXTENSIONS, Config.MAX_APK_SIZE_BYTES
                )
                newly_saved.append(stored_apk.relative_path)
                if existing.get("apk_path"):
                    to_delete_after.append(existing["apk_path"])
                meta["apk_path"] = stored_apk.relative_path
                meta["apk_filename"] = stored_apk.original_name
                meta["file_size_bytes"] = stored_apk.size_bytes

            icon_key = (request.form.get("icon_key") or "").strip()
            icon_file = request.files.get("icon")
            if icon_key:
                if existing.get("icon_path"):
                    to_delete_after.append(existing["icon_path"])
                meta["icon_path"] = icon_key
            elif icon_file and icon_file.filename:
                stored_icon = storage.save_file(
                    icon_file, "icons", Config.ALLOWED_IMAGE_EXTENSIONS, Config.MAX_IMAGE_SIZE_BYTES
                )
                newly_saved.append(stored_icon.relative_path)
                if existing.get("icon_path"):
                    to_delete_after.append(existing["icon_path"])
                meta["icon_path"] = stored_icon.relative_path

            banner_key = (request.form.get("banner_key") or "").strip()
            banner_file = request.files.get("banner")
            if banner_key:
                if existing.get("banner_path"):
                    to_delete_after.append(existing["banner_path"])
                meta["banner_path"] = banner_key
            elif banner_file and banner_file.filename:
                stored_banner = storage.save_file(
                    banner_file,
                    "banners",
                    Config.ALLOWED_IMAGE_EXTENSIONS,
                    Config.MAX_IMAGE_SIZE_BYTES,
                )
                newly_saved.append(stored_banner.relative_path)
                if existing.get("banner_path"):
                    to_delete_after.append(existing["banner_path"])
                meta["banner_path"] = stored_banner.relative_path

            new_shots: List[str] = [
                k.strip() for k in request.form.getlist("screenshot_keys") if k.strip()
            ]
            for shot_file in request.files.getlist("screenshots"):
                if shot_file and shot_file.filename:
                    stored_shot = storage.save_file(
                        shot_file,
                        "screenshots",
                        Config.ALLOWED_IMAGE_EXTENSIONS,
                        Config.MAX_IMAGE_SIZE_BYTES,
                    )
                    new_shots.append(stored_shot.relative_path)
                    newly_saved.append(stored_shot.relative_path)

            remove_ids_raw = request.form.get("remove_screenshot_ids", "").strip()
            remove_ids: List[int] = []
            if remove_ids_raw:
                remove_ids = [int(x) for x in remove_ids_raw.split(",") if x.strip().isdigit()]
                for shot in existing.get("screenshots", []):
                    if shot["id"] in remove_ids:
                        to_delete_after.append(shot["image_path"])

            video_key = (request.form.get("video_key") or "").strip()
            video_file = request.files.get("video_file")
            embed_input = (request.form.get("video_embed_url") or "").strip()
            clear_video = str(request.form.get("clear_video", "")).lower() in {"1", "true", "on"}

            if video_key:
                if existing.get("video_type") == "upload" and existing.get("video_url"):
                    to_delete_after.append(existing["video_url"])
                meta["video_type"] = "upload"
                meta["video_url"] = video_key
            elif video_file and video_file.filename:
                stored_video = storage.save_file(
                    video_file,
                    "videos",
                    Config.ALLOWED_VIDEO_EXTENSIONS,
                    Config.MAX_VIDEO_SIZE_BYTES,
                )
                newly_saved.append(stored_video.relative_path)
                if existing.get("video_type") == "upload" and existing.get("video_url"):
                    to_delete_after.append(existing["video_url"])
                meta["video_type"] = "upload"
                meta["video_url"] = stored_video.relative_path
            elif clear_video:
                if existing.get("video_type") == "upload" and existing.get("video_url"):
                    to_delete_after.append(existing["video_url"])
                meta["video_type"] = "none"
                meta["video_url"] = ""
            elif embed_input:
                if existing.get("video_type") == "upload" and existing.get("video_url"):
                    to_delete_after.append(existing["video_url"])
                meta["video_type"] = "embed"
                meta["video_url"] = _normalize_embed_url(embed_input)

            updated = db_update_app(
                app_id,
                meta,
                new_screenshot_paths=new_shots,
                remove_screenshot_ids=remove_ids,
            )
            for old_path in to_delete_after:
                storage.delete_file(old_path)
            return jsonify({"app": _serialize_app(updated, storage)})
        except StorageValidationError as exc:
            for p in newly_saved:
                storage.delete_file(p)
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            for p in newly_saved:
                storage.delete_file(p)
            return jsonify({"error": f"Failed to update app listing: {exc}"}), 500

    @flask_app.route("/api/admin/apps/<int:app_id>", methods=["DELETE"])
    @admin_required
    def api_delete_app(app_id: int):
        deleted = db_delete_app(app_id)
        if not deleted:
            return jsonify({"error": "App not found."}), 404

        for path in (deleted.get("apk_path"), deleted.get("icon_path"), deleted.get("banner_path")):
            if path:
                storage.delete_file(path)
        if deleted.get("video_type") == "upload" and deleted.get("video_url"):
            storage.delete_file(deleted["video_url"])
        for shot in deleted.get("screenshots", []):
            storage.delete_file(shot["image_path"])

        return jsonify({"ok": True, "id": app_id})

    return flask_app


app = create_flask_app()

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
