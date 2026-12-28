"""خادم محلي صغير لصفحة محاكي العلوم.

يقرأ مجلدات الفئات في كل طلب، فيظهر أي ملف جديد أو منقول مباشرة بعد تحديث الصفحة.
يوفّر أيضاً إضافة الفئات وحذفها وإعادة ترتيبها ونقل المحاكي بين الفئات.
"""

import http.server
import json
import re
import shutil
import socketserver
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "_tools"
SYSTEMS = ROOT / "systems"
ORDER_FILE = SYSTEMS / "_order.json"
PORT = 8123

DEFAULT_CATEGORIES = ["علوم", "فيزياء", "احياء", "جيولوجيا"]


def safe_name(name):
    if not isinstance(name, str):
        return ""
    name = name.strip()
    if not name or name in (".", ".."):
        return ""
    if "/" in name or "\\" in name or ".." in name:
        return ""
    return name


def read_order():
    try:
        data = json.loads(ORDER_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("order"), list):
            return [safe_name(x) for x in data["order"] if safe_name(x)]
    except (OSError, ValueError):
        pass
    return []


def write_order(order):
    ORDER_FILE.write_text(
        json.dumps({"order": order}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def category_names():
    folders = {p.name for p in SYSTEMS.iterdir() if p.is_dir()} if SYSTEMS.exists() else set()
    cats = [c for c in read_order() if c in folders]
    for name in DEFAULT_CATEGORIES:
        if name in folders and name not in cats:
            cats.append(name)
    for name in sorted(folders):
        if name not in cats:
            cats.append(name)
    return cats


def pretty_name(path):
    return path.stem.replace("-", " ").replace("_", " ")


def read_title(path):
    try:
        head = path.read_text(encoding="utf-8", errors="ignore")[:20000]
        match = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
        if match:
            title = re.sub(r"\s+", " ", match.group(1)).strip()
            if title:
                return title
    except OSError:
        pass
    return pretty_name(path)


def scan():
    items = []
    for folder in [SYSTEMS / name for name in category_names()]:
        files = sorted(folder.glob("*.html")) + sorted(folder.glob("*.htm"))
        for file in files:
            try:
                modified = int(file.stat().st_mtime * 1000)
            except OSError:
                modified = 0
            items.append({
                "title": read_title(file),
                "file": file.relative_to(ROOT).as_posix(),
                "category": folder.name,
                "name": file.stem,
                "modified": modified,
            })
    return {"categories": category_names(), "items": items, "order": read_order()}


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def reply(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def payload(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/api/simulators", "/api/simulators.json"):
            self.reply(scan())
            return
        if path in ("/", "/index.html"):
            index_file = TOOLS / "index.html"
            if index_file.is_file():
                body = index_file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        super().do_GET()

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        data = self.payload()

        if path == "/api/move":
            rel = data.get("file", "")
            target_cat = safe_name(data.get("category", ""))
            if not target_cat:
                self.reply({"ok": False, "error": "فئة غير صالحة"}, 400)
                return
            try:
                source = (ROOT / rel).resolve()
            except OSError:
                source = None
            systems_dir = SYSTEMS.resolve()
            if not source or source.parent.parent != systems_dir or not source.is_file():
                self.reply({"ok": False, "error": "ملف غير صالح"}, 400)
                return
            if source.suffix.lower() not in (".html", ".htm"):
                self.reply({"ok": False, "error": "الملف ليس صفحة HTML"}, 400)
                return
            target_dir = SYSTEMS / target_cat
            if not target_dir.is_dir():
                self.reply({"ok": False, "error": "الفئة غير موجودة"}, 404)
                return
            target = target_dir / source.name
            if target.exists():
                self.reply({"ok": False, "error": "يوجد ملف بالاسم نفسه في الفئة الهدف"}, 409)
                return
            try:
                source.rename(target)
            except OSError as exc:
                self.reply({"ok": False, "error": str(exc)}, 500)
                return
            self.reply({"ok": True, "data": scan()})
            return

        if path in ("/api/category/add", "/api/category/create"):
            name = safe_name(data.get("name", ""))
            if not name:
                self.reply({"ok": False, "error": "اسم الفئة غير صالح"}, 400)
                return
            folder = SYSTEMS / name
            if folder.exists():
                self.reply({"ok": False, "error": "الفئة موجودة بالفعل"}, 409)
                return
            try:
                folder.mkdir(parents=True)
            except OSError as exc:
                self.reply({"ok": False, "error": str(exc)}, 500)
                return
            self.reply({"ok": True, "data": scan()})
            return

        if path in ("/api/category/delete", "/api/category/remove"):
            name = safe_name(data.get("name", ""))
            folder = (SYSTEMS / name).resolve() if name else None
            if not folder or folder.parent != SYSTEMS.resolve() or not folder.is_dir():
                self.reply({"ok": False, "error": "الفئة غير موجودة"}, 404)
                return
            try:
                shutil.rmtree(folder)
            except OSError as exc:
                self.reply({"ok": False, "error": str(exc)}, 500)
                return
            write_order([c for c in read_order() if c != name])
            self.reply({"ok": True, "data": scan()})
            return

        if path in ("/api/category/order", "/api/categories/reorder"):
            cats = category_names()
            incoming = data.get("order", [])
            order = []
            if isinstance(incoming, list):
                for name in incoming:
                    name = safe_name(name)
                    if name in cats and name not in order:
                        order.append(name)
            for name in cats:
                if name not in order:
                    order.append(name)
            write_order(order)
            self.reply({"ok": True, "data": scan()})
            return

        self.reply({"ok": False, "error": "مسار غير معروف"}, 404)

    def log_message(self, fmt, *args):
        return


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    url = f"http://localhost:{PORT}/"
    print("=== محاكي العلوم ===")
    print("الصفحة: " + url)
    print("أضف أو انقل ملف HTML داخل مجلدات systems ثم حدّث الصفحة.")
    print("لإيقاف الخادم اضغط Ctrl+C")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    with Server(("127.0.0.1", PORT), Handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nتم إيقاف الخادم.")
