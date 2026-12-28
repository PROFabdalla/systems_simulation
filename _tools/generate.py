"""ينشئ _tools/simulators.js نسخة ثابتة من قائمة المحاكيات.

استخدمه عند فتح index.html مباشرة من القرص بدون تشغيل الخادم.
"""

import json
from pathlib import Path

from server import scan

TOOLS = Path(__file__).resolve().parent
OUTPUT = TOOLS / "simulators.js"

data = scan()
content = (
    "/* ملف مولّد تلقائياً من مجلدات systems - لا تعدّله يدوياً */\n"
    "window.SIMULATOR_DATA = "
    + json.dumps(data, ensure_ascii=False, indent=2)
    + ";\n"
)
OUTPUT.write_text(content, encoding="utf-8")

print(f"تم تحديث simulators.js: {len(data['items'])} محاكٍ في {len(data['categories'])} فئة.")
