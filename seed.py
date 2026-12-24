import io
import zipfile

from db import _execute, create_app, get_connection
from storage import StorageBackend


def _build_sample_apk_bytes(package_name: str, version: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "AndroidManifest.xml",
            f"<!-- Sample APK Manifest for {package_name} v{version} -->\n"
            f"<manifest package=\"{package_name}\" versionName=\"{version}\" />\n",
        )
        zf.writestr(
            "META-INF/README.txt",
            f"Sample APK package generated for Play Store testing.\n"
            f"Package: {package_name}\nVersion: {version}\n",
        )
        zf.writestr("assets/sample_payload.bin", b"PLAYSTORE_SAMPLE_APK_DATA_" * 1024)
    return buf.getvalue()


def _make_icon_svg(title: str, c1: str, c2: str, symbol: str) -> str:
    return f"""
<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{c1}"/>
      <stop offset="100%" stop-color="{c2}"/>
    </linearGradient>
  </defs>
  <rect width="256" height="256" rx="56" fill="url(#g)"/>
  <circle cx="128" cy="128" r="74" fill="rgba(255,255,255,0.16)"/>
  <text x="128" y="148" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif"
        font-size="82" font-weight="700" fill="#ffffff">{symbol}</text>
  <title>{title}</title>
</svg>
"""


def _make_banner_svg(title: str, subtitle: str, c1: str, c2: str) -> str:
    return f"""
<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="500" viewBox="0 0 1200 500">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{c1}"/>
      <stop offset="100%" stop-color="{c2}"/>
    </linearGradient>
  </defs>
  <rect width="1200" height="500" fill="url(#bg)"/>
  <circle cx="1020" cy="110" r="180" fill="rgba(255,255,255,0.08)"/>
  <circle cx="190" cy="420" r="140" fill="rgba(255,255,255,0.07)"/>
  <text x="80" y="230" font-family="Segoe UI, Arial, sans-serif" font-size="64" font-weight="800" fill="#ffffff">{title}</text>
  <text x="80" y="290" font-family="Segoe UI, Arial, sans-serif" font-size="28" fill="rgba(255,255,255,0.88)">{subtitle}</text>
</svg>
"""


def _make_screenshot_svg(title: str, label: str, c1: str, c2: str, accent: str) -> str:
    return f"""
<svg xmlns="http://www.w3.org/2000/svg" width="720" height="1280" viewBox="0 0 720 1280">
  <defs>
    <linearGradient id="sg" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{c1}"/>
      <stop offset="100%" stop-color="{c2}"/>
    </linearGradient>
  </defs>
  <rect width="720" height="1280" rx="36" fill="url(#sg)"/>
  <rect x="48" y="64" width="624" height="84" rx="20" fill="rgba(255,255,255,0.14)"/>
  <text x="84" y="118" font-family="Segoe UI, Arial, sans-serif" font-size="32" font-weight="700" fill="#ffffff">{title}</text>
  <rect x="48" y="188" width="624" height="380" rx="28" fill="rgba(255,255,255,0.12)"/>
  <circle cx="360" cy="378" r="96" fill="{accent}" opacity="0.9"/>
  <rect x="48" y="608" width="624" height="160" rx="24" fill="rgba(255,255,255,0.14)"/>
  <rect x="48" y="796" width="296" height="220" rx="24" fill="rgba(255,255,255,0.10)"/>
  <rect x="376" y="796" width="296" height="220" rx="24" fill="rgba(255,255,255,0.10)"/>
  <rect x="48" y="1060" width="624" height="120" rx="24" fill="{accent}"/>
  <text x="360" y="1132" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="34" font-weight="700" fill="#ffffff">{label}</text>
</svg>
"""


SAMPLE_APPS = [
    {
        "slug": "nebula-drift",
        "title": "Nebula Drift",
        "developer": "Starforge Interactive",
        "package_name": "com.starforge.nebuladrift",
        "category": "Games",
        "version": "2.4.1",
        "android_min": "9.0+",
        "rating": 4.8,
        "download_count": 142500,
        "featured": True,
        "short_description": "Zero-gravity arcade racer across neon asteroid belts at 120 FPS.",
        "description": (
            "Nebula Drift blends high-speed anti-gravity racing with procedural cosmic tracks. "
            "Customize your thruster rig, master plasma-boosted corners, and compete in daily "
            "ghost time trials with full controller and touch-tilt support."
        ),
        "changelog": (
            "• Added 3 new Solaris Canyon circuits\n"
            "• Improved 120Hz frame pacing on Snapdragon & Tensor devices\n"
            "• Fixed cloud ghost replay sync after race finish"
        ),
        "colors": ("#0f172a", "#4f46e5", "#38bdf8", "N"),
        "screens": ["Cosmic Circuit", "Ship Hangar", "Time Trial"],
    },
    {
        "slug": "focusflow-notes",
        "title": "FocusFlow Notes",
        "developer": "Northstar Productivity",
        "package_name": "io.northstar.focusflow",
        "category": "Productivity",
        "version": "3.1.0",
        "android_min": "8.0+",
        "rating": 4.7,
        "download_count": 89320,
        "featured": True,
        "short_description": "Offline-first Markdown notes, daily Pomodoro sprints, and smart tasks.",
        "description": (
            "FocusFlow Notes keeps your thoughts, checklists, and deep-work timers in one calm, "
            "distraction-free Android workspace. Everything is stored locally in fast encrypted "
            "Markdown with instant full-text search and home-screen widgets."
        ),
        "changelog": (
            "• Introduced Material You dynamic color themes\n"
            "• Added recurring task reminders and quick-capture tile\n"
            "• Reduced APK footprint by 18%"
        ),
        "colors": ("#064e3b", "#059669", "#34d399", "F"),
        "screens": ["Daily Focus", "Markdown Editor", "Sprint Timer"],
    },
    {
        "slug": "netpulse-toolbox",
        "title": "NetPulse Toolbox",
        "developer": "SignalCraft Labs",
        "package_name": "dev.signalcraft.netpulse",
        "category": "Tools",
        "version": "1.9.4",
        "android_min": "8.1+",
        "rating": 4.6,
        "download_count": 54110,
        "featured": False,
        "short_description": "Wi-Fi analyzer, LAN port scanner, DNS lookup, and latency monitor.",
        "description": (
            "Built for developers and network engineers on the go. Inspect Wi-Fi channel "
            "congestion, run continuous ping/traceroute diagnostics, discover mDNS devices on "
            "your local subnet, and export clean JSON or CSV reports."
        ),
        "changelog": (
            "• Added Wi-Fi 6E channel graph support\n"
            "• Improved mDNS / Bonjour service discovery speed\n"
            "• Added dark-mode exportable diagnostic logs"
        ),
        "colors": ("#1e293b", "#0284c7", "#22d3ee", "P"),
        "screens": ["Wi-Fi Spectrum", "LAN Scanner", "Latency Graph"],
    },
    {
        "slug": "beatwave-radio",
        "title": "BeatWave Radio",
        "developer": "EchoGrid Media",
        "package_name": "fm.echogrid.beatwave",
        "category": "Entertainment",
        "version": "4.0.2",
        "android_min": "8.0+",
        "rating": 4.5,
        "download_count": 118400,
        "featured": False,
        "short_description": "Curated lo-fi, synthwave, and indie internet radio with sleep timer.",
        "description": (
            "Tune into 200+ ad-free independent stations spanning lo-fi beats, synthwave, "
            "ambient focus, and live DJ sets. Features gapless Opus streaming, Android Auto "
            "support, and a gentle fade-out sleep timer."
        ),
        "changelog": (
            "• Added Android Auto browse tree and voice search\n"
            "• New 10-band equalizer presets\n"
            "• Smoother artwork transitions on lock screen"
        ),
        "colors": ("#4c1d95", "#db2777", "#f472b6", "B"),
        "screens": ["Live Stations", "Now Playing", "EQ & Timer"],
    },
]


def seed_if_empty(storage: StorageBackend) -> None:
    with get_connection() as conn:
        count = _execute(conn, "SELECT COUNT(*) FROM apps").fetchone()[0]
        if int(count) > 0:
            return

    for item in SAMPLE_APPS:
        slug = item["slug"]
        c1, c2, accent, symbol = item["colors"]

        icon_rel = storage.save_bytes(
            _make_icon_svg(item["title"], c1, c2, symbol).strip().encode("utf-8"),
            "icons",
            f"{slug}.svg",
            "image/svg+xml",
        )

        banner_rel = storage.save_bytes(
            _make_banner_svg(item["title"], item["short_description"], c1, c2).strip().encode("utf-8"),
            "banners",
            f"{slug}_banner.svg",
            "image/svg+xml",
        )

        screenshot_rels = []
        for idx, label in enumerate(item["screens"], start=1):
            shot_rel = storage.save_bytes(
                _make_screenshot_svg(item["title"], label, c1, c2, accent).strip().encode("utf-8"),
                "screenshots",
                f"{slug}_{idx}.svg",
                "image/svg+xml",
            )
            screenshot_rels.append(shot_rel)

        apk_filename = f"{slug}-v{item['version']}.apk"
        apk_bytes = _build_sample_apk_bytes(item["package_name"], item["version"])
        apk_rel = storage.save_bytes(
            apk_bytes,
            "apks",
            apk_filename,
            "application/vnd.android.package-archive",
        )
        apk_size = len(apk_bytes)

        create_app(
            {
                "title": item["title"],
                "developer": item["developer"],
                "package_name": item["package_name"],
                "category": item["category"],
                "version": item["version"],
                "android_min": item["android_min"],
                "file_size_bytes": apk_size,
                "rating": item["rating"],
                "download_count": item["download_count"],
                "featured": item["featured"],
                "short_description": item["short_description"],
                "description": item["description"],
                "changelog": item["changelog"],
                "icon_path": icon_rel,
                "banner_path": banner_rel,
                "apk_path": apk_rel,
                "apk_filename": apk_filename,
                "video_url": "",
                "video_type": "none",
            },
            screenshot_paths=screenshot_rels,
        )
