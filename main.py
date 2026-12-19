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
    return str(text).translate(_SMA
