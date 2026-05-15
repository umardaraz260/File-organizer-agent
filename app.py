"""
╔══════════════════════════════════════════════════════════════╗
║           File Organizer Agent  —  Flask Backend             ║
║                                                              ║
║  Run:                                                        ║
║    pip install flask flask-cors                              ║
║    python app.py                                             ║
║                                                              ║
║  Server starts at:  http://localhost:5000                    ║
╚══════════════════════════════════════════════════════════════╝
"""

import os
import shutil
import logging
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS


# ─────────────────────────────────────────────────────────────
#  FLASK APP SETUP
# ─────────────────────────────────────────────────────────────

app = Flask(__name__)
CORS(app)  # Allow frontend browser requests (cross-origin)

# Console logging — see every request in terminal
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
#  CATEGORY → FILE EXTENSIONS MAP
#
#  Category names MUST match frontend CAT keys exactly:
#  Images, Videos, PDFs, Documents, Music, Archives, Code, Others
# ─────────────────────────────────────────────────────────────

CATEGORIES: dict[str, list[str]] = {

    "Images": [
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp",
        ".svg", ".tiff", ".tif", ".ico", ".heic", ".heif",
        ".raw", ".cr2", ".nef", ".arw", ".dng",
    ],

    "Videos": [
        ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv",
        ".webm", ".m4v", ".mpeg", ".mpg", ".3gp", ".3g2",
        ".ts", ".vob", ".rm", ".rmvb",
    ],

    "PDFs": [
        ".pdf",
    ],

    "Documents": [
        ".doc", ".docx", ".odt", ".rtf", ".txt", ".md",
        ".xls", ".xlsx", ".ods", ".csv", ".tsv",
        ".ppt", ".pptx", ".odp", ".key", ".numbers", ".pages",
        ".epub", ".mobi", ".azw", ".djvu",
    ],

    "Music": [
        ".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma",
        ".m4a", ".aiff", ".aif", ".opus", ".ape", ".alac",
    ],

    "Archives": [
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2",
        ".xz", ".iso", ".dmg", ".pkg", ".deb", ".rpm",
        ".tar.gz", ".tar.bz2", ".tar.xz",
    ],

    "Code": [
        ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".htm",
        ".css", ".scss", ".sass", ".less",
        ".java", ".kt", ".swift", ".c", ".cpp", ".h", ".hpp",
        ".cs", ".go", ".rs", ".rb", ".php", ".lua", ".r",
        ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd",
        ".json", ".xml", ".yaml", ".yml", ".toml", ".ini",
        ".env", ".sql", ".graphql", ".proto",
    ],

    "Others": [],  # catch-all — do not add extensions here
}

# Build flat lookup dict for O(1) extension → category mapping
# e.g.  { ".jpg": "Images",  ".mp4": "Videos", ... }
_EXT_LOOKUP: dict[str, str] = {}
for _cat, _exts in CATEGORIES.items():
    if _cat == "Others":
        continue
    for _ext in _exts:
        _EXT_LOOKUP[_ext] = _cat


# ─────────────────────────────────────────────────────────────
#  HELPER FUNCTIONS
# ─────────────────────────────────────────────────────────────

def get_category(filename: str) -> str:
    """
    Return the category for a filename based on its extension.

    Handles compound extensions like .tar.gz first,
    then falls back to standard single-extension lookup.
    Unknown extensions → "Others".
    """
    lower = filename.lower()

    # Check compound extensions first
    for compound in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if lower.endswith(compound):
            return _EXT_LOOKUP.get(compound, "Others")

    # Standard single extension  e.g. ".jpg"
    ext = os.path.splitext(filename)[1].lower()
    return _EXT_LOOKUP.get(ext, "Others")


def resolve_collision(target_path: str) -> str:
    """
    If a file already exists at target_path, append a number suffix.
    photo.jpg → photo_1.jpg → photo_2.jpg → ...
    Returns a safe, non-colliding path.
    """
    if not os.path.exists(target_path):
        return target_path

    base, ext = os.path.splitext(target_path)
    counter = 1
    while True:
        candidate = f"{base}_{counter}{ext}"
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def validate_folder(folder_path: str) -> tuple[bool, str]:
    """
    Check that folder_path is non-empty, exists, and is a directory.
    Returns (True, "") on success or (False, error_message) on failure.
    """
    if not folder_path:
        return False, "No folder path was provided."

    if not os.path.exists(folder_path):
        return False, f"This path does not exist: {folder_path}"

    if not os.path.isdir(folder_path):
        return False, f"This path is a file, not a folder: {folder_path}"

    return True, ""


def scan_files(folder_path: str) -> list[str]:
    """
    Return filenames at the top level of folder_path.
    Subfolders are intentionally skipped.
    """
    try:
        entries = os.listdir(folder_path)
    except PermissionError:
        return []

    return [
        entry for entry in entries
        if os.path.isfile(os.path.join(folder_path, entry))
    ]


def error_json(message: str, status: int = 400):
    """Return a JSON error response the frontend can display."""
    log.warning("Error %d — %s", status, message)
    return jsonify({"success": False, "message": message}), status


# ─────────────────────────────────────────────────────────────
#  ROUTE 1  GET /health
#
#  Frontend uses this to show the green/red server pill.
#  Response: { "status": "ok", "message": "..." }
# ─────────────────────────────────────────────────────────────

@app.route("/health", methods=["GET"])
def health():
    log.info("Health check")
    return jsonify({
        "status":    "ok",
        "message":   "File Organizer Agent is running.",
        "timestamp": datetime.now().isoformat(),
        "version":   "2.0.0",
    })


# ─────────────────────────────────────────────────────────────
#  ROUTE 2  POST /preview
#
#  Scans folder and returns what WOULD be moved — no files touched.
#
#  Request:  { "folder_path": "/path/to/folder" }
#
#  Response:
#  {
#    "success": true,
#    "message": "Found 12 file(s) ready to organize.",
#    "preview": [
#      { "file": "photo.jpg", "category": "Images", "destination": "/path/Images/photo.jpg" },
#      ...
#    ],
#    "total": 12
#  }
# ─────────────────────────────────────────────────────────────

@app.route("/preview", methods=["POST"])
def preview():
    # Parse request body
    body = request.get_json(silent=True)
    if not body or "folder_path" not in body:
        return error_json("Request must contain 'folder_path'.")

    folder_path = str(body["folder_path"]).strip()

    # Validate folder
    valid, err = validate_folder(folder_path)
    if not valid:
        return error_json(err)

    log.info("Preview → %s", folder_path)

    # Scan files and build preview list
    preview_list = []
    for filename in scan_files(folder_path):
        category    = get_category(filename)
        destination = os.path.join(folder_path, category, filename)
        preview_list.append({
            "file":        filename,      # shown as file name in UI
            "category":    category,      # used for color pill + filter tabs
            "destination": destination,   # shown on hover tooltip
        })

    # Sort by category then name for a cleaner display
    preview_list.sort(key=lambda x: (x["category"], x["file"].lower()))
    total = len(preview_list)

    log.info("Preview found %d file(s)", total)

    return jsonify({
        "success": True,
        "message": (
            f"Found {total} file(s) ready to organize."
            if total > 0
            else "No files found in the top level of this folder."
        ),
        "preview": preview_list,   # data.preview  → file list
        "total":   total,          # data.total    → badge "12 files"
    })


# ─────────────────────────────────────────────────────────────
#  ROUTE 3  POST /organize
#
#  Scans folder, creates subfolders, and moves all files.
#
#  Request:  { "folder_path": "/path/to/folder" }
#
#  Response:
#  {
#    "success":     true,
#    "message":     "Successfully organized 12 file(s).",
#    "moved_files": [
#      { "file": "photo.jpg", "from": "/path/photo.jpg",
#        "to": "/path/Images/photo.jpg", "category": "Images" },
#      ...
#    ],
#    "skipped": [
#      { "file": "locked.pdf", "reason": "Permission denied." }
#    ],
#    "stats":       { "Images": 5, "Documents": 4, "Others": 3 },
#    "total_moved": 12
#  }
# ─────────────────────────────────────────────────────────────

@app.route("/organize", methods=["POST"])
def organize():
    # Parse request body
    body = request.get_json(silent=True)
    if not body or "folder_path" not in body:
        return error_json("Request must contain 'folder_path'.")

    folder_path = str(body["folder_path"]).strip()

    # Validate folder
    valid, err = validate_folder(folder_path)
    if not valid:
        return error_json(err)

    log.info("Organize → %s", folder_path)

    # Scan top-level files
    filenames = scan_files(folder_path)

    # Edge case: nothing to organize
    if not filenames:
        return jsonify({
            "success":     True,
            "message":     "No files found in the top level of this folder.",
            "moved_files": [],
            "skipped":     [],
            "stats":       {},
            "total_moved": 0,
        })

    moved_files: list[dict] = []
    skipped:     list[dict] = []
    stats:       dict       = {}

    for filename in filenames:
        original_path = os.path.join(folder_path, filename)
        category      = get_category(filename)
        target_dir    = os.path.join(folder_path, category)

        try:
            # Create category folder if needed
            os.makedirs(target_dir, exist_ok=True)

            # Handle name collisions safely
            final_path = resolve_collision(os.path.join(target_dir, filename))

            # Move the file
            shutil.move(original_path, final_path)

            # Record result — field names match frontend exactly
            moved_files.append({
                "file":     filename,       # f.file     → shown as file name
                "from":     original_path,  # f.from     → original location
                "to":       final_path,     # f.to       → hover tooltip
                "category": category,       # f.category → pill + filter tab
            })

            stats[category] = stats.get(category, 0) + 1
            log.info("  ✓  %-30s → %s", filename, category)

        except PermissionError:
            skipped.append({
                "file":   filename,
                "reason": "Permission denied — file may be locked or read-only.",
            })
            log.warning("  ✗  %s (permission denied)", filename)

        except FileNotFoundError:
            skipped.append({
                "file":   filename,
                "reason": "File not found — may have been moved or deleted.",
            })
            log.warning("  ✗  %s (file not found)", filename)

        except OSError as exc:
            skipped.append({"file": filename, "reason": str(exc)})
            log.warning("  ✗  %s (%s)", filename, exc)

    # Build summary message
    total_moved = len(moved_files)
    total_skip  = len(skipped)

    if total_moved > 0 and total_skip == 0:
        message = f"Successfully organized {total_moved} file(s)."
    elif total_moved > 0 and total_skip > 0:
        message = f"Organized {total_moved} file(s). {total_skip} file(s) could not be moved."
    else:
        message = "No files could be organized. See the skipped list for details."

    log.info("Done — moved: %d  skipped: %d", total_moved, total_skip)

    return jsonify({
        "success":     True,
        "message":     message,        # shown in success alert
        "moved_files": moved_files,    # data.moved_files → results list
        "skipped":     skipped,        # data.skipped     → skip card
        "stats":       stats,          # data.stats       → stat boxes
        "total_moved": total_moved,    # data.total_moved → badge + alert
    })


# ─────────────────────────────────────────────────────────────
#  ROUTE 4  GET /extensions
#
#  Returns the full category → extensions map.
#  Useful for debugging or inspecting supported types.
# ─────────────────────────────────────────────────────────────

@app.route("/extensions", methods=["GET"])
def extensions():
    return jsonify({"success": True, "categories": CATEGORIES})


# ─────────────────────────────────────────────────────────────
#  GLOBAL ERROR HANDLERS
#  Always return JSON (never HTML error pages) so the frontend
#  can properly display error messages.
# ─────────────────────────────────────────────────────────────

@app.errorhandler(404)
def not_found(_):
    return jsonify({"success": False, "message": "Endpoint not found."}), 404

@app.errorhandler(405)
def method_not_allowed(_):
    return jsonify({"success": False, "message": "HTTP method not allowed."}), 405

@app.errorhandler(500)
def internal_error(exc):
    log.error("Internal error: %s", exc)
    return jsonify({"success": False, "message": "An internal server error occurred."}), 500


# ─────────────────────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print()
    print("  ┌──────────────────────────────────────────────┐")
    print("  │         File Organizer Agent  v2.0           │")
    print("  │                                              │")
    print("  │   Backend  →  http://localhost:5000          │")
    print("  │   Health   →  http://localhost:5000/health   │")
    print("  └──────────────────────────────────────────────┘")
    print()
    app.run(host="0.0.0.0", port=5000, debug=True)