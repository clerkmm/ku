"""All-in-one Telegram game bot (inline buttons only)."""
import hashlib
import hmac
import json
import logging
import os
import queue
import re
import random
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from games import BOARD_GAMES, BOT, THROWS, describe, mention, throw_score
from tg import Telegram, btn, markup, name_of

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

TITLES = {c: g.title for c, g in BOARD_GAMES.items()}
TITLES.update({c: t[1] for c, t in THROWS.items()})
TITLES["coin"] = "🪙 Coin Flip"

MENU_LABEL = {"xo": "❌ Tic-Tac-Toe", "c4": "🔴 Connect Four", "rps": "✊ Rock Paper Scissors",
              "rpsls": "🦎 RPS Lizard Spock", "mem": "🧠 Memory Match", "hang": "🔤 Hangman",
              "mine": "💣 Minesweeper", "dice": "🎲 Dice", "dart": "🎯 Darts", "bask": "🏀 Basketball",
              "foot": "⚽ Football", "bowl": "🎳 Bowling", "slot": "🎰 Slots", "coin": "🪙 Coin Flip"}

COMMANDS = {"xo": "xo", "connect4": "c4", "rps": "rps", "rpsls": "rpsls", "memory": "mem",
            "hangman": "hang", "mines": "mine", "dice": "dice", "dart": "dart",
            "basket": "bask", "football": "foot", "bowling": "bowl", "slot": "slot", "coin": "coin"}

LOCK = threading.RLock()
SESSIONS = OrderedDict()   # message key -> state
MAX_SESSIONS = 3000
STATS = {}                 # user id -> {"name":..., "wins":...}
STATS_FILE = os.environ.get("STATS_FILE", "stats.json")
ANIMATION_SECONDS = float(os.environ.get("ANIMATION_SECONDS", "4"))
tg = None
BOT_USERNAME = ""


def player(user):
    return {"id": user["id"], "name": name_of(user)}


def remember(key, state):
    SESSIONS[key] = state
    SESSIONS.move_to_end(key)
    while len(SESSIONS) > MAX_SESSIONS:
        SESSIONS.popitem(last=False)


def load_stats():
    try:
        with open(STATS_FILE, encoding="utf-8") as f:
            STATS.update(json.load(f))
    except (OSError, ValueError):
        pass


def add_win(p):
    if not p["id"]:
        return
    row = STATS.setdefault(str(p["id"]), {"name": p["name"], "wins": 0})
    row["name"], row["wins"] = p["name"], row["wins"] + 1
    try:
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(STATS, f)
    except OSError:
        log.warning("could not save stats")


def top_text():
    rows = sorted(STATS.values(), key=lambda r: -r["wins"])[:10]
    if not rows:
        return "No wins yet. Challenge a friend!"
    return "🏆 <b>Top players</b>\n\n" + "\n".join(
        f"{i}. {r['name']} — {r['wins']}" for i, r in enumerate(rows, 1))


# ---------- screens ----------

def menu():
    keys = [btn(MENU_LABEL[c], f"new|{c}") for c in TITLES]
    rows = [keys[i:i + 2] for i in range(0, len(keys), 2)]
    rows.append([{"text": "👥 Play in a friend's chat", "switch_inline_query": ""}])
    rows.append([btn("🏆 Leaderboard", "top")])
    return f"🎮 <b>{bold_font('Game Zone')}</b>\n<i>Choose a game:</i>", rows


def throw_panel(code, uid, result=""):
    """Solo screen for dice-type games and the coin."""
    text = f"<b>{TITLES[code]}</b>"
    if result:
        text += f"\n\n{result}"
    if code == "coin":
        rows = [[btn("🪙 Flip", "flip")],
                [btn("⚔️ I pick Heads", f"pick|H|{uid}"), btn("⚔️ I pick Tails", f"pick|T|{uid}")]]
    else:
        rows = [[btn(f"{THROWS[code][0]} Throw", f"solo|{code}"), btn("⚔️ Duel a friend", f"duel|{code}|{uid}")]]
    return text, rows


def lobby(code, host):
    cls = BOARD_GAMES[code]
    rows = [[btn("✅ Join game", f"join|{code}|{host['id']}")]]
    if cls.vs_bot:
        rows.append([btn("🤖 Play vs Bot", f"bot|{code}|{host['id']}")])
    return f"<b>{cls.title}</b>\n\n", rows


def game_screen(game):
    text, rows = game.render()
    rows = list(rows)
    if game.over:
        rows.append([btn("🔁 Play again", f"new|{game.code}"), btn("🎮 Menu", "menu")])
    return f"<b>{bold_font(game.title)}</b>\n\n{text}", rows


def open_screen(code, user):
    """Return (text, rows, state) for starting a game."""
    if code in THROWS or code == "coin":
        return (*throw_panel(code, user["id"]), None)
    cls = BOARD_GAMES[code]
    if cls.solo:
        game = cls(player(user))
        return (*game_screen(game), game)
    return (*lobby(code, player(user)), None)


# ---------- message helpers ----------

def target_of(q):
    if q.get("inline_message_id"):
        return {"inline_message_id": q["inline_message_id"]}, ("i", q["inline_message_id"])
    m = q["message"]
    return ({"chat_id": m["chat"]["id"], "message_id": m["message_id"]},
            ("c", m["chat"]["id"], m["message_id"]))


# ---------- premium emoji and fonts ----------
DEFAULT_SETS = ("http_coldyultra_by_fStikBot,Patriot_Pack,vector_icons_by_fStikBot,"
                "Stiklarm_by_fStikBot,Iam_Hacker7_by_fStikBot")
# Add more sets by putting their names in EMOJI_SETS, separated by commas.
# The name is the last part of the link: t.me/addemoji/NAME. Earlier sets win.
EMOJI_SETS = [s.strip() for s in os.environ.get("EMOJI_SETS", DEFAULT_SETS).split(",") if s.strip()]
EMOJI = {}   # plain emoji -> custom emoji id (exact matches)
POOL = []    # every custom emoji found, used for emoji that have no exact match
# Game pieces keep their real look so boards stay readable.
KEEP = set("❌⭕🔴🟡⚪🟦❔✊✋✌🦎🖖🍎🍌🍇🍓🍉🥝🍒🍍")
EMOJI_RE = re.compile("(?:[0-9#*]\ufe0f?\u20e3|[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\u231A-\u23FF\u2B05-\u2B07]\ufe0f?)")


def load_emoji():
    """Load the custom emoji packs. Without them the bot just uses normal emoji."""
    for name in EMOJI_SETS:
        pack = tg.call("getStickerSet", name=name)
        count = 0
        for st in (pack or {}).get("stickers", []):
            cid = st.get("custom_emoji_id")
            if cid:
                count += 1
                POOL.append(cid)
                if st.get("emoji"):
                    EMOJI.setdefault(st["emoji"].replace("\ufe0f", ""), cid)
        log.info("emoji set %s: %d custom emoji%s", name, count, "" if count else " (not a custom emoji set?)")
    log.info("custom emoji loaded: %d exact, %d total", len(EMOJI), len(POOL))


def resolve(char):
    """Custom emoji id for a normal emoji, or None to keep it as is."""
    key = char.replace("\ufe0f", "")
    if key in EMOJI:
        return EMOJI[key]
    if not POOL or key in KEEP or key[:1] in KEEP or key[-1:] == "\u20e3":
        return None
    return POOL[sum(map(ord, key)) % len(POOL)]


def fancy_text(text):
    if not POOL:
        return text

    def swap(m):
        cid = resolve(m.group(0))
        return f'<tg-emoji emoji-id="{cid}">{m.group(0)}</tg-emoji>' if cid else m.group(0)
    return EMOJI_RE.sub(swap, text)


def fancy_rows(rows):
    """A button can show one custom emoji: the first one in its text."""
    if not POOL:
        return rows
    out = []
    for row in rows:
        new = []
        for b in row:
            b = dict(b)
            m = EMOJI_RE.match(b["text"])
            cid = resolve(m.group(0)) if m and "callback_data" in b else None
            if cid:
                b["icon_custom_emoji_id"] = cid
                b["text"] = b["text"][m.end():].strip() or "\u2800"
            new.append(b)
        out.append(new)
    return out


def bold_font(text):
    """Title in Unicode sans-serif bold, e.g. Game Zone -> 𝗚𝗮𝗺𝗲 𝗭𝗼𝗻𝗲."""
    return "".join(chr(0x1D5D4 + ord(c) - 65) if "A" <= c <= "Z" else
                   chr(0x1D5EE + ord(c) - 97) if "a" <= c <= "z" else c for c in text)


def deliver(method, text, rows, **extra):
    """Try premium emoji first. If Telegram refuses (needs a Premium owner), send plain."""
    if POOL:
        result = tg.call(method, text=fancy_text(text), parse_mode="HTML",
                         reply_markup=markup(fancy_rows(rows)) if rows else None, **extra)
        if result is not None:
            return result
    return tg.call(method, text=text, parse_mode="HTML", reply_markup=markup(rows) if rows else None, **extra)


def edit(target, text, rows):
    deliver("editMessageText", text, rows, **target)


def send(chat_id, text, rows=None, thread=None):
    return deliver("sendMessage", text, rows, chat_id=chat_id, message_thread_id=thread)


def later(seconds, fn):
    def run():
        with LOCK:
            try:
                fn()
            except Exception:
                log.exception("delayed task failed")
    t = threading.Timer(seconds, run)
    t.daemon = True
    t.start()


def do_throw(code, chat):
    """Throw once. chat is (chat_id, thread) or None for inline messages.

    Returns (value, delay). Telegram picks the value when it can animate."""
    emoji, _, top = THROWS[code]
    if chat:
        msg = tg.call("sendDice", chat_id=chat[0], emoji=emoji, message_thread_id=chat[1])
        if msg:
            return msg["dice"]["value"], ANIMATION_SECONDS
        return None, 0
    return random.SystemRandom().randint(1, top), 0


# ---------- commands ----------

def on_message(m):
    text = m.get("text", "")
    if not text.startswith("/") or "from" not in m:
        return
    cmd, _, mention = text.split()[0][1:].partition("@")
    if mention and mention.lower() != BOT_USERNAME.lower():
        return
    cmd = cmd.lower()
    chat_id, user = m["chat"]["id"], m["from"]
    thread = m.get("message_thread_id") if m.get("is_topic_message") else None
    if cmd in ("start", "games", "help"):
        send(chat_id, *menu(), thread=thread)
    elif cmd == "top":
        send(chat_id, top_text(), thread=thread)
    elif cmd in COMMANDS:
        code = COMMANDS[cmd]
        if code == "coin":
            send(chat_id, *throw_panel("coin", user["id"], flip_text()), thread=thread)
        elif code in THROWS:
            solo_throw(code, user, (chat_id, thread))
        else:
            body, rows, state = open_screen(code, user)
            sent = send(chat_id, body, rows, thread=thread)
            if sent and state:
                remember(("c", chat_id, sent["message_id"]), state)


def flip_text():
    return f"🪙 It's <b>{random.SystemRandom().choice(['HEADS 👑', 'TAILS 🦅'])}</b>"


def solo_throw(code, user, chat):
    value, delay = do_throw(code, chat)
    if value is None:
        send(chat[0], "I couldn't send the emoji here. Check my permission to send stickers.", thread=chat[1])
        return
    body = f"{name_of(user)}: {describe(code, value)}"
    later(delay, lambda: send(chat[0], *throw_panel(code, user["id"], body), thread=chat[1]))


# ---------- inline mode (play inside any chat, including a friend's DM) ----------

def on_inline_query(q):
    user = player(q["from"])
    wanted = q.get("query", "").strip().lower()
    results = []
    for code, title in TITLES.items():
        if wanted and wanted not in title.lower() and wanted not in code:
            continue
        if code in THROWS or code == "coin":
            text, rows = throw_panel(code, user["id"])
        elif BOARD_GAMES[code].solo:
            text = f"<b>{title}</b>\n\n{user['name']} started a game."
            rows = [[btn("▶️ Start", f"new|{code}")]]
        else:
            text, rows = lobby(code, user)
        results.append({"type": "article", "id": code, "title": title,
                        "description": "Tap to send this game",
                        "input_message_content": {"message_text": text, "parse_mode": "HTML"},
                        "reply_markup": markup(rows)})
    tg.call("answerInlineQuery", inline_query_id=q["id"], results=results, cache_time=0, is_personal=True)


# ---------- button presses ----------

def on_callback(q):
    popup = None
    try:
        popup = handle_button(q)
    finally:
        tg.call("answerCallbackQuery", callback_query_id=q["id"], text=popup)


def handle_button(q):
    user = q["from"]
    target, key = target_of(q)
    parts = q.get("data", "").split("|")
    action = parts[0]
    chat = None
    if "message" in q:
        m = q["message"]
        chat = (m["chat"]["id"], m.get("message_thread_id") if m.get("is_topic_message") else None)
    state = SESSIONS.get(key)

    if action == "menu":
        SESSIONS.pop(key, None)
        edit(target, *menu())
    elif action == "top":
        edit(target, top_text(), [[btn("🎮 Menu", "menu")]])
    elif action == "new":
        text, rows, new_state = open_screen(parts[1], user)
        SESSIONS.pop(key, None)
        if new_state:
            remember(key, new_state)
        edit(target, text, rows)
    elif action in ("join", "bot"):
        code, host_id = parts[1], int(parts[2])
        if state:
            return "This game has already started."
        if action == "join" and user["id"] == host_id:
            return "Waiting for a friend. You can't join your own game."
        if action == "bot" and user["id"] != host_id:
            return "Only the person who created this can choose that."
        if action == "join":
            host_name = NAMES.get(host_id, "Player 1")
            game = BOARD_GAMES[code]({"id": host_id, "name": host_name})
            game.start(player(user))
        else:
            game = BOARD_GAMES[code](player(user))
            game.start(dict(BOT))
        remember(key, game)
        edit(target, *game_screen(game))
    elif action == "m":
        if not hasattr(state, "move"):
            return "This game has expired. Start a new one."
        if state.over:
            return "This game is over."
        error = state.move(user, parts[1])
        if error:
            return error
        if state.over and state.winner is not None and state.winner >= 0:
            if all(p["id"] for p in state.players):   # only friend matches count
                add_win(state.players[state.winner])
        edit(target, *game_screen(state))
    elif action == "flip":
        edit(target, *throw_panel("coin", user["id"], f"{name_of(user)} flipped.\n{flip_text()}"))
    elif action == "pick":
        coin_challenge(target, key, q, parts)
    elif action == "call":
        return coin_accept(target, key, user, parts)
    elif action == "solo":
        code = parts[1]
        if chat:
            solo_throw(code, user, chat)
        else:
            value, _ = do_throw(code, None)
            edit(target, *throw_panel(code, user["id"], f"{THROWS[code][0]} {name_of(user)}: {describe(code, value)}"))
    elif action == "duel":
        # whoever presses "Duel" becomes the host
        remember(key, {"duel": parts[1], "players": [player(user)], "values": {}})
        edit(target, *duel_screen(SESSIONS[key]))
    elif action == "throw":
        return duel_throw(target, key, user, chat)
    return None


NAMES = OrderedDict()   # user id -> display name


def note_user(user):
    NAMES[user["id"]] = name_of(user)
    NAMES.move_to_end(user["id"])
    while len(NAMES) > 5000:
        NAMES.popitem(last=False)


def coin_challenge(target, key, q, parts):
    host = player(q["from"])
    side = parts[1]
    SESSIONS.pop(key, None)
    word = "Heads" if side == "H" else "Tails"
    other = "Tails" if side == "H" else "Heads"
    edit(target, f"🪙 <b>Coin duel</b>\n\n{host['name']} picked <b>{word}</b>.",
         [[btn(f"✅ I take {other}", f"call|{side}|{host['id']}")]])


def coin_accept(target, key, user, parts):
    side, host_id = parts[1], int(parts[2])
    if user["id"] == host_id:
        return "A friend has to accept."
    if SESSIONS.get(key) == "done":
        return "Already flipped."
    remember(key, "done")
    result = random.SystemRandom().choice("HT")
    host = {"id": host_id, "name": NAMES.get(host_id, "Player 1")}
    winner = host if result == side else player(user)
    add_win(winner)
    edit(target, f"🪙 It's <b>{'HEADS 👑' if result == 'H' else 'TAILS 🦅'}</b>\n\n🏆 <b>{mention(winner)}</b> wins!",
         [[btn("🔁 Again", "new|coin"), btn("🎮 Menu", "menu")]])
    return None


def duel_screen(d, extra=""):
    code = d["duel"]
    lines = [f"<b>{THROWS[code][1]} duel</b>", ""]
    for p in d["players"]:
        v = d["values"].get(p["id"])
        lines.append(f"{p['name']}: {describe(code, v) if v else '⏳ not thrown yet'}")
    if len(d["players"]) < 2:
        lines.append("⏳ Waiting for an opponent: tap Throw to join.")
    if extra:
        lines += ["", extra]
        rows = [[btn("🔁 Rematch", f"new|{code}"), btn("🎮 Menu", "menu")]]
    else:
        rows = [[btn(f"{THROWS[code][0]} Throw", "throw")]]
    return "\n".join(lines), rows


def duel_throw(target, key, user, chat):
    d = SESSIONS.get(key)
    if not isinstance(d, dict):
        return "This duel has expired. Start a new one."
    uid, code = user["id"], d["duel"]
    if all(p["id"] != uid for p in d["players"]):
        if len(d["players"]) >= 2:
            return "This duel already has two players."
        d["players"].append(player(user))
    if uid in d["values"] or uid in d.setdefault("busy", set()):
        return "You already threw."
    value, delay = do_throw(code, chat)
    if value is None:
        return "I couldn't throw here. Check my permission to send stickers."
    d["busy"].add(uid)

    def reveal():
        if SESSIONS.get(key) is not d:
            return
        d["values"][uid] = value
        extra = ""
        if len(d["values"]) == 2:
            a, b = d["players"]
            sa, sb = (throw_score(code, d["values"][p["id"]]) for p in (a, b))
            if sa == sb:
                extra = "🤝 Draw!"
            else:
                win = a if sa > sb else b
                add_win(win)
                extra = f"🏆 <b>{mention(win)}</b> wins!"
        edit(target, *duel_screen(d, extra))

    if delay:
        later(delay, reveal)
    else:
        reveal()
    return None


# ---------- dispatch, webhook and polling ----------

def handle_update(update):
    with LOCK:
        for field, handler in (("message", on_message), ("inline_query", on_inline_query),
                               ("callback_query", on_callback)):
            item = update.get(field)
            if item:
                if "from" in item:
                    note_user(item["from"])
                handler(item)


UPDATES = queue.Queue(maxsize=1000)


def worker():
    while True:
        update = UPDATES.get()
        try:
            handle_update(update)
        except Exception:
            log.exception("update failed")


def make_handler(secret):
    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def reply(self, code, body=b""):
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self):
            self.reply(200, b"Game bot is running")

        do_HEAD = do_GET

        def do_POST(self):
            given = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if self.path != "/webhook" or not hmac.compare_digest(given.encode(), secret.encode()):
                return self.reply(403)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1_000_000:
                    return self.reply(400)
                UPDATES.put_nowait(json.loads(self.rfile.read(length)))
            except ValueError:
                return self.reply(400)
            except queue.Full:
                return self.reply(503)
            self.reply(200)

        def log_message(self, *args):
            pass
    return Handler


def main():
    global tg, BOT_USERNAME
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set the BOT_TOKEN environment variable.")
    tg = Telegram(token)
    me = tg.call("getMe")
    if not me:
        raise SystemExit("getMe failed: check BOT_TOKEN.")
    BOT_USERNAME = me["username"]
    load_stats()
    load_emoji()
    tg.call("setMyCommands", commands=[{"command": "games", "description": "Open the game menu"}] + [
        {"command": c, "description": TITLES[g]} for c, g in COMMANDS.items()
    ] + [{"command": "top", "description": "Leaderboard"}])
    allowed = ["message", "inline_query", "callback_query"]
    url = (os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
    threading.Thread(target=worker, daemon=True).start()

    if url:
        secret = hashlib.sha256(("hook:" + token).encode()).hexdigest()
        server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "10000"))), make_handler(secret))
        if not tg.call("setWebhook", url=url + "/webhook", secret_token=secret, allowed_updates=allowed):
            raise SystemExit("setWebhook failed.")
        log.info("@%s running with webhook", BOT_USERNAME)
        server.serve_forever()
    else:
        tg.call("deleteWebhook")
        log.info("@%s running with polling", BOT_USERNAME)
        offset = None
        while True:
            updates = tg.call("getUpdates", _timeout=40, timeout=30, offset=offset, allowed_updates=allowed)
            if updates is None:
                time.sleep(3)
                continue
            for u in updates:
                offset = u["update_id"] + 1
                UPDATES.put(u)


if __name__ == "__main__":
    main()
