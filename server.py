"""🎄 Archa Mini App: veb-server + bot bitta dasturda. Ishga tushirish: python server.py"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import bot

BASE = os.path.dirname(os.path.abspath(__file__))
STORIES = os.path.join(BASE, "stories")
GOAL = 3  # "Yana N ta do'stga yuborish"
THEMES = 4
REGIONS = ["Toshkent sh.", "Toshkent vil.", "Andijon", "Buxoro", "Farg'ona", "Jizzax",
           "Xorazm", "Namangan", "Navoiy", "Qashqadaryo", "Qoraqalpog'iston",
           "Samarqand", "Sirdaryo", "Surxondaryo", "Boshqa davlat"]


def setting(key, default=""):
    if os.environ.get(key):
        return os.environ[key]
    path = os.path.join(BASE, "config.txt")
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip() or default
    return default


class Fail(Exception):
    pass


class App(bot.Bot):
    def __init__(self, token, admins, db_path, url="", channel=""):
        super().__init__(token, admins, db_path)
        self.db.close()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles(
                user INTEGER PRIMARY KEY, photo TEXT DEFAULT '', region TEXT DEFAULT '',
                theme INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS letters(
                id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, sender INTEGER,
                text TEXT, created REAL, seen INTEGER DEFAULT 0);
        """)
        self.url, self.channel = url.rstrip("/"), channel.lstrip("@")
        self.lock = threading.RLock()

    # ---------- Bot xabarlari ----------
    def app_button(self, text, code=""):
        url = self.url + "/" + (f"?code={code}" if code else "")
        return bot.keyboard([[{"text": text, "web_app": {"url": url}}]])

    def menu(self, chat):
        self.send(chat, "🎄 <b>Archa</b>\n\nArchangizni bezang va do'stlaringizga yuboring!",
                  self.app_button("🎄 Archani ochish"))

    def open_tree(self, user, code):
        tree = self.get_tree(code)
        if not tree:
            return self.menu(user)
        self.send(user, f"🎄 <b>{self.name(tree[0])}</b>ning archasi sizni kutyapti!",
                  self.app_button("🎄 Archaga chiqish", code))

    def start_creating(self, user):
        self.menu(user)

    def results(self, user):
        self.menu(user)

    def handle(self, update):
        with self.lock:
            super().handle(update)

    # ---------- Kirishni tekshirish ----------
    def check(self, init_data):
        data = dict(urllib.parse.parse_qsl(init_data or "", keep_blank_values=True))
        got = data.pop("hash", "")
        line = "\n".join(f"{k}={data[k]}" for k in sorted(data))
        key = hmac.new(b"WebAppData", self.token.encode(), hashlib.sha256).digest()
        good = hmac.new(key, line.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good.encode(), got.encode()):
            raise Fail("Mini appni Telegram ichidan oching.")
        if time.time() - int(data.get("auth_date", 0)) > 2 * 86400:
            raise Fail("Sessiya eskirdi, mini appni qayta oching.")
        return json.loads(data["user"])

    # ---------- Yordamchilar ----------
    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def my_code(self, user):
        row = self.one("SELECT code FROM trees WHERE owner=? ORDER BY rowid DESC LIMIT 1", user)
        return row[0] if row else ""

    def plain_name(self, user):
        row = self.one("SELECT name FROM users WHERE id=?", user)
        return row[0] if row else "Do'st"

    def regions(self):
        counts = dict.fromkeys(REGIONS, 0)
        for region, n in self.db.execute("""
                SELECT p.region,
                  SUM((SELECT COUNT(*) FROM trees t WHERE t.owner=p.user) +
                      (SELECT COUNT(*) FROM plays y WHERE y.user=p.user AND y.pos>0))
                FROM profiles p WHERE p.region!='' GROUP BY p.region"""):
            counts[region] = n
        return sorted(counts.items(), key=lambda x: -x[1])

    # ---------- Holat ----------
    def state(self, user, code):
        mine = self.my_code(user)
        if not self.get_tree(code):
            code = mine
        tree = self.get_tree(code)
        owner = tree[0] if tree else user
        items = tree[1] if tree else []
        draft = self.get_state(user)
        drafting = owner == user and draft and draft.get("mode") == "create"
        profile = self.one("SELECT theme FROM profiles WHERE user=?", owner)
        out = {
            "owner": self.plain_name(owner), "mine": owner == user, "code": code,
            "theme": profile[0] if profile else 0,
            "total": len(items), "decorated": len(items), "players": [], "question": None,
            "play": None, "draft": False, "hasTree": bool(mine),
            "isAdmin": user in self.admins, "channel": self.channel,
            "link": self.link(code) if code else "", "friendsLeft": GOAL,
            "unread": self.one("SELECT COUNT(*) FROM letters WHERE owner=? AND seen=0", user)[0],
            "region": self.one("SELECT region FROM profiles WHERE user=?", user)[0],
            "regions": self.regions(),
        }
        if drafting:
            pos, item = draft["pos"], draft["items"][draft["pos"]]
            out.update(draft=True, total=len(draft["items"]), decorated=pos,
                       question={"key": draft["key"], "pos": pos, "text": item["q"],
                                 "options": item["options"]})
            return out
        for uid, pos, score, photo in self.db.execute("""
                SELECT y.user, y.pos, y.score, p.photo FROM plays y
                LEFT JOIN profiles p ON p.user=y.user
                WHERE y.code=? ORDER BY y.score DESC LIMIT 60""", (code,)).fetchall():
            out["players"].append({"name": self.plain_name(uid), "photo": photo or "",
                                   "score": score, "done": pos >= len(items), "me": uid == user})
        done = self.one("SELECT COUNT(*) FROM plays WHERE code=? AND pos>=?", code, len(items))[0]
        out["friendsLeft"] = max(0, GOAL - done)
        if tree and owner != user:
            row = self.one("SELECT pos, score FROM plays WHERE code=? AND user=?", code, user)
            if row:
                pos, score = row
                out["play"] = {"pos": pos, "score": score}
                if pos < len(items):
                    out["question"] = {"pos": pos, "text": items[pos]["q"],
                                       "options": items[pos]["options"]}
        return out

    def new_round(self, user):
        used = set()
        for (items,) in self.db.execute("SELECT items FROM trees WHERE owner=?", (user,)):
            used.update(i["q"] for i in json.loads(items))
        rows = self.db.execute("SELECT text, options FROM questions ORDER BY RANDOM()").fetchall()
        if not rows:
            raise Fail("Hozircha savol yo'q.")
        rows.sort(key=lambda r: r[0] in used)  # avval ishlatilmagan savollar
        items = [{"q": q, "options": json.loads(o)} for q, o in rows[:bot.MAX_QUESTIONS]]
        self.set_state(user, {"mode": "create", "key": secrets.token_hex(3),
                              "items": items, "pos": 0})

    def draft_answer(self, user, key, pos, choice):
        s = self.get_state(user)
        if not s or s.get("mode") != "create" or s["key"] != key or s["pos"] != pos:
            return
        if not 0 <= choice < len(s["items"][pos]["options"]):
            raise Fail("Noto'g'ri variant.")
        s["items"][pos]["correct"] = choice
        s["pos"] += 1
        if s["pos"] < len(s["items"]):
            return self.set_state(user, s)
        self.db.execute("INSERT INTO trees VALUES(?, ?, ?, ?)",
                        (secrets.token_urlsafe(6), user,
                         json.dumps(s["items"], ensure_ascii=False), time.time()))
        self.set_state(user, None)

    def story(self, user, data):
        raw = base64.b64decode(data.split(",", 1)[-1])
        if not raw.startswith(b"\xff\xd8") or len(raw) > 2_000_000:
            raise Fail("Rasm yaroqsiz.")
        os.makedirs(STORIES, exist_ok=True)
        name = hmac.new(self.token.encode(), str(user).encode(), hashlib.sha256).hexdigest()[:24]
        with open(os.path.join(STORIES, name + ".jpg"), "wb") as f:
            f.write(raw)
        return f"{self.url}/s/{name}.jpg?v={int(time.time())}"

    def call(self, action, body):
        person = self.check(body.get("initData"))
        user, notify, extra = person["id"], None, {}
        code = str(body.get("code") or "")
        with self.lock, self.db:
            self.remember(person)
            self.db.execute("INSERT OR IGNORE INTO profiles(user) VALUES(?)", (user,))
            photo = str(person.get("photo_url") or "")
            if photo.startswith("https://"):
                self.db.execute("UPDATE profiles SET photo=? WHERE user=?", (photo, user))
            if action == "new":
                self.new_round(user)
                code = ""
            elif action == "draft":
                self.draft_answer(user, body["key"], int(body["pos"]), int(body["choice"]))
                code = ""
            elif action in ("join", "play"):
                tree = self.get_tree(code)
                if not tree or tree[0] == user:
                    raise Fail("Archa topilmadi.")
                owner, items = tree
                self.db.execute("INSERT OR IGNORE INTO plays(code, user) VALUES(?, ?)", (code, user))
                pos, score = self.one(
                    "SELECT pos, score FROM plays WHERE code=? AND user=?", code, user)
                if action == "play" and pos == int(body["pos"]) and pos < len(items):
                    right = items[pos]["correct"] == int(body["choice"])
                    score += right
                    self.db.execute("UPDATE plays SET pos=?, score=? WHERE code=? AND user=?",
                                    (pos + 1, score, code, user))
                    extra["right"] = right
                    if pos + 1 == len(items):
                        notify = (owner, f"🔔 <b>{self.name(user)}</b> archangizda o'ynadi: "
                                         f"{score}/{len(items)}")
            elif action == "theme":
                self.db.execute("UPDATE profiles SET theme=? WHERE user=?",
                                (int(body["theme"]) % THEMES, user))
            elif action == "region":
                if body.get("region") not in REGIONS:
                    raise Fail("Hudud topilmadi.")
                self.db.execute("UPDATE profiles SET region=? WHERE user=?", (body["region"], user))
            elif action == "letter":
                tree = self.get_tree(code)
                text = str(body.get("text", "")).strip()[:500]
                if not tree or tree[0] == user or not text:
                    raise Fail("Maktub yuborilmadi.")
                if self.one("SELECT COUNT(*) FROM letters WHERE owner=? AND sender=? AND created>?",
                            tree[0], user, time.time() - 86400)[0] >= 5:
                    raise Fail("Bir kunda 5 tagacha maktub yuborish mumkin.")
                self.db.execute("INSERT INTO letters(owner, sender, text, created) VALUES(?,?,?,?)",
                                (tree[0], user, text, time.time()))
                notify = (tree[0], "💌 Sizga yangi maktub keldi!")
            elif action == "letters":
                extra["letters"] = [
                    {"from": self.plain_name(s), "text": t} for s, t in self.db.execute(
                        "SELECT sender, text FROM letters WHERE owner=? ORDER BY id DESC LIMIT 50",
                        (user,)).fetchall()]
                self.db.execute("UPDATE letters SET seen=1 WHERE owner=?", (user,))
            elif action == "story":
                extra["url"] = self.story(user, str(body.get("image", "")))
            elif action.startswith("q_"):
                if user not in self.admins:
                    raise Fail("Faqat admin uchun.")
                if action == "q_add":
                    text = str(body.get("text", "")).strip()
                    options = [str(o).strip() for o in body.get("options", []) if str(o).strip()]
                    if not (0 < len(text) <= 200 and 2 <= len(options) <= 8
                            and all(len(o) <= 60 for o in options)):
                        raise Fail("Savol va 2–8 ta variant kiriting.")
                    self.add_question(text, options)
                elif action == "q_del":
                    self.db.execute("DELETE FROM questions WHERE id=?", (int(body["id"]),))
                extra["questions"] = [
                    {"id": i, "text": q, "options": json.loads(o)} for i, q, o in
                    self.db.execute("SELECT id, text, options FROM questions ORDER BY id DESC")]
            elif action != "state":
                raise Fail("Noma'lum buyruq.")
            out = self.state(user, code)
        if notify:
            try:
                self.send(*notify)
            except Exception as error:
                print("Xabar yuborilmadi:", error)
        return {**out, **extra}


def make_server(app, port):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, kind, data):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split("?")[0]
            story = re.fullmatch(r"/s/([0-9a-f]{24}\.jpg)", path)
            if path == "/":
                file, kind = os.path.join(BASE, "index.html"), "text/html; charset=utf-8"
            elif story:
                file, kind = os.path.join(STORIES, story[1]), "image/jpeg"
            else:
                return self.reply(404, "text/plain", b"404")
            if not os.path.exists(file):
                return self.reply(404, "text/plain", b"404")
            with open(file, "rb") as f:
                self.reply(200, kind, f.read())

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 3_000_000:
                    raise Fail("So'rov juda katta.")
                body = json.loads(self.rfile.read(size))
                status, out = 200, app.call(self.path.removeprefix("/api/"), body)
            except Fail as error:
                status, out = 400, {"error": str(error)}
            except Exception as error:
                print("Xato:", repr(error))
                status, out = 500, {"error": "Serverda xato."}
            self.reply(status, "application/json", json.dumps(out, ensure_ascii=False).encode())

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


if __name__ == "__main__":
    token, url = setting("BOT_TOKEN"), setting("WEBAPP_URL")
    admins = {int(x) for x in setting("ADMIN_ID").replace(" ", "").split(",") if x.isdigit()}
    if ":" not in token or not url.startswith("https://"):
        raise SystemExit("config.txt faylida BOT_TOKEN va WEBAPP_URL (https://...) ni yozing.")
    app = App(token, admins, os.path.join(BASE, "archa.db"), url, setting("CHANNEL"))
    server = make_server(app, int(setting("PORT", "8080")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.run()
