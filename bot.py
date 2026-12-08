"""🎄 Archa bot. Faqat Python 3.8+ kerak, hech narsa o'rnatish shart emas."""
import html
import json
import os
import secrets
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
MAX_QUESTIONS = 10  # bitta archadagi savollar (qavatlar) soni
ORNAMENTS = ["🔴", "🔵", "🟡", "🎁", "🔔", "🍬", "🟣", "🍊", "❄️", "🎀"]

DEFAULT_QUESTIONS = [
    ("Eng yaxshi ko'rgan fasl?", ["Bahor", "Yoz", "Kuz", "Qish"]),
    ("Sevimli taom?", ["Osh", "Manti", "Lag'mon", "Shashlik"]),
    ("Sevimli rang?", ["Qizil", "Ko'k", "Qora", "Oq"]),
    ("Bo'sh vaqtda nima qiladi?", ["Uxlaydi", "Telefon o'ynaydi", "Sport", "Kitob o'qiydi"]),
    ("Qaysi ichimlikni tanlaydi?", ["Choy", "Kofe", "Sharbat", "Gazli ichimlik"]),
]


def load_config():
    cfg = {}
    path = os.path.join(BASE, "config.txt")
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    cfg[key.strip()] = value.strip()
    token = os.environ.get("BOT_TOKEN") or cfg.get("BOT_TOKEN", "")
    admins = os.environ.get("ADMIN_ID") or cfg.get("ADMIN_ID", "")
    return token, {int(x) for x in admins.replace(" ", "").split(",") if x.isdigit()}


def esc(text):
    return html.escape(str(text))


def button(text, data):
    return {"text": text, "callback_data": data}


def keyboard(rows):
    return {"inline_keyboard": rows}


def draw_tree(total, decorated=0, climber=None):
    """total qavatli archa. Qavatlar pastdan 1 dan sanaladi."""
    lines = ["\u3000" * 4 + "⭐"]
    for row in range(total):  # 0 = eng yuqori qavat
        floor = total - row
        half = 1 + (row * 3) // max(total - 1, 1)
        cells = ["🟩"] * (half * 2 + 1)
        if floor <= decorated:
            cells[(floor * 3) % len(cells)] = ORNAMENTS[(floor - 1) % len(ORNAMENTS)]
        line = "\u3000" * (4 - half) + "".join(cells)
        if climber == floor:
            line += "🧗"
        lines.append(line)
    lines.append("\u3000" * 3 + "🟫🟫🟫" + ("  🧍" if climber == 0 else ""))
    return "\n".join(lines)


class Bot:
    def __init__(self, token, admins, db_path):
        self.token = token
        self.admins = admins
        self.username = ""
        self.db = sqlite3.connect(db_path)
        new = not self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='questions'").fetchone()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE IF NOT EXISTS questions(
                id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, options TEXT);
            CREATE TABLE IF NOT EXISTS trees(
                code TEXT PRIMARY KEY, owner INTEGER, items TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS plays(
                code TEXT, user INTEGER, pos INTEGER DEFAULT 0, score INTEGER DEFAULT 0,
                PRIMARY KEY(code, user));
            CREATE TABLE IF NOT EXISTS states(user INTEGER PRIMARY KEY, data TEXT);
        """)
        if new:
            for text, options in DEFAULT_QUESTIONS:
                self.add_question(text, options)
        self.db.commit()

    # ---------- Telegram ----------
    def api(self, method, **params):
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}",
            data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)["result"]
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{method}: {error.code} {error.read().decode(errors='ignore')}")

    def send(self, chat, text, markup=None):
        params = dict(chat_id=chat, text=text, parse_mode="HTML")
        if markup:
            params["reply_markup"] = markup
        return self.api("sendMessage", **params)

    def edit(self, chat, message_id, text, markup=None):
        params = dict(chat_id=chat, message_id=message_id, text=text, parse_mode="HTML")
        if markup:
            params["reply_markup"] = markup
        return self.api("editMessageText", **params)

    # ---------- Ma'lumotlar ----------
    def add_question(self, text, options):
        self.db.execute("INSERT INTO questions(text, options) VALUES(?, ?)",
                        (text, json.dumps(options, ensure_ascii=False)))

    def get_state(self, user):
        row = self.db.execute("SELECT data FROM states WHERE user=?", (user,)).fetchone()
        return json.loads(row[0]) if row else None

    def set_state(self, user, data):
        if data is None:
            self.db.execute("DELETE FROM states WHERE user=?", (user,))
        else:
            self.db.execute("REPLACE INTO states VALUES(?, ?)",
                            (user, json.dumps(data, ensure_ascii=False)))

    def get_tree(self, code):
        row = self.db.execute("SELECT owner, items FROM trees WHERE code=?", (code,)).fetchone()
        return (row[0], json.loads(row[1])) if row else None

    def name(self, user):
        row = self.db.execute("SELECT name FROM users WHERE id=?", (user,)).fetchone()
        return esc(row[0]) if row else "Do'stingiz"

    # ---------- Menyu ----------
    def menu(self, chat):
        self.send(chat,
                  "🎄 <b>Archa o'yini</b>\n\nSavollarga javob berib archangizni bezang, "
                  "keyin do'stlaringizga yuboring. Ular sizni qanchalik bilishini ko'rasiz!",
                  keyboard([[button("🎄 Archamni bezash", "new")],
                            [button("🏆 Natijalar va havolam", "results")]]))

    # ---------- Archa bezash ----------
    def start_creating(self, user):
        rows = self.db.execute(
            "SELECT text, options FROM questions ORDER BY RANDOM() LIMIT ?",
            (MAX_QUESTIONS,)).fetchall()
        if not rows:
            self.send(user, "Hozircha savol yo'q. Admin qo'shishini kuting.")
            return
        items = [{"q": q, "options": json.loads(o)} for q, o in rows]
        state = {"mode": "create", "key": secrets.token_hex(3), "items": items, "pos": 0}
        self.set_state(user, state)
        self.send(user, *self.create_screen(state))

    def create_screen(self, state):
        pos, items = state["pos"], state["items"]
        item = items[pos]
        text = (f"{draw_tree(len(items), decorated=pos)}\n\n"
                f"<b>{pos + 1}/{len(items)}. {esc(item['q'])}</b>\n"
                "O'zingiz haqingizda to'g'ri javobni tanlang:")
        rows = [[button(option, f"c:{state['key']}:{pos}:{i}")]
                for i, option in enumerate(item["options"])]
        return text, keyboard(rows)

    def create_answer(self, user, message_id, key, pos, choice):
        state = self.get_state(user)
        if not state or state["mode"] != "create" or state["key"] != key or state["pos"] != pos:
            return  # eski tugma yoki ikki marta bosildi
        state["items"][pos]["correct"] = choice
        state["pos"] += 1
        total = len(state["items"])
        if state["pos"] < total:
            self.set_state(user, state)
            self.edit(user, message_id, *self.create_screen(state))
            return
        code = secrets.token_urlsafe(6)
        self.db.execute("INSERT INTO trees VALUES(?, ?, ?, ?)",
                        (code, user, json.dumps(state["items"], ensure_ascii=False), time.time()))
        self.set_state(user, None)
        self.edit(user, message_id,
                  f"{draw_tree(total, decorated=total)}\n\n🎉 <b>Archangiz tayyor!</b>\n\n"
                  f"Havolani do'stlaringizga yuboring:\n{self.link(code)}",
                  self.share_markup(code))

    def link(self, code):
        return f"https://t.me/{self.username}?start={code}"

    def share_markup(self, code):
        url = "https://t.me/share/url?" + urllib.parse.urlencode(
            {"url": self.link(code), "text": "🎄 Meni qanchalik bilasan? Archamga chiqib ko'r!"})
        return keyboard([[{"text": "📤 Do'stlarga yuborish", "url": url}],
                         [button("🏆 Natijalar", "results")]])

    # ---------- Do'st o'ynashi ----------
    def open_tree(self, user, code):
        tree = self.get_tree(code)
        if not tree:
            self.send(user, "Bunday archa topilmadi.")
            return
        owner, items = tree
        if owner == user:
            self.send(user, "Bu o'zingizning archangiz 🙂 Havolani do'stlaringizga yuboring.",
                      self.share_markup(code))
            return
        self.db.execute("INSERT OR IGNORE INTO plays(code, user) VALUES(?, ?)", (code, user))
        self.send(user, *self.play_screen(code, user))

    def play_screen(self, code, user, note=""):
        owner, items = self.get_tree(code)
        pos, score = self.db.execute(
            "SELECT pos, score FROM plays WHERE code=? AND user=?", (code, user)).fetchone()
        total = len(items)
        text = f"{note}{draw_tree(total, decorated=total, climber=score)}\n\n"
        if pos >= total:
            percent = round(score * 100 / total)
            text += (f"🏁 <b>O'yin tugadi!</b>\nSiz {score}/{total}-qavatga chiqdingiz.\n"
                     f"{self.name(owner)}ni <b>{percent}%</b> bilasiz.")
            return text, keyboard([[button("🎄 Men ham archa bezayman", "new")]])
        item = items[pos]
        text += (f"👤 <b>{self.name(owner)}</b> haqida {pos + 1}/{total}-savol:\n"
                 f"<b>{esc(item['q'])}</b>")
        rows = [[button(option, f"p:{code}:{pos}:{i}")]
                for i, option in enumerate(item["options"])]
        return text, keyboard(rows)

    def play_answer(self, user, message_id, code, pos, choice):
        tree = self.get_tree(code)
        row = self.db.execute(
            "SELECT pos, score FROM plays WHERE code=? AND user=?", (code, user)).fetchone()
        if not tree or not row or row[0] != pos:
            return  # eski tugma yoki ikki marta bosildi
        owner, items = tree
        right = items[pos]["correct"] == choice
        score = row[1] + int(right)
        self.db.execute("UPDATE plays SET pos=?, score=? WHERE code=? AND user=?",
                        (pos + 1, score, code, user))
        note = ("✅ To'g'ri! Bir qavat tepaga!\n\n" if right
                else "❌ Noto'g'ri. Joyingizda qoldingiz.\n\n")
        self.edit(user, message_id, *self.play_screen(code, user, note))
        if pos + 1 == len(items):
            self.db.commit()
            try:
                self.send(owner, f"🔔 <b>{self.name(user)}</b> archangizda o'ynadi: "
                                 f"{score}/{len(items)} ({round(score * 100 / len(items))}%)")
            except Exception as error:  # egasi botni bloklagan bo'lishi mumkin
                print("Xabar yuborilmadi:", error)

    def results(self, user):
        row = self.db.execute(
            "SELECT code, items FROM trees WHERE owner=? ORDER BY created DESC LIMIT 1",
            (user,)).fetchone()
        if not row:
            self.send(user, "Siz hali archa bezamagansiz.",
                      keyboard([[button("🎄 Archamni bezash", "new")]]))
            return
        code, total = row[0], len(json.loads(row[1]))
        players = self.db.execute(
            "SELECT user, score FROM plays WHERE code=? AND pos>=? ORDER BY score DESC LIMIT 30",
            (code, total)).fetchall()
        lines = [f"{i}. {self.name(u)}: {s}/{total}-qavat ({round(s * 100 / total)}%)"
                 for i, (u, s) in enumerate(players, 1)]
        self.send(user, "🏆 <b>Sizni kim yaxshi biladi?</b>\n\n"
                  + ("\n".join(lines) or "Hali hech kim o'ynab tugatmadi.")
                  + f"\n\nHavolangiz:\n{self.link(code)}", self.share_markup(code))

    # ---------- Admin ----------
    def admin_panel(self, user):
        users, trees = (self.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                        for t in ("users", "trees"))
        self.send(user, f"⚙️ <b>Admin panel</b>\nFoydalanuvchilar: {users}\nArchalar: {trees}",
                  keyboard([[button("➕ Savol qo'shish", "a:add")],
                            [button("📋 Savollar / o'chirish", "a:list:0")]]))

    def question_list(self, user, page):
        rows = self.db.execute("SELECT id, text, options FROM questions ORDER BY id").fetchall()
        if not rows:
            self.send(user, "Savollar yo'q.")
            return
        page = max(0, min(page, (len(rows) - 1) // 5))
        part = rows[page * 5:page * 5 + 5]
        text = f"📋 Jami savollar: {len(rows)}\n\n" + "\n\n".join(
            f"<b>#{i}</b> {esc(q)}\n{esc(', '.join(json.loads(o)))}" for i, q, o in part)
        buttons = [[button(f"🗑 #{i} ni o'chirish", f"a:del:{i}")] for i, _, _ in part]
        nav = []
        if page > 0:
            nav.append(button("⬅️", f"a:list:{page - 1}"))
        if (page + 1) * 5 < len(rows):
            nav.append(button("➡️", f"a:list:{page + 1}"))
        if nav:
            buttons.append(nav)
        self.send(user, text, keyboard(buttons))

    def admin_text(self, user, text, state):
        if state["mode"] == "q_text":
            if len(text) > 200:
                self.send(user, "Savol 200 belgidan qisqa bo'lsin.")
                return
            self.set_state(user, {"mode": "q_options", "q": text})
            self.send(user, "Endi javob variantlarini yuboring, har birini alohida qatorda "
                            "(2 tadan 8 tagacha).\n\nMasalan:\nOlma\nAnor\nUzum")
            return
        options = [line.strip() for line in text.split("\n") if line.strip()]
        if not 2 <= len(options) <= 8 or any(len(o) > 60 for o in options):
            self.send(user, "2–8 ta variant kerak, har biri 60 belgidan qisqa. Qayta yuboring.")
            return
        self.add_question(state["q"], options)
        self.set_state(user, None)
        self.send(user, "✅ Savol qo'shildi.",
                  keyboard([[button("➕ Yana qo'shish", "a:add")]]))

    # ---------- Kelgan xabarlar ----------
    def remember(self, person):
        name = " ".join(filter(None, [person.get("first_name"), person.get("last_name")]))
        self.db.execute("REPLACE INTO users VALUES(?, ?)", (person["id"], name[:50] or "Do'st"))

    def handle(self, update):
        if "callback_query" in update:
            self.on_button(update["callback_query"])
        elif "message" in update:
            self.on_message(update["message"])
        self.db.commit()

    def on_message(self, message):
        if message["chat"]["type"] != "private" or "text" not in message:
            return
        user, text = message["from"]["id"], message["text"].strip()
        self.remember(message["from"])
        if text.startswith("/"):
            self.set_state(user, None)
            command, _, arg = text.partition(" ")
            if command == "/start" and arg:
                self.open_tree(user, arg.strip())
            elif command == "/id":
                self.send(user, f"Sizning ID raqamingiz: <code>{user}</code>")
            elif command == "/admin" and user in self.admins:
                self.admin_panel(user)
            else:
                self.menu(user)
            return
        state = self.get_state(user)
        if user in self.admins and state and state["mode"] in ("q_text", "q_options"):
            self.admin_text(user, text, state)
        else:
            self.menu(user)

    def on_button(self, query):
        user, data = query["from"]["id"], query.get("data", "")
        self.remember(query["from"])
        try:
            self.api("answerCallbackQuery", callback_query_id=query["id"])
        except Exception as error:
            print(error)
        message_id = query.get("message", {}).get("message_id")
        parts = data.split(":")
        if data == "new":
            self.start_creating(user)
        elif data == "results":
            self.results(user)
        elif parts[0] == "c":
            self.create_answer(user, message_id, parts[1], int(parts[2]), int(parts[3]))
        elif parts[0] == "p":
            self.play_answer(user, message_id, parts[1], int(parts[2]), int(parts[3]))
        elif parts[0] == "a" and user in self.admins:
            if parts[1] == "add":
                self.set_state(user, {"mode": "q_text"})
                self.send(user, "Savol matnini yuboring.\nMasalan: Sevimli meva?\n\n"
                                "Bekor qilish: /admin")
            elif parts[1] == "list":
                self.question_list(user, int(parts[2]))
            elif parts[1] == "del":
                self.db.execute("DELETE FROM questions WHERE id=?", (int(parts[2]),))
                self.send(user, "🗑 O'chirildi.")
                self.question_list(user, 0)

    def run(self):
        self.username = self.api("getMe")["username"]
        print(f"Bot ishga tushdi: @{self.username}")
        offset = 0
        while True:
            try:
                for update in self.api("getUpdates", offset=offset, timeout=30):
                    offset = update["update_id"] + 1
                    try:
                        self.handle(update)
                    except Exception as error:
                        self.db.commit()
                        print("Xato:", error)
            except Exception as error:
                print("Aloqa xatosi:", str(error).replace(self.token, "***"))
                time.sleep(3)


if __name__ == "__main__":
    token, admins = load_config()
    if ":" not in token:
        raise SystemExit("config.txt faylida BOT_TOKEN ni yozing.")
    Bot(token, admins, os.path.join(BASE, "archa.db")).run()
