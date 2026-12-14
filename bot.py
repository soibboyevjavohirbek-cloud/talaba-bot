import asyncio
import json
import os
import random
import re
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

BASE = os.path.dirname(os.path.abspath(__file__))
MATERIALS_DIR = os.path.join(BASE, "materiallar")  # ichida 1, 2, 3, 4, 5 papkalar
GAME_HTML_PATH = os.path.join(BASE, "game.html")
MAX_FILE_SIZE = 50 * 1024 * 1024  # Telegram bot limiti: 50 MB

TOKEN = os.getenv("BOT_TOKEN")  # BotFather bergan token
ADMINS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
PORT = int(os.getenv("PORT", "8080"))

# ----------------------------------------------------------------------
# MA'LUMOTLAR (jadval o'zgarsa, faqat shu qismni almashtirasiz)
# ----------------------------------------------------------------------
GROUPS = ["ATI-AU-25", "ATI-BU-25"]

# Asosiy fanlar (admin buyruqlarida raqami bilan ishlatiladi: 1, 2, 3, 4, 5)
SUBJECTS = [
    "Umumiy pedagogika",
    "Matematik analiz",
    "Algoritmik tillar va dasturlash",
    "Differensial tenglamalar",
    "Falsafa",
]

DAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
PARA_TIMES = {1: "09:00-10:20", 2: "10:30-11:50", 3: "12:00-13:20"}

# guruh -> hafta kuni (0=Dushanba ... 5=Shanba) -> [(para, fan, o'qituvchi, xona)]
SCHEDULE = {
    "ATI-AU-25": {
        0: [
            (1, "Umumiy pedagogika (amaliy)", "D.Abdullayev", "Aniq 203"),
            (2, "Kelajak soati (Ma'ruza)", "Z.Xaydarov", "Mufat Mamatov"),
            (3, "Falsafa (seminar)", "Sh.Sharobiddinov", "Aniq 203"),
        ],
        1: [
            (1, "Matematik analiz (Ma'ruza)", "A.Ergashev", "Aniq"),
            (2, "Matematik analiz (amaliy)", "A.Ergashev", "Aniq 103"),
            (3, "Algoritmik tillar va dasturlash (amaliy)", "A.Matkarimov", "Aniq 107"),
        ],
        2: [
            (1, "Algoritmik tillar va dasturlash (seminar)", "D.S.Sodirova", "Aniq 109 (Kompyuter xonasi)"),
            (2, "Differensial tenglamalar (amaliy)", "Sh.M.Maxsudova", "Aniq 106"),
            (3, "Algoritmik tillar va dasturlash (amaliy)", "Sh.Z.Halimov", "Aniq 113 (Kompyuter xonasi)"),
        ],
        3: [
            (1, "Matematik analiz (Ma'ruza)", "A.T.Ergashev", "Aniq 302"),
            (2, "Umumiy pedagogika (Ma'ruza)", "D.Y.Abdullayev", "Aniq 402"),
        ],
        4: [
            (1, "Differensial tenglamalar (Ma'ruza)", "Sh.Maxsudova", "Aniq 402"),
            (2, "Falsafa (Ma'ruza)", "N.Zaynobiddinova", "Aniq 402"),
            (3, "Algoritmik tillar va dasturlash (seminar)", "D.Sodirova", "Aniq 105"),
        ],
        5: [
            (1, "Mustaqil ta'lim", "", ""),
        ],
    },
    "ATI-BU-25": {
        0: [
            (1, "Algoritmik tillar va dasturlash (seminar)", "A.Abdusalomov", "Aniq 107"),
            (2, "Kelajak soati (Ma'ruza)", "Z.Xaydarov", "Mufat Mamatov"),
            (3, "Algoritmik tillar va dasturlash (amaliy)", "A.Abdusalomov", "Aniq 107"),
        ],
        1: [
            (1, "Matematik analiz (Ma'ruza)", "A.Ergashev", "Aniq 106"),
            (2, "Differensial tenglamalar (amaliy)", "Sh.Maxsudova", "Aniq 203"),
            (3, "Umumiy pedagogika (amaliy)", "D.Abdullayev", "Aniq 203"),
        ],
        2: [
            (1, "Algoritmik tillar va dasturlash (Ma'ruza)", "N.Xudayberdiyev", "Aniq 403"),
            (2, "Matematik analiz (amaliy)", "A.Ergashev", "Aniq 403"),
            (3, "Falsafa (seminar)", "Sh.Sharobiddinov", "Aniq 206"),
        ],
        3: [
            (1, "Matematik analiz (Ma'ruza)", "A.Ergashev", "Aniq 302"),
            (2, "Umumiy pedagogika (Ma'ruza)", "D.Abdullayev", "Aniq 402"),
            (3, "Algoritmik tillar va dasturlash (Ma'ruza)", "N.Xudayberdiyev", "Aniq 402"),
        ],
        4: [
            (1, "Differensial tenglamalar (Ma'ruza)", "Sh.Maxsudova", "Aniq 402"),
            (2, "Falsafa (Ma'ruza)", "N.Zaynobiddinova", "Aniq 402"),
        ],
        5: [
            (1, "Mustaqil ta'lim", "", ""),
        ],
    },
}
# ----------------------------------------------------------------------

BTN_SCHEDULE = "Dars jadvali"
BTN_SUBJECTS = "Fanlar va materiallar"
BTN_HOMEWORK = "Uy vazifalari"
BTN_TEST = "Test topshirish"
BTN_RESULTS = "Natijalarim"
BTN_EXAMS = "Imtihonlar"
BTN_GAMES = "♟ Shaxmat va Shashka"

UZ_TZ = timezone(timedelta(hours=5))  # O'zbekiston vaqti (UTC+5)
REMIND_HOUR = 18  # eslatmalar shu soatdan keyin yuboriladi
QUESTIONS_PER_TEST = 10  # bitta testda nechta savol tushadi

# O'yin sozlamalari
INITIAL_ELO = 1000
ELO_WIN = 20
ELO_LOSS = 15
INVITE_TIMEOUT_SEC = 60
GAME_TIME_OPTIONS = [3, 5, 10]  # daqiqalar

dp = Dispatcher()


# ---------- ma'lumotlar bazasi ----------
def db(query, args=(), fetch=False):
    with sqlite3.connect(os.path.join(BASE, "bot.db")) as conn:
        cur = conn.execute(query, args)
        return cur.fetchall() if fetch else cur.lastrowid


def get_webapp_url():
    """Mini ilova manzilini aniqlaydi (bazadagi /set_url, WEBAPP_URL yoki RENDER_EXTERNAL_URL)."""
    saved = ""
    try:
        rows = db("SELECT value FROM settings WHERE key='webapp_url'", fetch=True)
        if rows and rows[0][0]:
            saved = rows[0][0].strip()
    except sqlite3.OperationalError:
        pass
    url = (
        saved
        or os.getenv("WEBAPP_URL")
        or os.getenv("RENDER_EXTERNAL_URL")
        or ""
    ).strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    if not url.endswith("/game"):
        url = f"{url}/game"
    return url


def today_key():
    return datetime.now(UZ_TZ).date().isoformat()


def week_key():
    iso = datetime.now(UZ_TZ).date().isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def reset_all_entered_students():
    """Kirgan barcha foydalanuvchilarni olib tashlaydi va ro'yxatdagi bandlikni bo'shatadi.
    roster jadvalidagi ism-familiyalar va HEMIS ID larga tegilmaydi."""
    db("UPDATE roster SET claimed_by=NULL")
    db("DELETE FROM users")
    db("UPDATE game_invites SET status='expired' WHERE status='pending'")
    db("UPDATE game_matches SET status='finished', finish_reason='Qayta boshlash' WHERE status='active'")


def init_db():
    db("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    db("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, grp TEXT)")
    db("""CREATE TABLE IF NOT EXISTS homework (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grp TEXT, subject TEXT, text TEXT, due TEXT)""")
    db("""CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject INTEGER, title TEXT, kind TEXT, value TEXT)""")
    db("CREATE TABLE IF NOT EXISTS loaded_files (path TEXT PRIMARY KEY)")
    db("""CREATE TABLE IF NOT EXISTS roster (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grp TEXT, full_name TEXT, hemis_id TEXT, claimed_by INTEGER)""")
    db("""CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grp TEXT, subject TEXT, due TEXT, note TEXT)""")
    db("CREATE TABLE IF NOT EXISTS reminders_sent (key TEXT PRIMARY KEY)")
    db("""CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject INTEGER, text TEXT, options TEXT, correct INTEGER)""")
    db("""CREATE TABLE IF NOT EXISTS attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER, subject INTEGER, qids TEXT, idx INTEGER,
            correct INTEGER, total INTEGER, finished INTEGER,
            percent REAL, created TEXT)""")

    # O'yin jadvallari (Shaxmat va Shashka)
    db("""CREATE TABLE IF NOT EXISTS game_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            challenger_id INTEGER,
            opponent_id INTEGER,
            game_type TEXT,
            minutes INTEGER,
            status TEXT DEFAULT 'pending',
            chat_id INTEGER,
            msg_id INTEGER,
            created_ts REAL)""")
    db("""CREATE TABLE IF NOT EXISTS game_matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_type TEXT,
            p1_id INTEGER,
            p2_id INTEGER,
            minutes INTEGER,
            p1_time REAL,
            p2_time REAL,
            turn INTEGER DEFAULT 1,
            board_json TEXT,
            last_move_json TEXT,
            move_count INTEGER DEFAULT 0,
            draw_offer_by INTEGER DEFAULT 0,
            status TEXT DEFAULT 'active',
            winner_id INTEGER DEFAULT 0,
            finish_reason TEXT DEFAULT '',
            elo_delta_p1 INTEGER DEFAULT 0,
            elo_delta_p2 INTEGER DEFAULT 0,
            last_tick_ts REAL,
            created_at TEXT)""")

    for col in (
        "name TEXT",
        "awaiting_name INTEGER DEFAULT 0",
        "roster_id INTEGER",
        "pending_roster INTEGER",
        "chess_elo INTEGER DEFAULT 1000",
        "checkers_elo INTEGER DEFAULT 1000",
        "chess_wins INTEGER DEFAULT 0",
        "chess_losses INTEGER DEFAULT 0",
        "chess_draws INTEGER DEFAULT 0",
        "checkers_wins INTEGER DEFAULT 0",
        "checkers_losses INTEGER DEFAULT 0",
        "checkers_draws INTEGER DEFAULT 0",
        "daily_elo INTEGER DEFAULT 0",
        "daily_wins INTEGER DEFAULT 0",
        "daily_date TEXT DEFAULT ''",
        "weekly_elo INTEGER DEFAULT 0",
        "weekly_wins INTEGER DEFAULT 0",
        "weekly_key TEXT DEFAULT ''",
        "game_status TEXT DEFAULT 'free'",
        "active_match_id INTEGER",
    ):
        try:
            db(f"ALTER TABLE users ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass  # ustun allaqachon bor

    # Bir martalik tozalash: avval kirgan talabalarni olib tashlash, ism-familiyalarga tegmaslik
    if not db("SELECT 1 FROM settings WHERE key='reset_entered_students_v1'", fetch=True):
        reset_all_entered_students()
        db("INSERT INTO settings (key, value) VALUES ('reset_entered_students_v1', '1')")

    # Eski foydalanuvchilarda Elo NULL bo'lib qolgan bo'lsa 1000 qilib qo'yamiz
    db("UPDATE users SET chess_elo=1000 WHERE chess_elo IS NULL")
    db("UPDATE users SET checkers_elo=1000 WHERE checkers_elo IS NULL")
    db("UPDATE users SET game_status='free' WHERE game_status IS NULL")

    # Qayta ishga tushganda osilib qolgan taklif va holatlarni tozalash
    db("UPDATE game_invites SET status='expired' WHERE status='pending'")
    db("UPDATE users SET game_status='free', active_match_id=NULL WHERE game_status='invited'")
    for uid, mid in db("SELECT user_id, active_match_id FROM users WHERE game_status='playing'", fetch=True):
        m = db("SELECT status FROM game_matches WHERE id=?", (mid,), fetch=True) if mid else []
        if not m or m[0][0] != "active":
            db("UPDATE users SET game_status='free', active_match_id=NULL WHERE user_id=?", (uid,))

    try:
        db("ALTER TABLE questions ADD COLUMN qtype TEXT DEFAULT 'choice'")
    except sqlite3.OperationalError:
        pass
    for i in range(len(SUBJECTS)):
        os.makedirs(os.path.join(MATERIALS_DIR, str(i + 1)), exist_ok=True)


def user_group(user_id):
    rows = db("SELECT grp FROM users WHERE user_id=?", (user_id,), fetch=True)
    if rows and rows[0][0] in GROUPS:
        return rows[0][0]
    return None


def get_name(user_id):
    rows = db(
        """SELECT COALESCE(r.full_name, u.name)
           FROM users u LEFT JOIN roster r ON r.id = u.roster_id
           WHERE u.user_id=?""",
        (user_id,),
        fetch=True,
    )
    return rows[0][0] if rows and rows[0][0] else None


def get_player_display(user_id):
    rows = db(
        """SELECT COALESCE(r.full_name, u.name, 'Talaba'), COALESCE(u.grp, '-'),
                  COALESCE(u.chess_elo, 1000), COALESCE(u.checkers_elo, 1000),
                  COALESCE(u.game_status, 'free'), u.active_match_id
           FROM users u
           LEFT JOIN roster r ON r.id = u.roster_id
           WHERE u.user_id=?""",
        (user_id,),
        fetch=True,
    )
    if not rows:
        return None
    return {
        "user_id": user_id,
        "name": rows[0][0],
        "grp": rows[0][1],
        "chess_elo": rows[0][2],
        "checkers_elo": rows[0][3],
        "game_status": rows[0][4],
        "active_match_id": rows[0][5],
    }


def refresh_player_period_counters(user_id):
    """Kunlik va haftalik ochkolarni joriy sana/haftaga moslab yangilaydi."""
    t_key = today_key()
    w_key = week_key()
    rows = db("SELECT daily_date, weekly_key FROM users WHERE user_id=?", (user_id,), fetch=True)
    if not rows:
        return
    d_date, wk = rows[0]
    if d_date != t_key:
        db("UPDATE users SET daily_elo=0, daily_wins=0, daily_date=? WHERE user_id=?", (t_key, user_id))
    if wk != w_key:
        db("UPDATE users SET weekly_elo=0, weekly_wins=0, weekly_key=? WHERE user_id=?", (w_key, user_id))


# ---------- tugmalar ----------
def menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SCHEDULE), KeyboardButton(text=BTN_EXAMS)],
            [KeyboardButton(text=BTN_SUBJECTS), KeyboardButton(text=BTN_HOMEWORK)],
            [KeyboardButton(text=BTN_TEST), KeyboardButton(text=BTN_RESULTS)],
            [KeyboardButton(text=BTN_GAMES)],
        ],
        resize_keyboard=True,
    )


def days_kb():
    rows = [
        [
            InlineKeyboardButton(text=DAYS[i], callback_data=f"day:{i}"),
            InlineKeyboardButton(text=DAYS[i + 1], callback_data=f"day:{i + 1}"),
        ]
        for i in (0, 2, 4)
    ]
    rows.append([InlineKeyboardButton(text="Bugun", callback_data="day:today")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def subjects_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=s, callback_data=f"sub:{i}")]
            for i, s in enumerate(SUBJECTS)
        ]
    )


# ---------- jadval ----------
def format_day(grp, wd):
    title = f"{grp} | {DAYS[wd]}"
    lessons = SCHEDULE[grp].get(wd, [])
    if not lessons:
        return f"{title}\n\nBu kuni dars yo'q."
    blocks = []
    for para, subject, teacher, room in lessons:
        extra = ", ".join(x for x in (teacher, room) if x)
        block = f"{para}-para ({PARA_TIMES[para]})\n{subject}"
        if extra:
            block += f"\n{extra}"
        blocks.append(block)
    return f"{title}\n\n" + "\n\n".join(blocks)


@dp.message(Command("start"))
async def start(msg: Message):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=g, callback_data=f"grp:{g}")] for g in GROUPS
        ]
    )
    await msg.answer("Salom! Guruhingizni tanlang:", reply_markup=kb)


@dp.callback_query(F.data.startswith("grp:"))
async def choose_group(call: CallbackQuery):
    grp = call.data.split(":", 1)[1]
    if grp not in GROUPS:
        return await call.answer()
    uid = call.from_user.id
    rows = db("SELECT roster_id FROM users WHERE user_id=?", (uid,), fetch=True)
    if rows and rows[0][0]:  # ro'yxat bo'yicha tasdiqlangan: guruhni o'zgartirib bo'lmaydi
        info = db("SELECT full_name, grp FROM roster WHERE id=?", (rows[0][0],), fetch=True)
        await call.answer()
        who = f"{info[0][0]} ({info[0][1]})" if info else "tasdiqlangan"
        return await call.message.answer(
            f"Siz tasdiqlangansiz: {who}.\nGuruhni o'zgartirish kerak bo'lsa, adminga murojaat qiling.",
            reply_markup=menu_kb(),
        )
    db(
        "INSERT INTO users (user_id, grp, chess_elo, checkers_elo, game_status) "
        "VALUES (?, ?, 1000, 1000, 'free') "
        "ON CONFLICT(user_id) DO UPDATE SET grp=excluded.grp",
        (uid, grp),
    )
    await call.answer()
    total = db("SELECT COUNT(*) FROM roster WHERE grp=?", (grp,), fetch=True)[0][0]
    if total:  # guruh uchun rasmiy ro'yxat bor: ismni ro'yxatdan tanlatamiz
        free = db(
            "SELECT id, full_name FROM roster WHERE grp=? AND claimed_by IS NULL "
            "ORDER BY full_name",
            (grp,),
            fetch=True,
        )
        if not free:
            return await call.message.answer(
                "Ro'yxatdagi barcha ismlar band. Xatolik bo'lsa, adminga murojaat qiling."
            )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=n, callback_data=f"me:{rid}")] for rid, n in free
            ]
        )
        return await call.message.answer(
            f"Guruh: {grp}\n\nRo'yxatdan o'zingizning ismingizni tanlang:", reply_markup=kb
        )
    if not get_name(call.from_user.id):
        db("UPDATE users SET awaiting_name=1 WHERE user_id=?", (call.from_user.id,))
        return await call.message.answer(
            f"Guruh: {grp}\n\nIsm-familiyangizni yozing (masalan: Ali Valiyev):"
        )
    await call.message.answer(
        f"Guruh: {grp}\nPastdagi tugmalardan foydalaning.\n"
        "Guruhni almashtirish uchun /start bosing.",
        reply_markup=menu_kb(),
    )


@dp.message(Command("jadval"))
@dp.message(F.text == BTN_SCHEDULE)
async def schedule(msg: Message):
    if not user_group(msg.from_user.id):
        return await msg.answer("Avval /start orqali guruhingizni tanlang.")
    await msg.answer("Hafta kunini tanlang:", reply_markup=days_kb())


@dp.callback_query(F.data.startswith("day:"))
async def show_day(call: CallbackQuery):
    grp = user_group(call.from_user.id)
    if not grp:
        return await call.answer("Avval /start orqali guruhingizni tanlang.", show_alert=True)
    value = call.data.split(":", 1)[1]
    wd = date.today().weekday() if value == "today" else int(value)
    if wd == 6:
        text = "Bugun yakshanba, dam olish kuni."
    else:
        text = format_day(grp, wd)
    try:
        await call.message.edit_text(text, reply_markup=days_kb())
    except TelegramBadRequest:
        pass  # xuddi shu kun qayta bosilganda
    await call.answer()


# ---------- fanlar va materiallar ----------
@dp.message(Command("fanlar"))
@dp.message(F.text == BTN_SUBJECTS)
async def subjects(msg: Message):
    await msg.answer("Fanni tanlang:", reply_markup=subjects_kb())


@dp.callback_query(F.data == "subs")
async def back_to_subjects(call: CallbackQuery):
    await call.message.edit_text("Fanni tanlang:", reply_markup=subjects_kb())
    await call.answer()


@dp.callback_query(F.data.startswith("sub:"))
async def show_subject(call: CallbackQuery):
    i = int(call.data.split(":", 1)[1])
    rows = db(
        "SELECT id, title, kind, value FROM materials WHERE subject=? ORDER BY id",
        (i,),
        fetch=True,
    )
    buttons = []
    for mid, title, kind, value in rows:
        if kind == "link":
            buttons.append([InlineKeyboardButton(text=title, url=value)])
        else:
            buttons.append([InlineKeyboardButton(text=title, callback_data=f"mat:{mid}")])
    buttons.append([InlineKeyboardButton(text="Orqaga", callback_data="subs")])
    text = SUBJECTS[i] + ("\n\nMateriallar:" if rows else "\n\nHozircha material yo'q.")
    await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await call.answer()


@dp.callback_query(F.data.startswith("mat:"))
async def send_material(call: CallbackQuery):
    mid = int(call.data.split(":", 1)[1])
    rows = db("SELECT value FROM materials WHERE id=? AND kind='file'", (mid,), fetch=True)
    await call.answer()
    if rows:
        await call.message.answer_document(rows[0][0])


# ---------- uy vazifalari ----------
@dp.message(Command("vazifalar"))
@dp.message(F.text == BTN_HOMEWORK)
async def homework(msg: Message):
    grp = user_group(msg.from_user.id)
    if not grp:
        return await msg.answer("Avval /start orqali guruhingizni tanlang.")
    rows = db(
        "SELECT subject, text, due FROM homework WHERE grp=? AND due>=? ORDER BY due",
        (grp, date.today().isoformat()),
        fetch=True,
    )
    if not rows:
        return await msg.answer("Hozircha vazifa yo'q.")
    await msg.answer("\n\n".join(f"{s}\n{t}\nMuddat: {d}" for s, t, d in rows))


# ---------- admin buyruqlari ----------
def parse_subject(text):
    try:
        n = int(text.strip())
    except ValueError:
        return None
    return n - 1 if 1 <= n <= len(SUBJECTS) else None


def admin_help():
    nums = "\n".join(f"{i + 1} - {s}" for i, s in enumerate(SUBJECTS))
    return (
        "Admin buyruqlari\n\n"
        f"Fan raqamlari:\n{nums}\n\n"
        "1) Fayl material qo'shish: faylni botga yuboring va izohiga yozing:\n"
        "2 | Matematik analiz darsligi\n\n"
        "2) Havola material qo'shish:\n"
        "/qosh_material 2 | Kitob nomi | https://havola\n\n"
        "3) Uy vazifasi (guruh nomi yoki 'hammasi'):\n"
        "/qosh_vazifa hammasi | Fan | Matn | 2026-11-05\n\n"
        "4) E'lon: /elon matn\n"
        "5) Materiallar ro'yxati: /materiallar\n"
        "6) Materialni o'chirish: /ochir_material raqam\n\n"
        "7) Papkadan ommaviy yuklash: fayllarni 'materiallar' papkasidagi fan "
        "raqamli papkaga (1-5) tashlang, so'ng /yuklash yozing\n\n"
        "8) Test savollari (bir nechta qator bo'lishi mumkin; bir xabarda bir nechta blok ham mumkin,\n"
        "har bir blok /qosh_savol yoki /qosh_yozma qatori bilan boshlanadi; xabar 4096 belgidan oshmasin):\n"
        "/qosh_savol 2\n"
        "Savol matni | A javob | B javob | C javob | D javob | B\n"
        "(oxirgisi - to'g'ri javob harfi, variantlar 2 dan 4 gacha)\n"
        "9) /savollar 2 - savollar ro'yxati, /ochir_savol raqam\n"
        "    /tozala_savollar hammasi ha - barcha savollarni o'chirish (yoki: /tozala_savollar 2 ha)\n"
        "10) /natijalar 2 - fan bo'yicha natijalar (raqamsiz - hamma fan)\n\n"
        "11) Yozma javobli savol (to'g'ri javoblar / bilan ajratiladi):\n"
        "/qosh_yozma 2\n"
        "Rossiya poytaxti qayer? | Moskva / Moscow / Москва\n\n"
        "12) Talabalar ro'yxati (tasdiqlangan kirish uchun):\n"
        "/qosh_talaba ATI-AU-25\n"
        "Ali Valiyev | 1234567\n"
        "Vali Aliyev\n"
        "(ID ixtiyoriy: bo'lsa, talaba o'z ismini tanlab, shu ID ni yozib tasdiqlaydi)\n"
        "/talabalar ATI-AU-25 - ro'yxat, /bosat raqam - bitta talabani bo'shatish\n"
        "/hammani_bosat ha - kirgan barcha talabalarni olib tashlash (ism-familiyalar saqlanadi)\n\n"
        "13) Imtihon: /qosh_imtihon hammasi | Fan | 2026-12-20 | 09:00, 305-xona\n"
        "/imtihonlar, /ochir_imtihon raqam\n"
        "Bot imtihondan 3 va 1 kun oldin, uy vazifasidan 1 kun oldin soat 18:00 dan keyin eslatadi\n\n"
        "14) O'yin va mini-ilova boshqaruvi:\n"
        "/set_url https://sizning-saytingiz.onrender.com/game - mini ilova manzilini ulash\n"
        "/oyin_tozala - barcha osilib qolgan o'yin/taklif holatlarini bo'shatish"
    )


@dp.message(Command("admin"))
async def admin_cmd(msg: Message):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    await msg.answer(admin_help())


@dp.message(Command("set_url"))
async def set_webapp_url_cmd(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    raw = (command.args or "").strip().rstrip("/")
    if not raw:
        cur = get_webapp_url() or "sozlanmagan"
        return await msg.answer(
            f"Joriy mini-ilova manzili: {cur}\n\n"
            "O'zgartirish uchun:\n/set_url https://sizning-servisingiz.onrender.com/game"
        )
    if not raw.startswith(("http://", "https://")):
        raw = f"https://{raw}"
    if not raw.endswith("/game"):
        raw = f"{raw}/game"
    db(
        "INSERT INTO settings (key, value) VALUES ('webapp_url', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (raw,),
    )
    await msg.answer(f"✅ Mini-ilova manzili saqlandi:\n{raw}")


@dp.message(Command("hammani_bosat"))
async def release_all_students(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    if (command.args or "").strip().lower() != "ha":
        return await msg.answer(
            "Kirgan barcha talabalarni olib tashlash uchun (ism-familiyalar ro'yxati saqlanadi):\n"
            "/hammani_bosat ha"
        )
    reset_all_entered_students()
    ID_ATTEMPTS.clear()
    total_roster = db("SELECT COUNT(*) FROM roster", fetch=True)[0][0]
    await msg.answer(
        f"✅ Kirgan barcha foydalanuvchilar olib tashlandi!\n"
        f"Ro'yxatdagi {total_roster} ta ism-familiya saqlanib qoldi. Endi hamma /start bosib boshidan kiradi."
    )


@dp.message(Command("oyin_tozala"))
async def admin_reset_games(msg: Message):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    db("UPDATE game_invites SET status='expired' WHERE status='pending'")
    db("UPDATE game_matches SET status='finished', finish_reason='Admin bekor qildi' WHERE status='active'")
    db("UPDATE users SET game_status='free', active_match_id=NULL")
    await msg.answer("Barcha faol o'yinlar va takliflar tozalandi. Hamma o'quvchilar bo'sh holatga o'tdi.")


@dp.message(F.document)
async def add_file_material(msg: Message):
    if msg.from_user.id not in ADMINS:
        return
    try:
        num, title = [p.strip() for p in (msg.caption or "").split("|", 1)]
        subject = parse_subject(num)
        assert subject is not None and title
    except Exception:
        return await msg.answer(
            "Fayl izohiga yozing: fan_raqami | material nomi\n"
            "Masalan: 2 | Matematik analiz darsligi\n/admin - fan raqamlari"
        )
    db(
        "INSERT INTO materials (subject, title, kind, value) VALUES (?, ?, 'file', ?)",
        (subject, title, msg.document.file_id),
    )
    await msg.answer(f"Qo'shildi: {SUBJECTS[subject]} - {title}")


@dp.message(Command("qosh_material"))
async def add_link_material(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    try:
        num, title, url = [p.strip() for p in command.args.split("|")]
        subject = parse_subject(num)
        assert subject is not None and title and url.startswith(("http://", "https://"))
    except Exception:
        return await msg.answer("Format: /qosh_material fan_raqami | nom | https://havola")
    db(
        "INSERT INTO materials (subject, title, kind, value) VALUES (?, ?, 'link', ?)",
        (subject, title, url),
    )
    await msg.answer(f"Qo'shildi: {SUBJECTS[subject]} - {title}")


@dp.message(Command("materiallar"))
async def list_materials(msg: Message):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    rows = db("SELECT id, subject, title, kind FROM materials ORDER BY subject, id", fetch=True)
    if not rows:
        return await msg.answer("Materiallar yo'q.")
    lines = [f"{mid} | {SUBJECTS[s]} | {t} ({k})" for mid, s, t, k in rows]
    for i in range(0, len(lines), 40):
        await msg.answer("\n".join(lines[i : i + 40]))


@dp.message(Command("ochir_material"))
async def delete_material(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    if not command.args or not command.args.strip().isdigit():
        return await msg.answer("Format: /ochir_material raqam (raqamni /materiallar dan oling)")
    db("DELETE FROM materials WHERE id=?", (int(command.args.strip()),))
    await msg.answer("O'chirildi.")


@dp.message(Command("yuklash"))
async def load_folder(msg: Message, bot: Bot):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    await msg.answer("Papkadagi yangi fayllar yuklanmoqda, kuting...")
    added, too_big, failed = [], [], []
    for i in range(len(SUBJECTS)):
        folder = os.path.join(MATERIALS_DIR, str(i + 1))
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if not os.path.isfile(path) or name.startswith(("~$", ".")):
                continue
            key = f"{i + 1}/{name}"
            if db("SELECT 1 FROM loaded_files WHERE path=?", (key,), fetch=True):
                continue  # avval qo'shilgan
            if os.path.getsize(path) > MAX_FILE_SIZE:
                too_big.append(name)
                continue
            try:
                sent = await bot.send_document(
                    msg.chat.id, FSInputFile(path), caption=f"Yuklanmoqda: {name}"
                )
                db(
                    "INSERT INTO materials (subject, title, kind, value) VALUES (?, ?, 'file', ?)",
                    (i, Path(name).stem, sent.document.file_id),
                )
                db("INSERT INTO loaded_files (path) VALUES (?)", (key,))
                added.append(f"{SUBJECTS[i]}: {Path(name).stem}")
                try:
                    await sent.delete()
                except Exception:
                    pass
            except Exception:
                failed.append(name)
            await asyncio.sleep(1)  # Telegram limitiga tushmaslik uchun
    text = f"Qo'shildi: {len(added)} ta"
    if added:
        text += "\n" + "\n".join(added)
    if too_big:
        text += "\n\n50 MB dan katta (havola orqali qo'shing):\n" + "\n".join(too_big)
    if failed:
        text += "\n\nYuklanmadi (qayta urinib ko'ring):\n" + "\n".join(failed)
    if not (added or too_big or failed):
        text = "Yangi fayl topilmadi. Fayllarni materiallar/1 ... materiallar/5 papkalariga tashlang."
    for i in range(0, len(text), 4000):
        await msg.answer(text[i : i + 4000])


@dp.message(Command("qosh_vazifa"))
async def add_homework(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    try:
        grp, subject, text, due = [p.strip() for p in command.args.split("|")]
        date.fromisoformat(due)
        targets = GROUPS if grp.lower() == "hammasi" else [grp]
        assert all(g in GROUPS for g in targets)
    except Exception:
        return await msg.answer(
            "Format: /qosh_vazifa guruh yoki hammasi | fan | matn | YYYY-MM-DD"
        )
    for g in targets:
        db(
            "INSERT INTO homework (grp, subject, text, due) VALUES (?, ?, ?, ?)",
            (g, subject, text, due),
        )
    await msg.answer("Vazifa qo'shildi.")


@dp.message(Command("elon"))
async def announce(msg: Message, command: CommandObject, bot: Bot):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    if not command.args:
        return await msg.answer("Format: /elon matn")
    users = db("SELECT user_id FROM users", fetch=True)
    sent = 0
    for (uid,) in users:
        try:
            await bot.send_message(uid, f"E'lon:\n{command.args}")
            sent += 1
        except Exception:
            pass
    await msg.answer(f"{sent} ta foydalanuvchiga yuborildi.")


# ---------- testlar (talabalar uchun) ----------
LETTERS = "ABCD"
ATTEMPT_TIMEOUT = 2 * 60 * 60  # yozma javob qabul qilinadigan muddat (soniya)

# Kirill -> lotin: "Москва" va "Moskva" bir xil deb hisoblanadi
TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "s",
    "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}


def normalize(text):
    """Katta-kichik harf, ortiqcha bo'sh joy, tinish belgilari, o' g' belgilari va
    kirill/lotin farqini bartaraf qiladi."""
    t = text.lower()
    t = "".join(TRANSLIT.get(ch, ch) for ch in t)
    for ch in "'\u2018\u2019\u02bb\u02bc`\u00b4":
        t = t.replace(ch, "")
    t = re.sub(r"(^|\s)[-\u2212\u2013\u2014](?=\w)", r"\1minus", t)  # "-5" va "5" bir xil emas
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def max_typos(length):
    if length <= 4:
        return 0
    return 1 if length <= 8 else 2


def is_correct_text(answer, accepted):
    a = normalize(answer)
    if not a:
        return False
    for acc in accepted:
        b = normalize(acc)
        if not b:
            continue
        if a == b:
            return True
        if any(ch.isdigit() for ch in b):
            continue
        if edit_distance(a, b) <= max_typos(len(b)):
            return True
    return False


def question_text(subject, n, total, q):
    head = f"{SUBJECTS[subject]} | {n}/{total}\n\n{q[1]}"
    if q[4] == "text":
        return head + "\n\nJavobingizni yozib yuboring (bekor qilish: /bekor)"
    options = json.loads(q[2])
    body = "\n".join(f"{LETTERS[i]}) {o}" for i, o in enumerate(options))
    return f"{head}\n\n{body}"


def answer_kb(aid, qid, n_options):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=LETTERS[i], callback_data=f"ans:{aid}:{qid}:{i}")
                for i in range(n_options)
            ]
        ]
    )


@dp.message(Command("test"))
@dp.message(F.text == BTN_TEST)
async def test_menu(msg: Message):
    if not user_group(msg.from_user.id):
        return await msg.answer("Avval /start orqali guruhingizni tanlang.")
    rows = db(
        "SELECT subject, COUNT(*) FROM questions GROUP BY subject ORDER BY subject", fetch=True
    )
    if not rows:
        return await msg.answer("Hozircha testlar yo'q.")
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"{SUBJECTS[s]} ({n} ta savol)", callback_data=f"tsub:{s}")]
            for s, n in rows
        ]
    )
    await msg.answer("Qaysi fandan test topshirasiz?", reply_markup=kb)


@dp.callback_query(F.data.startswith("tsub:"))
async def start_test(call: CallbackQuery):
    uid = call.from_user.id
    if not user_group(uid):
        return await call.answer("Avval /start orqali guruhingizni tanlang.", show_alert=True)
    if not get_name(uid):
        db("UPDATE users SET awaiting_name=1 WHERE user_id=?", (uid,))
        await call.answer()
        return await call.message.answer(
            "Test boshlashdan oldin ism-familiyangizni yozing (masalan: Ali Valiyev):"
        )
    subject = int(call.data.split(":", 1)[1])
    ids = [r[0] for r in db("SELECT id FROM questions WHERE subject=?", (subject,), fetch=True)]
    if not ids:
        return await call.answer("Bu fanda hozircha savol yo'q.", show_alert=True)
    db("UPDATE attempts SET finished=2 WHERE user_id=? AND finished=0", (uid,))
    chosen = random.sample(ids, min(QUESTIONS_PER_TEST, len(ids)))
    aid = db(
        "INSERT INTO attempts (user_id, subject, qids, idx, correct, total, finished, "
        "percent, created) VALUES (?, ?, ?, 0, 0, ?, 0, 0, ?)",
        (
            uid,
            subject,
            json.dumps(chosen),
            len(chosen),
            datetime.now().isoformat(timespec="seconds"),
        ),
    )
    await call.answer()
    await ask_next(call.message.edit_text, aid, subject, chosen, 0, 0, len(chosen))


async def ask_next(send, aid, subject, qids, idx, correct, total):
    if idx < len(qids):
        rows = db(
            "SELECT id, text, options, correct, qtype FROM questions WHERE id=?",
            (qids[idx],),
            fetch=True,
        )
        if rows:
            q = rows[0]
            if q[4] == "text":
                await send(question_text(subject, idx + 1, total, q))
            else:
                n_options = len(json.loads(q[2]))
                await send(
                    question_text(subject, idx + 1, total, q),
                    reply_markup=answer_kb(aid, q[0], n_options),
                )
            return
    answered = idx if idx < len(qids) else total
    percent = round(correct * 100 / answered, 1) if answered else 0
    db("UPDATE attempts SET finished=1, percent=?, total=? WHERE id=?", (percent, answered, aid))
    if not answered:
        return await send("Test savollari topilmadi.")
    await send(f"Test tugadi!\n\n{SUBJECTS[subject]}\nNatija: {correct}/{answered} ({percent:g}%)")


@dp.callback_query(F.data.startswith("ans:"))
async def answer_question(call: CallbackQuery):
    _, aid, qid, k = call.data.split(":")
    aid, qid, k = int(aid), int(qid), int(k)
    rows = db(
        "SELECT user_id, subject, qids, idx, correct, total, finished "
        "FROM attempts WHERE id=?",
        (aid,),
        fetch=True,
    )
    if not rows or rows[0][0] != call.from_user.id or rows[0][6]:
        return await call.answer("Bu test tugagan yoki eskirgan.", show_alert=True)
    _, subject, qids_json, idx, correct, total, _ = rows[0]
    qids = json.loads(qids_json)
    if idx >= len(qids) or qids[idx] != qid:
        return await call.answer("Bu savolga allaqachon javob berilgan.", show_alert=True)
    q = db("SELECT correct FROM questions WHERE id=?", (qid,), fetch=True)
    if q and q[0][0] == k:
        correct += 1
    idx += 1
    db("UPDATE attempts SET idx=?, correct=? WHERE id=?", (idx, correct, aid))
    await call.answer()
    await ask_next(call.message.edit_text, aid, subject, qids, idx, correct, total)


@dp.message(Command("bekor"))
async def cancel_test(msg: Message):
    rows = db(
        "SELECT id FROM attempts WHERE user_id=? AND finished=0", (msg.from_user.id,), fetch=True
    )
    if not rows:
        return await msg.answer("Hozir davom etayotgan test yo'q.")
    db("UPDATE attempts SET finished=2 WHERE user_id=? AND finished=0", (msg.from_user.id,))
    await msg.answer("Test bekor qilindi (natijaga hisoblanmadi).")


@dp.message(Command("natijam"))
@dp.message(F.text == BTN_RESULTS)
async def my_results(msg: Message):
    rows = db(
        "SELECT subject, percent FROM attempts WHERE user_id=? AND finished=1 ORDER BY id",
        (msg.from_user.id,),
        fetch=True,
    )
    if not rows:
        return await msg.answer("Siz hali test topshirmagansiz.")
    per = {}
    for subject, percent in rows:
        per.setdefault(subject, []).append(percent)
    lines = [
        f"{SUBJECTS[s]}: eng yaxshi {max(v):g}%, oxirgi {v[-1]:g}%, urinishlar: {len(v)}"
        for s, v in sorted(per.items())
    ]
    await msg.answer("Sizning natijalaringiz:\n\n" + "\n".join(lines))


# ---------- testlar (admin uchun) ----------
BLOCK_CMDS = {"/qosh_savol": "choice", "/qosh_yozma": "text"}


def parse_choice_line(line):
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 4 or len(parts) > 6:
        return None
    text, options, letter = parts[0], parts[1:-1], parts[-1].upper()
    if not text or not all(options) or len(letter) != 1 or letter not in LETTERS[: len(options)]:
        return None
    return text, options, LETTERS.index(letter)


def parse_text_line(line):
    text, _, answers = line.partition("|")
    accepted = [a.strip() for a in answers.split("/") if a.strip()]
    if not text.strip() or not accepted:
        return None
    return text.strip(), accepted


async def import_questions(msg: Message, kind, args):
    lines = [ln.strip() for ln in (args or "").splitlines() if ln.strip()]
    subject = parse_subject(lines[0]) if lines else None
    if subject is None or len(lines) < 2:
        if kind == "choice":
            example = "/qosh_savol 2\nSavol | A javob | B javob | C javob | D javob | B"
        else:
            example = "/qosh_yozma 2\nRossiya poytaxti qayer? | Moskva / Moscow / Москва"
        return await msg.answer(
            f"Format:\n{example}\n(birinchi qatorda faqat fan raqami; "
            "bir xabarda bir nechta blok yuborish mumkin: har bir blok "
            "/qosh_savol yoki /qosh_yozma qatori bilan boshlanadi)"
        )
    counts, errors = {}, []
    for n, line in enumerate(lines[1:], start=2):
        if line.startswith("==="):
            continue
        head = line.split(None, 1)
        if head and head[0].lower() in BLOCK_CMDS:
            kind = BLOCK_CMDS[head[0].lower()]
            subject = parse_subject(head[1]) if len(head) > 1 else None
            if subject is None:
                errors.append(f"{n}-qator: fan raqami noto'g'ri")
            continue
        if subject is None:
            continue
        if kind == "choice":
            parsed = parse_choice_line(line)
            if parsed:
                text, options, correct = parsed
                db(
                    "INSERT INTO questions (subject, text, options, correct, qtype) "
                    "VALUES (?, ?, ?, ?, 'choice')",
                    (subject, text, json.dumps(options, ensure_ascii=False), correct),
                )
        else:
            parsed = parse_text_line(line)
            if parsed:
                text, accepted = parsed
                db(
                    "INSERT INTO questions (subject, text, options, correct, qtype) "
                    "VALUES (?, ?, ?, -1, 'text')",
                    (subject, text, json.dumps(accepted, ensure_ascii=False)),
                )
        if parsed is None:
            errors.append(f"{n}-qator: {line[:35]}...")
        else:
            counts[(subject, kind)] = counts.get((subject, kind), 0) + 1
    if counts:
        out = ["Qo'shildi:"] + [
            f"{SUBJECTS[s]} - {'tugmali' if k == 'choice' else 'yozma'}: {c} ta"
            for (s, k), c in sorted(counts.items())
        ]
    else:
        out = ["Hech narsa qo'shilmadi."]
    if errors:
        out.append(
            "\nXato qatorlar:\n"
            + "\n".join(errors[:15])
            + (f"\n... va yana {len(errors) - 15} ta" if len(errors) > 15 else "")
        )
    await msg.answer("\n".join(out))


@dp.message(Command("qosh_savol"))
async def add_questions(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    await import_questions(msg, "choice", command.args)


@dp.message(Command("qosh_yozma"))
async def add_text_questions(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    await import_questions(msg, "text", command.args)


@dp.message(Command("savollar"))
async def list_questions(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    subject = parse_subject(command.args or "")
    if subject is None:
        return await msg.answer("Format: /savollar fan_raqami")
    rows = db(
        "SELECT id, text, correct, qtype, options FROM questions WHERE subject=? ORDER BY id",
        (subject,),
        fetch=True,
    )
    if not rows:
        return await msg.answer("Bu fanda savol yo'q.")
    lines = []
    for qid, t, c, qtype, opts in rows:
        if qtype == "text":
            lines.append(f"{qid} | {t[:60]} | yozma: {' / '.join(json.loads(opts))}")
        else:
            lines.append(f"{qid} | {t[:60]} | to'g'ri: {LETTERS[c]}")
    for i in range(0, len(lines), 30):
        await msg.answer("\n".join(lines[i : i + 30]))


@dp.message(Command("ochir_savol"))
async def delete_question(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    if not command.args or not command.args.strip().isdigit():
        return await msg.answer("Format: /ochir_savol raqam (raqamni /savollar dan oling)")
    db("DELETE FROM questions WHERE id=?", (int(command.args.strip()),))
    await msg.answer("Savol o'chirildi.")


@dp.message(Command("tozala_savollar"))
async def clear_questions(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    parts = (command.args or "").split()
    which = parts[0].lower() if parts else ""
    if (
        len(parts) != 2
        or parts[1].lower() != "ha"
        or (which != "hammasi" and parse_subject(which) is None)
    ):
        return await msg.answer(
            "Savollarni o'chirish (qaytarib bo'lmaydi!):\n"
            "/tozala_savollar hammasi ha - barcha fanlardagi hamma savollar\n"
            "/tozala_savollar 2 ha - faqat 2-fan savollari\n"
            "Talabalarning avvalgi natijalari o'chmaydi."
        )
    if which == "hammasi":
        n = db("SELECT COUNT(*) FROM questions", fetch=True)[0][0]
        db("DELETE FROM questions")
        return await msg.answer(f"Hamma savollar o'chirildi: {n} ta.")
    subject = parse_subject(which)
    n = db("SELECT COUNT(*) FROM questions WHERE subject=?", (subject,), fetch=True)[0][0]
    db("DELETE FROM questions WHERE subject=?", (subject,))
    await msg.answer(f"{SUBJECTS[subject]}: {n} ta savol o'chirildi.")


@dp.message(Command("natijalar"))
async def all_results(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    if command.args and command.args.strip():
        subject = parse_subject(command.args)
        if subject is None:
            return await msg.answer("Format: /natijalar fan_raqami (raqamsiz - hamma fan)")
        subjects_list = [subject]
    else:
        subjects_list = range(len(SUBJECTS))
    out = []
    for subject in subjects_list:
        rows = db(
            "SELECT a.user_id, u.name, u.grp, a.correct, a.total, a.percent "
            "FROM attempts a LEFT JOIN users u ON u.user_id = a.user_id "
            "WHERE a.subject=? AND a.finished=1 ORDER BY a.id",
            (subject,),
            fetch=True,
        )
        if not rows:
            continue
        per = {}
        for uid, name, grp, correct, total, percent in rows:
            d = per.setdefault(
                uid,
                {
                    "name": name or f"ID {uid}",
                    "grp": grp or "-",
                    "best": (percent, correct, total),
                    "n": 0,
                },
            )
            d["n"] += 1
            if percent > d["best"][0]:
                d["best"] = (percent, correct, total)
        out.append(f"{SUBJECTS[subject]} (eng yaxshi urinish)")
        for grp in sorted({d["grp"] for d in per.values()}):
            out.append(f"\n{grp}")
            members = sorted(
                (d for d in per.values() if d["grp"] == grp), key=lambda d: -d["best"][0]
            )
            for n, d in enumerate(members, start=1):
                pct, c, t = d["best"]
                out.append(f"{n}. {d['name']} - {pct:g}% ({c}/{t}), urinishlar: {d['n']}")
        out.append("")
    if not out:
        return await msg.answer("Hali hech kim test topshirmagan.")
    text = "\n".join(out)
    for i in range(0, len(text), 4000):
        await msg.answer(text[i : i + 4000])


# ---------- talabalar ro'yxati bo'yicha tasdiqlangan kirish ----------
ID_ATTEMPTS = {}  # {user_id: noto'g'ri urinishlar soni}


def claim_roster(uid, rid, name):
    db("UPDATE roster SET claimed_by=? WHERE id=?", (uid, rid))
    db(
        "UPDATE users SET roster_id=?, name=?, awaiting_name=0, pending_roster=NULL, "
        "chess_elo=COALESCE(chess_elo, 1000), checkers_elo=COALESCE(checkers_elo, 1000) "
        "WHERE user_id=?",
        (rid, name, uid),
    )


@dp.callback_query(F.data.startswith("me:"))
async def pick_roster(call: CallbackQuery):
    uid = call.from_user.id
    grp_now = user_group(uid)
    if not grp_now:
        return await call.answer("Avval /start orqali guruhingizni tanlang.", show_alert=True)
    rid = int(call.data.split(":", 1)[1])
    row = db(
        "SELECT grp, full_name, hemis_id, claimed_by FROM roster WHERE id=?", (rid,), fetch=True
    )
    if not row or row[0][0] != grp_now:
        return await call.answer("Bu ism sizning guruhingizda yo'q.", show_alert=True)
    grp, name, hemis_id, claimed = row[0]
    if claimed and claimed != uid:
        return await call.answer("Bu ism allaqachon band.", show_alert=True)
    if hemis_id:  # tasdiqlash uchun ID so'raymiz
        db("UPDATE users SET pending_roster=? WHERE user_id=?", (rid, uid))
        await call.answer()
        return await call.message.answer(
            f"{name}\nTasdiqlash uchun talaba ID raqamingizni yozing:"
        )
    claim_roster(uid, rid, name)
    await call.answer()
    await call.message.answer(
        f"Tasdiqlandi: {name}. Pastdagi tugmalardan foydalaning.", reply_markup=menu_kb()
    )


async def verify_roster_id(msg: Message, rid):
    uid = msg.from_user.id
    r = db("SELECT full_name, hemis_id, claimed_by FROM roster WHERE id=?", (rid,), fetch=True)
    if not r or (r[0][2] and r[0][2] != uid):
        db("UPDATE users SET pending_roster=NULL WHERE user_id=?", (uid,))
        return await msg.answer("Bu ism band yoki o'chirilgan. /start bosib qaytadan tanlang.")
    name, hemis_id, _ = r[0]
    if normalize(msg.text).replace(" ", "") == normalize(hemis_id or "").replace(" ", ""):
        claim_roster(uid, rid, name)
        ID_ATTEMPTS.pop(uid, None)
        return await msg.answer(
            f"Tasdiqlandi: {name}. Pastdagi tugmalardan foydalaning.", reply_markup=menu_kb()
        )
    ID_ATTEMPTS[uid] = ID_ATTEMPTS.get(uid, 0) + 1
    if ID_ATTEMPTS[uid] >= 5:
        db("UPDATE users SET pending_roster=NULL WHERE user_id=?", (uid,))
        ID_ATTEMPTS.pop(uid, None)
        return await msg.answer("Juda ko'p noto'g'ri urinish. /start bosib qaytadan boshlang.")
    await msg.answer("ID noto'g'ri. Qayta yozing yoki /start bosib boshqa ism tanlang.")


@dp.message(Command("qosh_talaba"))
async def add_roster(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    lines = [ln.strip() for ln in (command.args or "").splitlines() if ln.strip()]
    by_lower = {g.lower(): g for g in GROUPS}
    grp = by_lower.get(lines[0].lower()) if lines else None
    if grp is None or len(lines) < 2:
        return await msg.answer(
            "Format:\n/qosh_talaba ATI-AU-25\nAli Valiyev | 1234567\nVali Aliyev\n"
            "(birinchi qatorda guruh nomi; ID ixtiyoriy)"
        )
    added, dup = 0, 0
    for line in lines[1:]:
        name, _, hid = line.partition("|")
        name, hid = " ".join(name.split()), hid.strip()
        if len(name) < 3:
            continue
        if db(
            "SELECT 1 FROM roster WHERE grp=? AND lower(full_name)=lower(?)",
            (grp, name),
            fetch=True,
        ):
            dup += 1
            continue
        db(
            "INSERT INTO roster (grp, full_name, hemis_id) VALUES (?, ?, ?)",
            (grp, name, hid or None),
        )
        added += 1
    await msg.answer(
        f"{grp}: {added} ta talaba qo'shildi" + (f", {dup} tasi avvaldan bor edi." if dup else ".")
    )


@dp.message(Command("talabalar"))
async def list_roster(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    grp = (command.args or "").strip()
    if grp not in GROUPS:
        return await msg.answer("Format: /talabalar guruh_nomi (masalan: /talabalar ATI-AU-25)")
    rows = db(
        "SELECT id, full_name, claimed_by FROM roster WHERE grp=? ORDER BY full_name",
        (grp,),
        fetch=True,
    )
    if not rows:
        return await msg.answer("Bu guruh uchun ro'yxat yo'q.")
    lines = [f"{rid} | {n} | {'tasdiqlangan' if c else 'bo`sh'}" for rid, n, c in rows]
    done = sum(1 for r in rows if r[2])
    lines.append(f"\nJami: {len(rows)}, tasdiqlangan: {done}")
    for i in range(0, len(lines), 40):
        await msg.answer("\n".join(lines[i : i + 40]))


@dp.message(Command("bosat"))
async def release_roster(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    if not command.args or not command.args.strip().isdigit():
        return await msg.answer("Format: /bosat raqam (raqamni /talabalar dan oling)")
    rid = int(command.args.strip())
    db("UPDATE roster SET claimed_by=NULL WHERE id=?", (rid,))
    db("UPDATE users SET roster_id=NULL, name=NULL, pending_roster=NULL WHERE roster_id=?", (rid,))
    await msg.answer("Bo'shatildi: talaba qaytadan /start orqali ismini tanlashi mumkin.")


# ---------- imtihonlar va eslatmalar ----------
def fmt_date(d):
    return date.fromisoformat(d).strftime("%d.%m.%Y")


@dp.message(Command("imtihonlar"))
@dp.message(F.text == BTN_EXAMS)
async def exams_list(msg: Message):
    grp = user_group(msg.from_user.id)
    if not grp:
        return await msg.answer("Avval /start orqali guruhingizni tanlang.")
    rows = db(
        "SELECT id, subject, due, note FROM exams WHERE grp=? AND due>=? ORDER BY due",
        (grp, date.today().isoformat()),
        fetch=True,
    )
    if not rows:
        return await msg.answer("Yaqin imtihonlar yo'q.")
    is_admin = msg.from_user.id in ADMINS
    lines = []
    for eid, subject, due, note in rows:
        line = f"{subject}\nSana: {fmt_date(due)}" + (f"\n{note}" if note else "")
        lines.append(f"[{eid}] {line}" if is_admin else line)
    await msg.answer("\n\n".join(lines))


@dp.message(Command("qosh_imtihon"))
async def add_exam(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    try:
        parts = [p.strip() for p in (command.args or "").split("|")]
        if len(parts) == 3:
            parts.append("")
        grp, subject, due, note = parts
        date.fromisoformat(due)
        targets = GROUPS if grp.lower() == "hammasi" else [grp]
        assert subject and all(g in GROUPS for g in targets)
    except Exception:
        return await msg.answer(
            "Format: /qosh_imtihon guruh yoki hammasi | fan | YYYY-MM-DD | izoh (ixtiyoriy)"
        )
    for g in targets:
        db(
            "INSERT INTO exams (grp, subject, due, note) VALUES (?, ?, ?, ?)",
            (g, subject, due, note),
        )
    await msg.answer("Imtihon qo'shildi.")


@dp.message(Command("ochir_imtihon"))
async def delete_exam(msg: Message, command: CommandObject):
    if msg.from_user.id not in ADMINS:
        return await msg.answer("Bu buyruq faqat adminlar uchun.")
    if not command.args or not command.args.strip().isdigit():
        return await msg.answer("Format: /ochir_imtihon raqam (raqamni /imtihonlar dan oling)")
    db("DELETE FROM exams WHERE id=?", (int(command.args.strip()),))
    await msg.answer("Imtihon o'chirildi.")


async def send_reminders(bot: Bot):
    now = datetime.now(UZ_TZ)
    if now.hour < REMIND_HOUR:
        return
    today = now.date()
    items = []
    for hid, grp, subject, text, due in db(
        "SELECT id, grp, subject, text, due FROM homework", fetch=True
    ):
        if (date.fromisoformat(due) - today).days == 1:
            items.append(
                (f"hw:{hid}:1", grp, f"Eslatma: ertaga uy vazifasi muddati!\n\n{subject}\n{text}")
            )
    for eid, grp, subject, due, note in db(
        "SELECT id, grp, subject, due, note FROM exams", fetch=True
    ):
        days = (date.fromisoformat(due) - today).days
        if days in (1, 3):
            when = "ertaga" if days == 1 else "3 kundan keyin"
            items.append(
                (
                    f"ex:{eid}:{days}",
                    grp,
                    f"Eslatma: {when} imtihon!\n\n{subject}\nSana: {fmt_date(due)}"
                    + (f"\n{note}" if note else ""),
                )
            )
    for key, grp, text in items:
        if db("SELECT 1 FROM reminders_sent WHERE key=?", (key,), fetch=True):
            continue
        db("INSERT INTO reminders_sent (key) VALUES (?)", (key,))
        for (uid,) in db("SELECT user_id FROM users WHERE grp=?", (grp,), fetch=True):
            try:
                await bot.send_message(uid, text)
            except Exception:
                pass
            await asyncio.sleep(0.05)


async def reminder_loop(bot: Bot):
    while True:
        try:
            await send_reminders(bot)
        except Exception as e:
            print("Eslatma xatosi:", e)
        await asyncio.sleep(600)


# ======================================================================
# SHAXMAT VA SHASHKA O'YIN KLUBI (ALOHIDA BO'LIM + ONLAYN MINI ILOVA)
# ======================================================================
def initial_board_state(game_type):
    if game_type == "chess":
        # 8x8: katta harf = P1 (Oq / Moviy), kichik harf = P2 (Qora / Olovrang)
        board = [
            ["r", "n", "b", "q", "k", "b", "n", "r"],
            ["p", "p", "p", "p", "p", "p", "p", "p"],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["P", "P", "P", "P", "P", "P", "P", "P"],
            ["R", "N", "B", "Q", "K", "B", "N", "R"],
        ]
        return {
            "cells": board,
            "castling": {"K": True, "Q": True, "k": True, "q": True},
            "ep": None,  # [r, c] en-passant nishon katagi
            "inCheck": 0,
        }
    else:
        # Shashka 8x8: '1' = P1 oddiy, '1K' = P1 damka, '2' = P2 oddiy, '2K' = P2 damka
        board = [["" for _ in range(8)] for _ in range(8)]
        for r in range(8):
            for c in range(8):
                if (r + c) % 2 == 1:
                    if r < 3:
                        board[r][c] = "2"
                    elif r > 4:
                        board[r][c] = "1"
        return {
            "cells": board,
            "chainPos": None,  # ketma-ket urishda [r, c]
        }


def build_match_url(match_id, user_id):
    base_url = get_webapp_url()
    if not base_url:
        return ""
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}match={match_id}&uid={user_id}"


def games_hub_kb(uid):
    p = get_player_display(uid)
    rows = []
    if p and p["game_status"] == "playing" and p["active_match_id"]:
        url = build_match_url(p["active_match_id"], uid)
        if url:
            rows.append(
                [InlineKeyboardButton(text="🔥 Faol o'yinga qaytish", web_app=WebAppInfo(url=url))]
            )
        rows.append(
            [InlineKeyboardButton(text="🏳️ Faol o'yinda taslim bo'lish", callback_data="g:resign_chat")]
        )

    for g in GROUPS:
        rows.append(
            [InlineKeyboardButton(text=f"⚔️ Raqib tanlash — {g}", callback_data=f"g:grp:{g}")]
        )
    rows.append(
        [
            InlineKeyboardButton(text="🏆 Top Reyting", callback_data="g:top"),
            InlineKeyboardButton(text="🌟 Kun va Hafta o'yinchisi", callback_data="g:mvp"),
        ]
    )
    rows.append([InlineKeyboardButton(text="📊 Mening o'yin statistikam", callback_data="g:me")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def games_hub_text(uid):
    p = get_player_display(uid)
    status_map = {
        "free": "🟢 Bo'sh (o'yinga tayyor)",
        "invited": "🟡 Taklif jarayonida",
        "playing": "🔴 Hozir o'yinda",
    }
    st = status_map.get(p["game_status"], "🟢 Bo'sh")
    return (
        f"♟ **SHAXMAT VA SHASHKA KLUBI**\n\n"
        f"👤 O'yinchi: **{p['name']}** ({p['grp']})\n"
        f"♟ Shaxmat Elo: **{p['chess_elo']}**\n"
        f"⚪ Shashka Elo: **{p['checkers_elo']}**\n"
        f"📡 Holat: {st}\n\n"
        f"📌 **Qoidalar:**\n"
        f"• Boshlang'ich reyting: 1000 Elo\n"
        f"• G'alaba: +20 Elo | Mag'lubiyat: -15 Elo | Durrang: 0 Elo\n"
        f"• O'ynayotgan o'quvchiga taklif yuborilmaydi\n\n"
        f"Raqib tanlash uchun guruhni bosing:"
    )


async def ensure_game_profile(target):
    """Foydalanuvchi guruh va ismini kiritganini tekshiradi."""
    uid = target.from_user.id
    grp = user_group(uid)
    name = get_name(uid)
    if not grp or not name:
        msg_obj = target.message if isinstance(target, CallbackQuery) else target
        if isinstance(target, CallbackQuery):
            await target.answer("Avval /start orqali guruh va ismingizni tasdiqlang!", show_alert=True)
        await msg_obj.answer("O'yin klubiga kirish uchun avval /start bosib guruh va ismingizni tanlang.")
        return False
    db(
        "UPDATE users SET chess_elo=COALESCE(chess_elo, 1000), "
        "checkers_elo=COALESCE(checkers_elo, 1000), "
        "game_status=COALESCE(game_status, 'free') WHERE user_id=?",
        (uid,),
    )
    return True


@dp.message(Command("oyin"))
@dp.message(F.text == BTN_GAMES)
async def open_games_hub(msg: Message):
    if not await ensure_game_profile(msg):
        return
    uid = msg.from_user.id
    await msg.answer(games_hub_text(uid), reply_markup=games_hub_kb(uid), parse_mode="Markdown")


@dp.callback_query(F.data == "g:hub")
async def back_to_games_hub(call: CallbackQuery):
    if not await ensure_game_profile(call):
        return
    uid = call.from_user.id
    await call.answer()
    try:
        await call.message.edit_text(
            games_hub_text(uid), reply_markup=games_hub_kb(uid), parse_mode="Markdown"
        )
    except TelegramBadRequest:
        await call.message.answer(
            games_hub_text(uid), reply_markup=games_hub_kb(uid), parse_mode="Markdown"
        )


@dp.callback_query(F.data.startswith("g:grp:"))
async def list_group_opponents(call: CallbackQuery):
    if not await ensure_game_profile(call):
        return
    uid = call.from_user.id
    me = get_player_display(uid)
    if me["game_status"] != "free":
        return await call.answer(
            "⚠️ Siz hozir o'yindasiz yoki taklif kutyapsiz! Avval joriy jarayonni yakunlang.",
            show_alert=True,
        )

    grp = call.data.split(":", 2)[2]
    if grp not in GROUPS:
        return await call.answer()

    # Shu guruhdagi ro'yxatdan o'tgan barcha o'quvchilar (o'zidan tashqari)
    rows = db(
        """SELECT u.user_id, COALESCE(r.full_name, u.name) AS pname,
                  COALESCE(u.chess_elo, 1000), COALESCE(u.checkers_elo, 1000),
                  COALESCE(u.game_status, 'free')
           FROM users u
           LEFT JOIN roster r ON r.id = u.roster_id
           WHERE u.grp=? AND u.user_id != ? AND COALESCE(r.full_name, u.name) IS NOT NULL
           ORDER BY pname""",
        (grp, uid),
        fetch=True,
    )

    # Hali botga kirmagan rasmiy ro'yxatdagilar soni
    unclaimed = db(
        "SELECT COUNT(*) FROM roster WHERE grp=? AND claimed_by IS NULL", (grp,), fetch=True
    )[0][0]

    buttons = []
    for opp_id, pname, c_elo, ch_elo, st in rows:
        if st == "free":
            label = f"🟢 {pname} (♟{c_elo} | ⚪{ch_elo})"
            cb = f"g:opp:{opp_id}"
        elif st == "playing":
            label = f"🔴 {pname} — O'yinda"
            cb = "g:busy"
        else:
            label = f"🟡 {pname} — Taklif kutilmoqda"
            cb = "g:busy_inv"
        buttons.append([InlineKeyboardButton(text=label, callback_data=cb)])

    buttons.append([InlineKeyboardButton(text="🔄 Yangilash", callback_data=f"g:grp:{grp}")])
    buttons.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="g:hub")])

    header = f"📋 **{grp}** guruhi o'quvchilari:\n"
    if not rows:
        header += "\nBu guruhdan hali boshqa o'quvchilar botga kirmagan."
    else:
        header += "🟢 — Bo'sh (taklif yuborish mumkin)\n🔴 — Hozir o'yin o'ynamoqda\n"
    if unclaimed:
        header += f"\nℹ️ Ro'yxatdagi yana {unclaimed} nafar talaba hali botga kirmagan."

    await call.answer()
    try:
        await call.message.edit_text(
            header, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="Markdown"
        )
    except TelegramBadRequest:
        pass


@dp.callback_query(F.data == "g:busy")
async def alert_busy(call: CallbackQuery):
    await call.answer(
        "🔴 Bu o'quvchi hozir o'yin o'ynamoqda! O'yin tugamaguncha taklif yuborib bo'lmaydi.",
        show_alert=True,
    )


@dp.callback_query(F.data == "g:busy_inv")
async def alert_busy_inv(call: CallbackQuery):
    await call.answer(
        "🟡 Bu o'quvchiga hozirgina boshqa taklif yuborilgan. Biroz kuting.",
        show_alert=True,
    )


@dp.callback_query(F.data.startswith("g:opp:"))
async def pick_game_type(call: CallbackQuery):
    if not await ensure_game_profile(call):
        return
    uid = call.from_user.id
    opp_id = int(call.data.split(":", 2)[2])
    me = get_player_display(uid)
    opp = get_player_display(opp_id)

    if not opp or opp_id == uid:
        return await call.answer("Raqib topilmadi.", show_alert=True)
    if me["game_status"] != "free":
        return await call.answer("⚠️ Siz hozir band holatdasiz!", show_alert=True)
    if opp["game_status"] != "free":
        return await call.answer(
            "🔴 Kechirasiz, bu o'quvchi hozirgina o'yinga kirib ketdi!", show_alert=True
        )

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="♟ Shaxmat", callback_data=f"g:type:chess:{opp_id}"),
                InlineKeyboardButton(text="⚪ Shashka", callback_data=f"g:type:checkers:{opp_id}"),
            ],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"g:grp:{opp['grp']}")],
        ]
    )
    await call.answer()
    await call.message.edit_text(
        f"⚔️ Raqib: **{opp['name']}** ({opp['grp']})\n"
        f"♟ Shaxmat: {opp['chess_elo']} | ⚪ Shashka: {opp['checkers_elo']}\n\n"
        f"Qaysi o'yinga taklif qilasiz?",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data.startswith("g:type:"))
async def pick_game_time(call: CallbackQuery):
    if not await ensure_game_profile(call):
        return
    _, _, game_type, opp_id_str = call.data.split(":")
    opp_id = int(opp_id_str)
    opp = get_player_display(opp_id)
    if not opp or opp["game_status"] != "free":
        return await call.answer("🔴 Raqib hozir band!", show_alert=True)

    g_label = "♟ Shaxmat" if game_type == "chess" else "⚪ Shashka"
    time_btns = [
        InlineKeyboardButton(
            text=f"⏱ {m} daqiqa", callback_data=f"g:send:{game_type}:{m}:{opp_id}"
        )
        for m in GAME_TIME_OPTIONS
    ]
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            time_btns,
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"g:opp:{opp_id}")],
        ]
    )
    await call.answer()
    await call.message.edit_text(
        f"⚔️ Raqib: **{opp['name']}**\n"
        f"🎮 O'yin: **{g_label}**\n\n"
        f"Har bir o'yinchi uchun vaqtni tanlang:",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data.startswith("g:send:"))
async def send_game_invite(call: CallbackQuery, bot: Bot):
    if not await ensure_game_profile(call):
        return
    _, _, game_type, mins_str, opp_id_str = call.data.split(":")
    mins = int(mins_str)
    opp_id = int(opp_id_str)
    uid = call.from_user.id

    me = get_player_display(uid)
    opp = get_player_display(opp_id)
    if not opp or opp_id == uid:
        return await call.answer("Raqib topilmadi.", show_alert=True)
    if me["game_status"] != "free":
        return await call.answer("⚠️ Siz hozir band holatdasiz!", show_alert=True)
    if opp["game_status"] != "free":
        return await call.answer(
            "🔴 Bu o'quvchi hozir o'yin o'ynamoqda yoki boshqa taklifni ko'rmoqda!",
            show_alert=True,
        )

    # Ikkalasini vaqtincha 'invited' qilib belgilaymiz (bir vaqtda ikki taklif ketmasligi uchun)
    db("UPDATE users SET game_status='invited' WHERE user_id IN (?, ?)", (uid, opp_id))
    inv_id = db(
        "INSERT INTO game_invites (challenger_id, opponent_id, game_type, minutes, status, created_ts) "
        "VALUES (?, ?, ?, ?, 'pending', ?)",
        (uid, opp_id, game_type, mins, time.time()),
    )

    g_label = "♟ Shaxmat" if game_type == "chess" else "⚪ Shashka"
    c_elo = me["chess_elo"] if game_type == "chess" else me["checkers_elo"]

    opp_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Qabul qilish", callback_data=f"g:acc:{inv_id}"),
                InlineKeyboardButton(text="❌ Rad etish", callback_data=f"g:dec:{inv_id}"),
            ]
        ]
    )
    cancel_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Taklifni bekor qilish", callback_data=f"g:can:{inv_id}")]
        ]
    )

    try:
        sent_opp = await bot.send_message(
            opp_id,
            f"⚔️ **O'YINGA TAKLIF!**\n\n"
            f"👤 Taklif qiluvchi: **{me['name']}** ({me['grp']})\n"
            f"📊 Reytingi: **{c_elo} Elo**\n"
            f"🎮 O'yin turi: **{g_label}**\n"
            f"⏱ Vaqt: **{mins} daqiqa**\n\n"
            f"⏳ Javob berish uchun {INVITE_TIMEOUT_SEC} soniya vaqtingiz bor:",
            reply_markup=opp_kb,
            parse_mode="Markdown",
        )
        db(
            "UPDATE game_invites SET chat_id=?, msg_id=? WHERE id=?",
            (opp_id, sent_opp.message_id, inv_id),
        )
    except Exception:
        db("UPDATE game_invites SET status='cancelled' WHERE id=?", (inv_id,))
        db("UPDATE users SET game_status='free' WHERE user_id IN (?, ?)", (uid, opp_id))
        return await call.answer("Raqibga xabar yuborib bo'lmadi (botni bloklagan).", show_alert=True)

    await call.answer("Taklif yuborildi!")
    await call.message.edit_text(
        f"📨 **Taklif yuborildi!**\n\n"
        f"👤 Raqib: **{opp['name']}** ({opp['grp']})\n"
        f"🎮 O'yin: **{g_label}** ({mins} daqiqa)\n"
        f"⏳ Raqib javobini kuting ({INVITE_TIMEOUT_SEC} soniya)...",
        reply_markup=cancel_kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data.startswith("g:can:"))
async def cancel_game_invite(call: CallbackQuery, bot: Bot):
    inv_id = int(call.data.split(":", 2)[2])
    rows = db(
        "SELECT challenger_id, opponent_id, status, chat_id, msg_id FROM game_invites WHERE id=?",
        (inv_id,),
        fetch=True,
    )
    if not rows or rows[0][0] != call.from_user.id:
        return await call.answer()
    cid, oid, st, chat_id, msg_id = rows[0]
    if st != "pending":
        return await call.answer("Taklif allaqachon yakunlangan.", show_alert=True)

    db("UPDATE game_invites SET status='cancelled' WHERE id=?", (inv_id,))
    db("UPDATE users SET game_status='free' WHERE user_id IN (?, ?)", (cid, oid))
    await call.answer("Taklif bekor qilindi.")
    await call.message.edit_text(
        "❌ Taklif bekor qilindi.", reply_markup=games_hub_kb(cid)
    )
    if chat_id and msg_id:
        try:
            await bot.edit_message_text(
                "ℹ️ Raqib taklifni bekor qildi.", chat_id=chat_id, message_id=msg_id
            )
        except Exception:
            pass


@dp.callback_query(F.data.startswith("g:dec:"))
async def decline_game_invite(call: CallbackQuery, bot: Bot):
    inv_id = int(call.data.split(":", 2)[2])
    rows = db(
        "SELECT challenger_id, opponent_id, status FROM game_invites WHERE id=?",
        (inv_id,),
        fetch=True,
    )
    if not rows or rows[0][1] != call.from_user.id:
        return await call.answer()
    cid, oid, st = rows[0]
    if st != "pending":
        return await call.answer("Taklif muddati tugagan yoki bekor qilingan.", show_alert=True)

    db("UPDATE game_invites SET status='declined' WHERE id=?", (inv_id,))
    db("UPDATE users SET game_status='free' WHERE user_id IN (?, ?)", (cid, oid))
    opp = get_player_display(oid)
    await call.answer("Taklif rad etildi.")
    await call.message.edit_text("❌ Siz o'yin taklifini rad etdingiz.")
    try:
        await bot.send_message(
            cid,
            f"❌ **{opp['name']}** o'yin taklifingizni rad etdi.",
            reply_markup=games_hub_kb(cid),
            parse_mode="Markdown",
        )
    except Exception:
        pass


@dp.callback_query(F.data.startswith("g:acc:"))
async def accept_game_invite(call: CallbackQuery, bot: Bot):
    inv_id = int(call.data.split(":", 2)[2])
    rows = db(
        "SELECT challenger_id, opponent_id, game_type, minutes, status FROM game_invites WHERE id=?",
        (inv_id,),
        fetch=True,
    )
    if not rows or rows[0][1] != call.from_user.id:
        return await call.answer()
    cid, oid, game_type, mins, st = rows[0]
    if st != "pending":
        return await call.answer("Taklif muddati tugagan yoki bekor qilingan.", show_alert=True)

    webapp_base = get_webapp_url()
    if not webapp_base:
        db("UPDATE game_invites SET status='cancelled' WHERE id=?", (inv_id,))
        db("UPDATE users SET game_status='free' WHERE user_id IN (?, ?)", (cid, oid))
        await call.answer("Mini ilova manzili sozlanmagan!", show_alert=True)
        return await call.message.edit_text(
            "⚠️ Serverda mini-ilova manzili (`WEBAPP_URL`) ulanmagan.\n\n"
            "Admin Render'da servisni **Web Service** qilib yoqishi yoki botga "
            "`/set_url https://sizning-saytingiz.onrender.com/game` buyrug'ini yuborishi kerak.",
            parse_mode="Markdown",
        )

    # Ranglarni tasodifiy taqsimlaymiz: P1 (Oq/Moviy) birinchi yuradi
    players = [cid, oid]
    random.shuffle(players)
    p1_id, p2_id = players[0], players[1]

    state = initial_board_state(game_type)
    now_ts = time.time()
    sec = float(mins * 60)

    db("UPDATE game_invites SET status='accepted' WHERE id=?", (inv_id,))
    match_id = db(
        """INSERT INTO game_matches
           (game_type, p1_id, p2_id, minutes, p1_time, p2_time, turn, board_json,
            last_move_json, move_count, draw_offer_by, status, last_tick_ts, created_at)
           VALUES (?, ?, ?, ?, ?, ?, 1, ?, 'null', 0, 0, 'active', ?, ?)""",
        (
            game_type,
            p1_id,
            p2_id,
            mins,
            sec,
            sec,
            json.dumps(state),
            now_ts,
            datetime.now(UZ_TZ).isoformat(timespec="seconds"),
        ),
    )
    db(
        "UPDATE users SET game_status='playing', active_match_id=? WHERE user_id IN (?, ?)",
        (match_id, p1_id, p2_id),
    )

    p1 = get_player_display(p1_id)
    p2 = get_player_display(p2_id)
    g_label = "♟ Shaxmat" if game_type == "chess" else "⚪ Shashka"

    url_p1 = build_match_url(match_id, p1_id)
    url_p2 = build_match_url(match_id, p2_id)

    kb_p1 = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔥 O'yin doskasiga kirish", web_app=WebAppInfo(url=url_p1))]
        ]
    )
    kb_p2 = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔥 O'yin doskasiga kirish", web_app=WebAppInfo(url=url_p2))]
        ]
    )

    msg_p1 = (
        f"🎮 **O'YIN BOSHLANDI! (#{match_id})**\n\n"
        f"🎲 O'yin: **{g_label}** ({mins} daqiqa)\n"
        f"🔵 Siz (1-yurish): **{p1['name']}**\n"
        f"🟠 Raqib: **{p2['name']}** ({p2['grp']})\n\n"
        f"Pastdagi tugma orqali onlayn doskani oching:"
    )
    msg_p2 = (
        f"🎮 **O'YIN BOSHLANDI! (#{match_id})**\n\n"
        f"🎲 O'yin: **{g_label}** ({mins} daqiqa)\n"
        f"🔵 1-yurish: **{p1['name']}** ({p1['grp']})\n"
        f"🟠 Siz: **{p2['name']}**\n\n"
        f"Pastdagi tugma orqali onlayn doskani oching:"
    )

    await call.answer("O'yin boshlandi!")
    if call.from_user.id == p1_id:
        await call.message.edit_text(msg_p1, reply_markup=kb_p1, parse_mode="Markdown")
        await bot.send_message(p2_id, msg_p2, reply_markup=kb_p2, parse_mode="Markdown")
    else:
        await call.message.edit_text(msg_p2, reply_markup=kb_p2, parse_mode="Markdown")
        await bot.send_message(p1_id, msg_p1, reply_markup=kb_p1, parse_mode="Markdown")


@dp.callback_query(F.data == "g:resign_chat")
async def resign_from_chat(call: CallbackQuery, bot: Bot):
    uid = call.from_user.id
    p = get_player_display(uid)
    if not p or p["game_status"] != "playing" or not p["active_match_id"]:
        return await call.answer("Faol o'yin topilmadi.", show_alert=True)
    mid = p["active_match_id"]
    m = db("SELECT p1_id, p2_id, status FROM game_matches WHERE id=?", (mid,), fetch=True)
    if not m or m[0][2] != "active":
        db("UPDATE users SET game_status='free', active_match_id=NULL WHERE user_id=?", (uid,))
        return await call.answer("O'yin allaqachon tugagan.", show_alert=True)
    p1_id, p2_id, _ = m[0]
    winner_id = p2_id if uid == p1_id else p1_id
    finalize_match(mid, winner_id, "Raqib taslim bo'ldi")
    await call.answer("Siz taslim bo'ldingiz.")
    await notify_match_finished(bot, mid)
    await call.message.edit_text(
        games_hub_text(uid), reply_markup=games_hub_kb(uid), parse_mode="Markdown"
    )


@dp.callback_query(F.data == "g:top")
async def show_top_ratings(call: CallbackQuery):
    chess_rows = db(
        """SELECT COALESCE(r.full_name, u.name), COALESCE(u.grp, '-'),
                  COALESCE(u.chess_elo, 1000), COALESCE(u.chess_wins, 0), COALESCE(u.chess_losses, 0)
           FROM users u LEFT JOIN roster r ON r.id = u.roster_id
           WHERE COALESCE(r.full_name, u.name) IS NOT NULL
           ORDER BY chess_elo DESC, chess_wins DESC LIMIT 10""",
        fetch=True,
    )
    checkers_rows = db(
        """SELECT COALESCE(r.full_name, u.name), COALESCE(u.grp, '-'),
                  COALESCE(u.checkers_elo, 1000), COALESCE(u.checkers_wins, 0), COALESCE(u.checkers_losses, 0)
           FROM users u LEFT JOIN roster r ON r.id = u.roster_id
           WHERE COALESCE(r.full_name, u.name) IS NOT NULL
           ORDER BY checkers_elo DESC, checkers_wins DESC LIMIT 10""",
        fetch=True,
    )
    medals = ["🥇", "🥈", "🥉"]

    lines = ["🏆 **TOP REYTING JADVALI**\n", "♟ **SHAXMAT TOP-10:**"]
    for i, (name, grp, elo, w, l) in enumerate(chess_rows):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{prefix} {name} ({grp}) — **{elo}** ({w}G'/{l}M)")

    lines.append("\n⚪ **SHASHKA TOP-10:**")
    for i, (name, grp, elo, w, l) in enumerate(checkers_rows):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{prefix} {name} ({grp}) — **{elo}** ({w}G'/{l}M)")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Orqaga", callback_data="g:hub")]]
    )
    await call.answer()
    try:
        await call.message.edit_text("\n".join(lines), reply_markup=kb, parse_mode="Markdown")
    except TelegramBadRequest:
        pass


@dp.callback_query(F.data == "g:mvp")
async def show_mvp_players(call: CallbackQuery):
    t_key = today_key()
    w_key = week_key()

    daily_rows = db(
        """SELECT COALESCE(r.full_name, u.name), COALESCE(u.grp, '-'),
                  u.daily_elo, u.daily_wins
           FROM users u LEFT JOIN roster r ON r.id = u.roster_id
           WHERE u.daily_date=? AND u.daily_elo > 0
           ORDER BY u.daily_elo DESC, u.daily_wins DESC LIMIT 3""",
        (t_key,),
        fetch=True,
    )
    weekly_rows = db(
        """SELECT COALESCE(r.full_name, u.name), COALESCE(u.grp, '-'),
                  u.weekly_elo, u.weekly_wins
           FROM users u LEFT JOIN roster r ON r.id = u.roster_id
           WHERE u.weekly_key=? AND u.weekly_elo > 0
           ORDER BY u.weekly_elo DESC, u.weekly_wins DESC LIMIT 3""",
        (w_key,),
        fetch=True,
    )

    lines = ["🌟 **KUN VA HAFTA O'YINCHISI**\n"]
    lines.append(f"☀️ **Kun o'yinchisi ({t_key}):**")
    if daily_rows:
        for i, (name, grp, delo, dwins) in enumerate(daily_rows, 1):
            badge = "👑" if i == 1 else f"{i}."
            lines.append(f"{badge} **{name}** ({grp}) — +{delo} Elo ({dwins} g'alaba)")
    else:
        lines.append("Hali bugun o'yinlar yakunlanmagan.")

    lines.append(f"\n🔥 **Hafta o'yinchisi ({w_key}):**")
    if weekly_rows:
        for i, (name, grp, welo, wwins) in enumerate(weekly_rows, 1):
            badge = "🏆" if i == 1 else f"{i}."
            lines.append(f"{badge} **{name}** ({grp}) — +{welo} Elo ({wwins} g'alaba)")
    else:
        lines.append("Hali bu hafta o'yinlar yakunlanmagan.")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Orqaga", callback_data="g:hub")]]
    )
    await call.answer()
    try:
        await call.message.edit_text("\n".join(lines), reply_markup=kb, parse_mode="Markdown")
    except TelegramBadRequest:
        pass


@dp.callback_query(F.data == "g:me")
async def show_my_game_stats(call: CallbackQuery):
    uid = call.from_user.id
    rows = db(
        """SELECT COALESCE(r.full_name, u.name), COALESCE(u.grp, '-'),
                  COALESCE(u.chess_elo, 1000), COALESCE(u.chess_wins, 0),
                  COALESCE(u.chess_losses, 0), COALESCE(u.chess_draws, 0),
                  COALESCE(u.checkers_elo, 1000), COALESCE(u.checkers_wins, 0),
                  COALESCE(u.checkers_losses, 0), COALESCE(u.checkers_draws, 0)
           FROM users u LEFT JOIN roster r ON r.id = u.roster_id
           WHERE u.user_id=?""",
        (uid,),
        fetch=True,
    )
    if not rows:
        return await call.answer()
    name, grp, ce, cw, cl, cd, ke, kw, kl, kd = rows[0]
    text = (
        f"📊 **SHAXSIY O'YIN STATISTIKASI**\n\n"
        f"👤 **{name}** ({grp})\n\n"
        f"♟ **Shaxmat:**\n"
        f"• Reyting: **{ce} Elo**\n"
        f"• G'alaba: {cw} | Mag'lubiyat: {cl} | Durrang: {cd}\n\n"
        f"⚪ **Shashka:**\n"
        f"• Reyting: **{ke} Elo**\n"
        f"• G'alaba: {kw} | Mag'lubiyat: {kl} | Durrang: {kd}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Orqaga", callback_data="g:hub")]]
    )
    await call.answer()
    try:
        await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    except TelegramBadRequest:
        pass


# ---------- O'yin yakunlash, Elo hisoblash va Fon nazorati ----------
def finalize_match(match_id, winner_id, reason):
    """O'yinni yakunlaydi, Elo ballarini (+20 / -15 / 0) yangilaydi va o'yinchilarni bo'shatadi."""
    rows = db(
        "SELECT game_type, p1_id, p2_id, status FROM game_matches WHERE id=?",
        (match_id,),
        fetch=True,
    )
    if not rows or rows[0][3] != "active":
        return False

    game_type, p1_id, p2_id, _ = rows[0]
    elo_col = "chess_elo" if game_type == "chess" else "checkers_elo"
    win_col = "chess_wins" if game_type == "chess" else "checkers_wins"
    loss_col = "chess_losses" if game_type == "chess" else "checkers_losses"
    draw_col = "chess_draws" if game_type == "chess" else "checkers_draws"

    refresh_player_period_counters(p1_id)
    refresh_player_period_counters(p2_id)

    if winner_id == 0:
        # Durrang: Elo o'zgarmaydi
        delta_p1, delta_p2 = 0, 0
        db(f"UPDATE users SET {draw_col} = COALESCE({draw_col}, 0) + 1 WHERE user_id IN (?, ?)", (p1_id, p2_id))
    else:
        loser_id = p2_id if winner_id == p1_id else p1_id
        delta_p1 = ELO_WIN if winner_id == p1_id else -ELO_LOSS
        delta_p2 = ELO_WIN if winner_id == p2_id else -ELO_LOSS

        db(
            f"""UPDATE users SET
                {elo_col} = COALESCE({elo_col}, 1000) + ?,
                {win_col} = COALESCE({win_col}, 0) + 1,
                daily_elo = COALESCE(daily_elo, 0) + ?,
                daily_wins = COALESCE(daily_wins, 0) + 1,
                weekly_elo = COALESCE(weekly_elo, 0) + ?,
                weekly_wins = COALESCE(weekly_wins, 0) + 1
                WHERE user_id=?""",
            (ELO_WIN, ELO_WIN, ELO_WIN, winner_id),
        )
        db(
            f"""UPDATE users SET
                {elo_col} = MAX(0, COALESCE({elo_col}, 1000) - ?),
                {loss_col} = COALESCE({loss_col}, 0) + 1
                WHERE user_id=?""",
            (ELO_LOSS, loser_id),
        )

    db(
        """UPDATE game_matches SET
           status='finished', winner_id=?, finish_reason=?,
           elo_delta_p1=?, elo_delta_p2=?, draw_offer_by=0
           WHERE id=?""",
        (winner_id, reason, delta_p1, delta_p2, match_id),
    )
    db(
        "UPDATE users SET game_status='free', active_match_id=NULL WHERE user_id IN (?, ?)",
        (p1_id, p2_id),
    )
    return True


async def notify_match_finished(bot: Bot, match_id):
    rows = db(
        """SELECT game_type, p1_id, p2_id, winner_id, finish_reason, elo_delta_p1, elo_delta_p2
           FROM game_matches WHERE id=?""",
        (match_id,),
        fetch=True,
    )
    if not rows:
        return
    game_type, p1_id, p2_id, winner_id, reason, d1, d2 = rows[0]
    p1 = get_player_display(p1_id)
    p2 = get_player_display(p2_id)
    if not p1 or not p2:
        return
    g_label = "♟ Shaxmat" if game_type == "chess" else "⚪ Shashka"

    for uid, me, opp, delta in ((p1_id, p1, p2, d1), (p2_id, p2, p1, d2)):
        new_elo = me["chess_elo"] if game_type == "chess" else me["checkers_elo"]
        if winner_id == 0:
            headline = "🤝 **DURRANG!**"
            delta_txt = "0 Elo"
        elif winner_id == uid:
            headline = "🏆 **G'ALABA!**"
            delta_txt = f"+{delta} Elo"
        else:
            headline = "😔 **MAG'LUBIYAT**"
            delta_txt = f"{delta} Elo"

        text = (
            f"{headline}\n\n"
            f"🎮 O'yin: **{g_label}** (#{match_id})\n"
            f"👤 Raqib: **{opp['name']}** ({opp['grp']})\n"
            f"📌 Sabab: {reason}\n"
            f"📈 Natija: **{delta_txt}** (Joriy reyting: **{new_elo} Elo**)"
        )
        try:
            await bot.send_message(uid, text, reply_markup=games_hub_kb(uid), parse_mode="Markdown")
        except Exception:
            pass


async def game_watchdog_loop(bot: Bot):
    """Taklif taymerlari va o'yin vaqtini fonda avtomatik nazorat qiladi."""
    while True:
        try:
            now = time.time()
            # 1) 60 soniyadan oshgan takliflarni bekor qilish
            expired = db(
                "SELECT id, challenger_id, opponent_id, chat_id, msg_id "
                "FROM game_invites WHERE status='pending' AND ? - created_ts >= ?",
                (now, INVITE_TIMEOUT_SEC),
                fetch=True,
            )
            for inv_id, cid, oid, chat_id, msg_id in expired:
                db("UPDATE game_invites SET status='expired' WHERE id=?", (inv_id,))
                db("UPDATE users SET game_status='free' WHERE user_id IN (?, ?)", (cid, oid))
                if chat_id and msg_id:
                    try:
                        await bot.edit_message_text(
                            "⌛ Taklif muddati (60 soniya) tugadi.",
                            chat_id=chat_id,
                            message_id=msg_id,
                        )
                    except Exception:
                        pass
                try:
                    await bot.send_message(
                        cid,
                        "⌛ Yuborilgan o'yin taklifiga 60 soniya ichida javob berilmadi.",
                        reply_markup=games_hub_kb(cid),
                    )
                except Exception:
                    pass

            # 2) Faol o'yinlarda vaqt tugashini tekshirish
            active = db(
                "SELECT id, p1_id, p2_id, p1_time, p2_time, turn, last_tick_ts "
                "FROM game_matches WHERE status='active'",
                fetch=True,
            )
            for mid, p1_id, p2_id, t1, t2, turn, last_ts in active:
                elapsed = max(0.0, now - (last_ts or now))
                rem1 = t1 - elapsed if turn == 1 else t1
                rem2 = t2 - elapsed if turn == 2 else t2
                if rem1 <= 0:
                    db("UPDATE game_matches SET p1_time=0 WHERE id=?", (mid,))
                    if finalize_match(mid, p2_id, "Vaqt tugadi"):
                        await notify_match_finished(bot, mid)
                elif rem2 <= 0:
                    db("UPDATE game_matches SET p2_time=0 WHERE id=?", (mid,))
                    if finalize_match(mid, p1_id, "Vaqt tugadi"):
                        await notify_match_finished(bot, mid)
        except Exception as e:
            print("O'yin nazoratchi xatosi:", e)
        await asyncio.sleep(2)


# ---------- O'yin Mini Ilovasi uchun Web + API Server (aiohttp) ----------
def serialize_match(match_id):
    rows = db(
        """SELECT id, game_type, p1_id, p2_id, minutes, p1_time, p2_time, turn,
                  board_json, last_move_json, move_count, draw_offer_by, status,
                  winner_id, finish_reason, elo_delta_p1, elo_delta_p2, last_tick_ts
           FROM game_matches WHERE id=?""",
        (match_id,),
        fetch=True,
    )
    if not rows:
        return None
    (
        mid, game_type, p1_id, p2_id, mins, t1, t2, turn,
        b_json, lm_json, mcount, draw_by, status,
        winner_id, reason, d1, d2, last_ts,
    ) = rows[0]

    now = time.time()
    if status == "active":
        elapsed = max(0.0, now - (last_ts or now))
        if turn == 1:
            t1 = max(0.0, t1 - elapsed)
        else:
            t2 = max(0.0, t2 - elapsed)

    p1 = get_player_display(p1_id) or {"user_id": p1_id, "name": "1-o'yinchi", "grp": "-", "chess_elo": 1000, "checkers_elo": 1000}
    p2 = get_player_display(p2_id) or {"user_id": p2_id, "name": "2-o'yinchi", "grp": "-", "chess_elo": 1000, "checkers_elo": 1000}
    elo_key = "chess_elo" if game_type == "chess" else "checkers_elo"

    return {
        "id": mid,
        "game_type": game_type,
        "minutes": mins,
        "p1": {"id": p1_id, "name": p1["name"], "grp": p1["grp"], "elo": p1[elo_key]},
        "p2": {"id": p2_id, "name": p2["name"], "grp": p2["grp"], "elo": p2[elo_key]},
        "p1_time": round(t1, 1),
        "p2_time": round(t2, 1),
        "turn": turn,
        "board": json.loads(b_json),
        "last_move": json.loads(lm_json) if lm_json else None,
        "move_count": mcount,
        "draw_offer_by": draw_by,
        "status": status,
        "winner_id": winner_id,
        "finish_reason": reason,
        "elo_delta_p1": d1,
        "elo_delta_p2": d2,
    }


async def start_web_server(bot: Bot):
    app = web.Application()

    async def health(request):
        return web.Response(text="OK")

    async def serve_game(request):
        if os.path.isfile(GAME_HTML_PATH):
            return web.FileResponse(GAME_HTML_PATH)
        return web.Response(text="game.html fayli topilmadi!", status=404)

    async def api_get_match(request):
        mid = int(request.match_info["match_id"])
        data = serialize_match(mid)
        if not data:
            return web.json_response({"ok": False, "error": "O'yin topilmadi"}, status=404)
        # Agar vaqt tugagan bo'lsa darhol yakunlaymiz
        if data["status"] == "active":
            if data["p1_time"] <= 0:
                db("UPDATE game_matches SET p1_time=0 WHERE id=?", (mid,))
                if finalize_match(mid, data["p2"]["id"], "Vaqt tugadi"):
                    asyncio.create_task(notify_match_finished(bot, mid))
                data = serialize_match(mid)
            elif data["p2_time"] <= 0:
                db("UPDATE game_matches SET p2_time=0 WHERE id=?", (mid,))
                if finalize_match(mid, data["p1"]["id"], "Vaqt tugadi"):
                    asyncio.create_task(notify_match_finished(bot, mid))
                data = serialize_match(mid)
        return web.json_response({"ok": True, "match": data})

    async def api_post_move(request):
        mid = int(request.match_info["match_id"])
        body = await request.json()
        uid = int(body.get("uid", 0))
        rows = db(
            "SELECT p1_id, p2_id, p1_time, p2_time, turn, move_count, status, last_tick_ts "
            "FROM game_matches WHERE id=?",
            (mid,),
            fetch=True,
        )
        if not rows:
            return web.json_response({"ok": False, "error": "O'yin topilmadi"}, status=404)
        p1_id, p2_id, t1, t2, turn, mcount, status, last_ts = rows[0]
        if status != "active":
            return web.json_response({"ok": False, "error": "O'yin yakunlangan"})

        expected_uid = p1_id if turn == 1 else p2_id
        if uid != expected_uid:
            return web.json_response({"ok": False, "error": "Hozir sizning navbatingiz emas"})

        now = time.time()
        elapsed = max(0.0, now - (last_ts or now))
        if turn == 1:
            t1 = max(0.0, t1 - elapsed)
            if t1 <= 0:
                db("UPDATE game_matches SET p1_time=0 WHERE id=?", (mid,))
                if finalize_match(mid, p2_id, "Vaqt tugadi"):
                    asyncio.create_task(notify_match_finished(bot, mid))
                return web.json_response({"ok": True, "match": serialize_match(mid)})
        else:
            t2 = max(0.0, t2 - elapsed)
            if t2 <= 0:
                db("UPDATE game_matches SET p2_time=0 WHERE id=?", (mid,))
                if finalize_match(mid, p1_id, "Vaqt tugadi"):
                    asyncio.create_task(notify_match_finished(bot, mid))
                return web.json_response({"ok": True, "match": serialize_match(mid)})

        new_board = body.get("board")
        last_move = body.get("last_move")
        next_turn = int(body.get("next_turn", 2 if turn == 1 else 1))
        game_over = body.get("game_over")  # None yoki {"winner": 0|1|2, "reason": "..."}

        db(
            """UPDATE game_matches SET
               p1_time=?, p2_time=?, turn=?, board_json=?, last_move_json=?,
               move_count=?, draw_offer_by=0, last_tick_ts=?
               WHERE id=?""",
            (
                t1,
                t2,
                next_turn,
                json.dumps(new_board),
                json.dumps(last_move),
                mcount + 1,
                now,
                mid,
            ),
        )

        if game_over:
            w_num = int(game_over.get("winner", 0))
            winner_id = p1_id if w_num == 1 else (p2_id if w_num == 2 else 0)
            reason = str(game_over.get("reason", "O'yin yakunlandi"))[:80]
            if finalize_match(mid, winner_id, reason):
                asyncio.create_task(notify_match_finished(bot, mid))

        return web.json_response({"ok": True, "match": serialize_match(mid)})

    async def api_post_action(request):
        mid = int(request.match_info["match_id"])
        body = await request.json()
        uid = int(body.get("uid", 0))
        action = body.get("action", "")

        rows = db(
            "SELECT p1_id, p2_id, draw_offer_by, status FROM game_matches WHERE id=?",
            (mid,),
            fetch=True,
        )
        if not rows:
            return web.json_response({"ok": False, "error": "O'yin topilmadi"}, status=404)
        p1_id, p2_id, draw_by, status = rows[0]
        if status != "active" or uid not in (p1_id, p2_id):
            return web.json_response({"ok": False, "error": "Ruxsat etilmagan amal"})

        me_num = 1 if uid == p1_id else 2
        opp_id = p2_id if uid == p1_id else p1_id

        if action == "resign":
            if finalize_match(mid, opp_id, "Raqib taslim bo'ldi"):
                asyncio.create_task(notify_match_finished(bot, mid))
        elif action == "offer_draw":
            db("UPDATE game_matches SET draw_offer_by=? WHERE id=?", (me_num, mid))
        elif action == "accept_draw":
            if draw_by and draw_by != me_num:
                if finalize_match(mid, 0, "O'zaro kelishuv (Durrang)"):
                    asyncio.create_task(notify_match_finished(bot, mid))
        elif action == "decline_draw":
            db("UPDATE game_matches SET draw_offer_by=0 WHERE id=?", (mid,))

        return web.json_response({"ok": True, "match": serialize_match(mid)})

    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    app.router.add_get("/game", serve_game)
    app.router.add_get("/api/match/{match_id}", api_get_match)
    app.router.add_post("/api/match/{match_id}/move", api_post_move)
    app.router.add_post("/api/match/{match_id}/action", api_post_action)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"Web/Mini-App server ishga tushdi: http://0.0.0.0:{PORT}/game")
    return runner


# ---------- matnli xabarlar: ism-familiya va yozma javoblar (eng oxirgi handler bo'lishi kerak) ----------
@dp.message(F.text & ~F.text.startswith("/"))
async def text_input(msg: Message):
    uid = msg.from_user.id
    rows = db("SELECT awaiting_name, pending_roster FROM users WHERE user_id=?", (uid,), fetch=True)
    if rows and rows[0][1]:  # talaba ID raqami kutilmoqda
        return await verify_roster_id(msg, rows[0][1])
    if rows and rows[0][0]:  # ism-familiya kutilmoqda
        name = " ".join(msg.text.split())[:60]
        if len(name) < 3:
            return await msg.answer("Iltimos, ism-familiyangizni to'liq yozing.")
        db("UPDATE users SET name=?, awaiting_name=0 WHERE user_id=?", (name, uid))
        return await msg.answer(
            f"Rahmat, {name}! Pastdagi tugmalardan foydalaning.", reply_markup=menu_kb()
        )
    # yozma javobli savol kutilyaptimi?
    att = db(
        "SELECT id, subject, qids, idx, correct, total, created FROM attempts "
        "WHERE user_id=? AND finished=0 ORDER BY id DESC LIMIT 1",
        (uid,),
        fetch=True,
    )
    if not att:
        return
    aid, subject, qids_json, idx, correct, total, created = att[0]
    if (datetime.now() - datetime.fromisoformat(created)).total_seconds() > ATTEMPT_TIMEOUT:
        return
    qids = json.loads(qids_json)
    if idx >= len(qids):
        return
    q = db("SELECT options, qtype FROM questions WHERE id=?", (qids[idx],), fetch=True)
    if q and q[0][1] != "text":
        return
    if q and is_correct_text(msg.text, json.loads(q[0][0])):
        correct += 1
    idx += 1
    db("UPDATE attempts SET idx=?, correct=? WHERE id=?", (idx, correct, aid))
    await ask_next(msg.answer, aid, subject, qids, idx, correct, total)


async def main():
    init_db()
    bot = Bot(TOKEN)
    web_runner = await start_web_server(bot)
    reminders = asyncio.create_task(reminder_loop(bot))
    watchdog = asyncio.create_task(game_watchdog_loop(bot))
    try:
        await dp.start_polling(bot)
    finally:
        reminders.cancel()
        watchdog.cancel()
        await web_runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
# ready for github & render
