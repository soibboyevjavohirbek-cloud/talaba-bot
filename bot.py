import asyncio
import json
import logging
import os
import random
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

# =====================================================================
# SOZLAMALAR (Kerak bo'lsa shu yerdan tahrirlashingiz mumkin)
# =====================================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "BU_YERGA_BOT_TOKENNI_QOYING")
WEBAPP_URL = os.getenv("RENDER_EXTERNAL_URL", "https://localhost:10000").rstrip("/")
PORT = int(os.getenv("PORT", "10000"))

GROUPS = ["1-guruh", "2-guruh"]

SCHEDULE = {
    "1-guruh": {
        0: ["1. Matematik analiz (08:30)", "2. Algoritmik tillar va dasturlash (10:00)", "3. Umumiy pedagogika (11:30)"],
        1: ["1. Differensial tenglamalar (08:30)", "2. Dasturlash amaliyoti (10:00)"],
        2: ["1. Matematik analiz (08:30)", "2. Umumiy pedagogika (10:00)", "3. Ingliz tili (11:30)"],
        3: ["1. Differensial tenglamalar (08:30)", "2. Algoritmik tillar va dasturlash (10:00)"],
        4: ["1. Matematik analiz amaliyot (08:30)", "2. Differensial tenglamalar amaliyot (10:00)"],
        5: ["1. Kuratorlik soati / Mustaqil ish (09:00)"],
    },
    "2-guruh": {
        0: ["1. Differensial tenglamalar (08:30)", "2. Matematik analiz (10:00)"],
        1: ["1. Algoritmik tillar va dasturlash (08:30)", "2. Umumiy pedagogika (10:00)", "3. Ingliz tili (11:30)"],
        2: ["1. Differensial tenglamalar (08:30)", "2. Dasturlash amaliyoti (10:00)"],
        3: ["1. Matematik analiz (08:30)", "2. Umumiy pedagogika (10:00)"],
        4: ["1. Algoritmik tillar va dasturlash (08:30)", "2. Differensial tenglamalar amaliyot (10:00)"],
        5: ["1. Kuratorlik soati / Mustaqil ish (09:00)"],
    },
}

GAME_LABELS = {
    "chess": "♟ Shaxmat",
    "checkers": "⚪ Shashka",
    "uno": "🃏 UNO",
    "tictactoe": "❌ Krestik-nolik",
    "gomoku": "⭕ Gomoku (5 qator)",
    "battleship": "🚢 Dengiz jangi",
    "connect4": "🔴 To'rt qator",
    "reversi": "⚫ Reversi",
    "2048": "🔢 2048",
    "minesweeper": "💣 Sapyor",
}

MULTIPLAYER_GAMES = {"chess", "checkers", "uno", "tictactoe", "gomoku", "battleship", "connect4", "reversi"}

DAY_NAMES = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
TASHKENT_TZ = timezone(timedelta(hours=5))
DATA_FILE = Path("bot_data.json")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# =====================================================================
# MA'LUMOTLAR BAZASI (JSON) VA ELO REYTING TIZIMI
# =====================================================================
def now_uz() -> datetime:
    return datetime.now(TASHKENT_TZ)


def day_key() -> str:
    return now_uz().strftime("%Y-%m-%d")


def week_key() -> str:
    dt = now_uz()
    year, week, _ = dt.isocalendar()
    return f"{year}-W{week:02d}"


def load_data() -> dict:
    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                data.setdefault("users", {})
                data.setdefault("matches", {})
                return data
        except Exception as e:
            logger.error(f"JSON o'qishda xatolik: {e}")
    return {"users": {}, "matches": {}}


def save_data(data: dict) -> None:
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"JSON yozishda xatolik: {e}")


DB = load_data()


def touch_user(user_id: int, full_name: str = "", username: str = "", group: str = None) -> dict:
    uid = str(user_id)
    ts = int(time.time())
    if uid not in DB["users"]:
        DB["users"][uid] = {
            "id": user_id,
            "name": full_name or f"Talaba {uid[-4:]}",
            "username": username or "",
            "group": group,
            "elo": 1000,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "daily_key": day_key(),
            "daily_pts": 0,
            "weekly_key": week_key(),
            "weekly_pts": 0,
            "active_match": None,
            "registered_at": ts,
            "last_active": ts,
        }
    else:
        u = DB["users"][uid]
        if full_name:
            u["name"] = full_name
        if username is not None:
            u["username"] = username
        if group:
            u["group"] = group
        u["last_active"] = ts
        if u.get("daily_key") != day_key():
            u["daily_key"] = day_key()
            u["daily_pts"] = 0
        if u.get("weekly_key") != week_key():
            u["weekly_key"] = week_key()
            u["weekly_pts"] = 0

    save_data(DB)
    return DB["users"][uid]


def cleanup_stale_matches() -> None:
    """20 daqiqadan ortiq harakatsiz qolgan o'yinlarni avtomatik yopish."""
    ts = int(time.time())
    changed = False
    for mid, m in list(DB["matches"].items()):
        if m.get("status") == "active" and ts - m.get("updated_at", ts) > 1200:
            m["status"] = "aborted"
            for pid in (m.get("white"), m.get("black")):
                if pid and str(pid) in DB["users"]:
                    if DB["users"][str(pid)].get("active_match") == mid:
                        DB["users"][str(pid)]["active_match"] = None
            changed = True
    if changed:
        save_data(DB)


def build_uno_initial_state() -> dict:
    colors = ["red", "yellow", "green", "blue"]
    deck = []
    for c in colors:
        deck.append({"c": c, "v": "0"})
        for val in ["1", "2", "3", "4", "5", "6", "7", "8", "9", "skip", "rev", "+2"]:
            deck.append({"c": c, "v": val})
            deck.append({"c": c, "v": val})
    for _ in range(4):
        deck.append({"c": "wild", "v": "wild"})
        deck.append({"c": "wild", "v": "+4"})
    random.shuffle(deck)

    w_hand = [deck.pop() for _ in range(7)]
    b_hand = [deck.pop() for _ in range(7)]

    top = deck.pop()
    while top["c"] == "wild":
        deck.insert(0, top)
        top = deck.pop()

    return {
        "deck": deck,
        "discard": [top],
        "currentColor": top["c"],
        "hands": {"white": w_hand, "black": b_hand},
        "unoCalled": {"white": False, "black": False},
        "lastAction": f"O'yin boshlandi! Ustki karta: {top['c'].upper()} {top['v']}",
    }


def build_battleship_initial_state() -> dict:
    def gen_fleet():
        grid = [[0] * 8 for _ in range(8)]
        ship_id = 1
        for length in [3, 2, 2, 1, 1, 1]:
            placed = False
            for _ in range(200):
                horiz = random.choice([True, False])
                r = random.randint(0, 7 if horiz else 8 - length)
                c = random.randint(0, 8 - length if horiz else 7)
                coords = [(r, c + i) if horiz else (r + i, c) for i in range(length)]
                ok = True
                for cr, cc in coords:
                    for dr in (-1, 0, 1):
                        for dc in (-1, 0, 1):
                            nr, nc = cr + dr, cc + dc
                            if 0 <= nr < 8 and 0 <= nc < 8 and grid[nr][nc] != 0:
                                ok = False
                if ok:
                    for cr, cc in coords:
                        grid[cr][cc] = ship_id
                    ship_id += 1
                    placed = True
                    break
            if not placed:
                pass
        return grid

    return {
        "fleets": {
            "white": gen_fleet(),
            "black": gen_fleet(),
        },
        "shots": {
            "white": [[0] * 8 for _ in range(8)],  # 0=nomalum, 1=xato, 2=tegdi
            "black": [[0] * 8 for _ in range(8)],
        },
        "lastAction": "Kemalar joylashtirildi. Hujumni boshlang!",
    }


def apply_match_result(match: dict, winner_side: str) -> dict:
    w_id = str(match["white"])
    b_id = str(match["black"])
    w_user = DB["users"].get(w_id)
    b_user = DB["users"].get(b_id)

    for u in (w_user, b_user):
        if u:
            if u.get("daily_key") != day_key():
                u["daily_key"] = day_key()
                u["daily_pts"] = 0
            if u.get("weekly_key") != week_key():
                u["weekly_key"] = week_key()
                u["weekly_pts"] = 0
            u["active_match"] = None

    if winner_side == "white":
        if w_user:
            w_user["elo"] += 20
            w_user["wins"] += 1
            w_user["daily_pts"] += 20
            w_user["weekly_pts"] += 20
        if b_user:
            b_user["elo"] = max(100, b_user["elo"] - 15)
            b_user["losses"] += 1
    elif winner_side == "black":
        if b_user:
            b_user["elo"] += 20
            b_user["wins"] += 1
            b_user["daily_pts"] += 20
            b_user["weekly_pts"] += 20
        if w_user:
            w_user["elo"] = max(100, w_user["elo"] - 15)
            w_user["losses"] += 1
    else:
        if w_user:
            w_user["draws"] += 1
            w_user["daily_pts"] += 5
            w_user["weekly_pts"] += 5
        if b_user:
            b_user["draws"] += 1
            b_user["daily_pts"] += 5
            b_user["weekly_pts"] += 5

    match["status"] = "finished"
    match["winner"] = winner_side
    match["updated_at"] = int(time.time())
    save_data(DB)
    return match


# =====================================================================
# TELEGRAM BOT HANDLERLARI
# =====================================================================
router = Router()


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text="🎮 O'yinlar markazi (10 ta o'yin)",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            ],
            [
                KeyboardButton(text="📅 Bugungi darslar"),
                KeyboardButton(text="🗓 Haftalik jadval"),
            ],
            [
                KeyboardButton(text="🏆 Reyting"),
                KeyboardButton(text="🔄 Guruhni o'zgartirish"),
            ],
        ],
        resize_keyboard=True,
    )


def group_select_kb() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text=f"🎓 {g}", callback_data=f"set_group:{g}")]
        for g in GROUPS
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@router.message(CommandStart())
async def cmd_start(message: Message):
    user = touch_user(
        message.from_user.id,
        full_name=message.from_user.full_name,
        username=message.from_user.username or "",
    )
    if not user.get("group"):
        await message.answer(
            f"Assalomu alaykum, <b>{message.from_user.full_name}</b>! 👋\n\n"
            "Botdan foydalanish uchun avval o'z guruhingizni tanlang:",
            reply_markup=group_select_kb(),
            parse_mode=ParseMode.HTML,
        )
    else:
        await message.answer(
            f"Xush kelibsiz, <b>{user['name']}</b>! (Guruh: <b>{user['group']}</b>)\n"
            f"🏅 Joriy Elo reytingingiz: <b>{user['elo']}</b>\n\n"
            "🎮 Mini-ilovada <b>10 ta o'yin</b> (Shaxmat, Shashka, UNO, Krestik-nolik, Gomoku, Dengiz jangi, To'rt qator, Reversi, 2048, Sapyor) mavjud!",
            reply_markup=main_menu_kb(),
            parse_mode=ParseMode.HTML,
        )


@router.callback_query(F.data.startswith("set_group:"))
async def cb_set_group(callback: CallbackQuery):
    group_name = callback.data.split(":", 1)[1]
    if group_name not in GROUPS:
        await callback.answer("Noto'g'ri guruh!", show_alert=True)
        return

    user = touch_user(
        callback.from_user.id,
        full_name=callback.from_user.full_name,
        username=callback.from_user.username or "",
        group=group_name,
    )
    await callback.message.edit_text(
        f"✅ Siz <b>{group_name}</b> talabasi sifatida ro'yxatdan o'tdingiz!\n"
        f"🏅 Boshlang'ich Elo reyting: <b>{user['elo']}</b>",
        parse_mode=ParseMode.HTML,
    )
    await callback.message.answer(
        "Endi dars jadvalini ko'rishingiz yoki guruhdoshlaringiz bilan 10 xil o'yin o'ynashingiz mumkin:",
        reply_markup=main_menu_kb(),
    )
    await callback.answer()


@router.message(F.text == "🔄 Guruhni o'zgartirish")
async def change_group(message: Message):
    touch_user(message.from_user.id, message.from_user.full_name, message.from_user.username or "")
    await message.answer("Yangi guruhni tanlang:", reply_markup=group_select_kb())


@router.message(F.text == "📅 Bugungi darslar")
async def today_schedule(message: Message):
    user = touch_user(message.from_user.id, message.from_user.full_name, message.from_user.username or "")
    group = user.get("group")
    if not group:
        await message.answer("Avval guruhingizni tanlang:", reply_markup=group_select_kb())
        return

    dt = now_uz()
    wd = dt.weekday()
    day_title = DAY_NAMES[wd]
    lessons = SCHEDULE.get(group, {}).get(wd)

    if not lessons:
        text = f"📅 <b>{day_title} ({group})</b>\n\n🎉 Bugun dars yo'q, dam olish kuni!"
    else:
        lines = "\n".join([f"  • {item}" for item in lessons])
        text = f"📅 <b>{day_title} — {group} dars jadvali:</b>\n\n{lines}"

    await message.answer(text, parse_mode=ParseMode.HTML)


@router.message(F.text == "🗓 Haftalik jadval")
async def full_schedule(message: Message):
    user = touch_user(message.from_user.id, message.from_user.full_name, message.from_user.username or "")
    group = user.get("group")
    if not group:
        await message.answer("Avval guruhingizni tanlang:", reply_markup=group_select_kb())
        return

    grp_sched = SCHEDULE.get(group, {})
    parts = [f"🗓 <b>{group} — To'liq haftalik dars jadvali:</b>\n"]
    for wd in range(6):
        lessons = grp_sched.get(wd, ["Dars yo'q"])
        parts.append(f"<b>{DAY_NAMES[wd]}:</b>")
        for l in lessons:
            parts.append(f"  ▫️ {l}")
    await message.answer("\n".join(parts), parse_mode=ParseMode.HTML)


@router.message(F.text == "🏆 Reyting")
async def show_leaderboard(message: Message):
    touch_user(message.from_user.id, message.from_user.full_name, message.from_user.username or "")
    users = list(DB["users"].values())
    if not users:
        await message.answer("Hali o'yinchilar ro'yxati bo'sh.")
        return

    top_elo = sorted(users, key=lambda x: x.get("elo", 1000), reverse=True)[:10]
    lines = ["🏆 <b>Top 10 O'yinchilar (Elo reyting):</b>\n"]
    medals = ["🥇", "🥈", "🥉"]
    for idx, u in enumerate(top_elo, start=1):
        prefix = medals[idx - 1] if idx <= 3 else f"{idx}."
        grp = u.get("group") or "—"
        lines.append(
            f"{prefix} <b>{u['name']}</b> ({grp}) — <b>{u['elo']}</b> Elo "
            f"(G:{u['wins']} / M:{u['losses']} / D:{u['draws']})"
        )
    lines.append("\n💡 <i>G'alaba: +20 | Mag'lubiyat: -15 | Durang: 0</i>")
    await message.answer("\n".join(lines), parse_mode=ParseMode.HTML)


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    touch_user(message.from_user.id, message.from_user.full_name, message.from_user.username or "")
    cleanup_stale_matches()

    now_ts = int(time.time())
    users = list(DB["users"].values())
    total = len(users)
    dau = sum(1 for u in users if now_ts - u.get("last_active", 0) <= 86400)
    wau = sum(1 for u in users if now_ts - u.get("last_active", 0) <= 7 * 86400)

    group_counts = {}
    for u in users:
        g = u.get("group") or "Guruhsiz"
        group_counts[g] = group_counts.get(g, 0) + 1

    grp_lines = "\n".join([f"  • {g}: <b>{c}</b> ta" for g, c in group_counts.items()]) or "  • Hali yo'q"
    total_matches = len(DB["matches"])
    active_matches = sum(1 for m in DB["matches"].values() if m.get("status") == "active")

    text = (
        f"📊 <b>Bot va O'yin Statistikasi:</b>\n\n"
        f"👥 Jami ro'yxatdan o'tganlar: <b>{total}</b>\n"
        f"{grp_lines}\n\n"
        f"🟢 Oxirgi 24 soatda faol (DAU): <b>{dau}</b>\n"
        f"🔵 Oxirgi 7 kunda faol (WAU): <b>{wau}</b>\n\n"
        f"🎮 Jami o'yinlar: <b>{total_matches}</b> (Hozir faol: <b>{active_matches}</b>)"
    )
    await message.answer(text, parse_mode=ParseMode.HTML)


# =====================================================================
# MINI-APP WEB SERVER VA API ENDPOINTLAR (AIOHTTP)
# =====================================================================
async def handle_index(request: web.Request) -> web.Response:
    html_path = Path("index.html")
    if not html_path.exists():
        return web.Response(text="index.html topilmadi", status=404)
    return web.FileResponse(html_path)


async def handle_health(request: web.Request) -> web.Response:
    return web.Response(text="OK", status=200)


async def api_state(request: web.Request) -> web.Response:
    cleanup_stale_matches()
    uid = request.query.get("user_id", "").strip()
    name = request.query.get("name", "").strip()
    username = request.query.get("username", "").strip()

    me = None
    if uid and uid.isdigit():
        me = touch_user(int(uid), full_name=name, username=username)

    dk = day_key()
    wk = week_key()
    all_users = list(DB["users"].values())

    for u in all_users:
        if u.get("daily_key") != dk:
            u["daily_key"] = dk
            u["daily_pts"] = 0
        if u.get("weekly_key") != wk:
            u["weekly_key"] = wk
            u["weekly_pts"] = 0

    players = [
        {
            "id": str(u["id"]),
            "name": u["name"],
            "group": u.get("group") or "Guruhsiz",
            "elo": u.get("elo", 1000),
            "busy": bool(u.get("active_match")),
            "online": (int(time.time()) - u.get("last_active", 0)) < 600,
        }
        for u in all_users
    ]
    players.sort(key=lambda x: (not x["online"], x["busy"], -x["elo"]))

    top_elo = sorted(all_users, key=lambda x: x.get("elo", 1000), reverse=True)[:15]
    top_daily = sorted(all_users, key=lambda x: x.get("daily_pts", 0), reverse=True)[:15]
    top_weekly = sorted(all_users, key=lambda x: x.get("weekly_pts", 0), reverse=True)[:15]

    active_match_obj = None
    if me and me.get("active_match"):
        active_match_obj = DB["matches"].get(me["active_match"])

    return web.json_response(
        {
            "me": me,
            "players": players,
            "active_match": active_match_obj,
            "leaderboards": {
                "elo": [
                    {"name": u["name"], "group": u.get("group") or "—", "score": u.get("elo", 1000), "w": u.get("wins", 0), "l": u.get("losses", 0)}
                    for u in top_elo
                ],
                "daily": [
                    {"name": u["name"], "group": u.get("group") or "—", "score": u.get("daily_pts", 0)}
                    for u in top_daily if u.get("daily_pts", 0) > 0
                ],
                "weekly": [
                    {"name": u["name"], "group": u.get("group") or "—", "score": u.get("weekly_pts", 0)}
                    for u in top_weekly if u.get("weekly_pts", 0) > 0
                ],
            },
        }
    )


async def api_invite(request: web.Request) -> web.Response:
    cleanup_stale_matches()
    data = await request.json()
    from_id = str(data.get("from_id", ""))
    to_id = str(data.get("to_id", ""))
    game = data.get("game", "chess")

    if game not in MULTIPLAYER_GAMES:
        return web.json_response({"ok": False, "error": "Bu o'yin faqat yakka rejimda o'ynaladi"}, status=400)
    if from_id not in DB["users"] or to_id not in DB["users"]:
        return web.json_response({"ok": False, "error": "O'yinchi topilmadi"}, status=400)
    if from_id == to_id:
        return web.json_response({"ok": False, "error": "O'zingizni taklif qila olmaysiz"}, status=400)

    sender = DB["users"][from_id]
    target = DB["users"][to_id]

    if sender.get("active_match"):
        return web.json_response(
            {"ok": False, "error": "Sizda hozir faol o'yin bor! Avval uni yakunlang."},
            status=409,
        )
    if target.get("active_match"):
        return web.json_response(
            {"ok": False, "error": f"{target['name']} hozir boshqa o'yinda band!"},
            status=409,
        )

    init_state = None
    if game == "uno":
        init_state = build_uno_initial_state()
    elif game == "battleship":
        init_state = build_battleship_initial_state()

    match_id = uuid.uuid4().hex[:10]
    ts = int(time.time())
    match = {
        "id": match_id,
        "game": game,
        "white": int(from_id),
        "black": int(to_id),
        "white_name": sender["name"],
        "black_name": target["name"],
        "turn": "white",
        "board": None,
        "state": init_state,
        "last_move": None,
        "status": "active",
        "winner": None,
        "created_at": ts,
        "updated_at": ts,
    }
    DB["matches"][match_id] = match
    sender["active_match"] = match_id
    target["active_match"] = match_id
    save_data(DB)

    bot: Bot = request.app["bot"]
    game_label = GAME_LABELS.get(game, game)
    try:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=f"🎮 O'yinga kirish ({game_label})",
                        web_app=WebAppInfo(url=WEBAPP_URL),
                    )
                ]
            ]
        )
        await bot.send_message(
            chat_id=int(to_id),
            text=(
                f"⚔️ <b>Yangi o'yin taklifi!</b>\n\n"
                f"👤 <b>{sender['name']}</b> ({sender['elo']} Elo) sizni <b>{game_label}</b> o'yiniga chaqirdi!"
            ),
            reply_markup=kb,
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        logger.warning(f"Raqibga xabar yuborilmadi: {e}")

    return web.json_response({"ok": True, "match": match})


async def api_move(request: web.Request) -> web.Response:
    data = await request.json()
    match_id = data.get("match_id")
    user_id = int(data.get("user_id", 0))
    board = data.get("board")
    game_state = data.get("state")
    next_turn = data.get("next_turn")
    last_move = data.get("last_move")

    match = DB["matches"].get(match_id)
    if not match or match.get("status") != "active":
        return web.json_response({"ok": False, "error": "O'yin faol emas"}, status=400)

    expected_uid = match["white"] if match["turn"] == "white" else match["black"]
    if user_id != expected_uid:
        return web.json_response({"ok": False, "error": "Hozir sizning navbatingiz emas"}, status=403)

    if board is not None:
        match["board"] = board
    if game_state is not None:
        match["state"] = game_state
    match["turn"] = next_turn
    match["last_move"] = last_move
    match["updated_at"] = int(time.time())
    if str(user_id) in DB["users"]:
        DB["users"][str(user_id)]["last_active"] = int(time.time())
    save_data(DB)

    return web.json_response({"ok": True, "match": match})


async def api_finish(request: web.Request) -> web.Response:
    data = await request.json()
    match_id = data.get("match_id")
    winner_side = data.get("winner")

    match = DB["matches"].get(match_id)
    if not match:
        return web.json_response({"ok": False, "error": "O'yin topilmadi"}, status=404)
    if match.get("status") != "active":
        return web.json_response({"ok": True, "match": match})

    updated = apply_match_result(match, winner_side)
    return web.json_response({"ok": True, "match": updated})


async def api_solo_score(request: web.Request) -> web.Response:
    """2048 va Sapyor o'yinlari natijalarini kunlik/haftalik reytingga qo'shish."""
    data = await request.json()
    uid = str(data.get("user_id", ""))
    pts = max(0, min(50, int(data.get("points", 0))))
    elo_bonus = max(0, min(15, int(data.get("elo_bonus", 0))))

    if uid in DB["users"] and (pts > 0 or elo_bonus > 0):
        u = DB["users"][uid]
        if u.get("daily_key") != day_key():
            u["daily_key"] = day_key()
            u["daily_pts"] = 0
        if u.get("weekly_key") != week_key():
            u["weekly_key"] = week_key()
            u["weekly_pts"] = 0
        u["daily_pts"] += pts
        u["weekly_pts"] += pts
        u["elo"] += elo_bonus
        u["last_active"] = int(time.time())
        save_data(DB)
        return web.json_response({"ok": True, "me": u})
    return web.json_response({"ok": False})


# =====================================================================
# ISHGA TUSHIRISH
# =====================================================================
async def main():
    if BOT_TOKEN == "BU_YERGA_BOT_TOKENNI_QOYING" or not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN o'rnatilmagan! Render Environment Variables yoki bot.py ichiga kiriting.")

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)

    app = web.Application()
    app["bot"] = bot
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/state", api_state)
    app.router.add_post("/api/invite", api_invite)
    app.router.add_post("/api/move", api_move)
    app.router.add_post("/api/finish", api_finish)
    app.router.add_post("/api/solo_score", api_solo_score)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info(f"Web server {PORT}-portda ishga tushdi. WebApp URL: {WEBAPP_URL}")

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
