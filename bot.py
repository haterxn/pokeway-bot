"""
PokeWay Telegram Bot
====================
Функционал:
1. Обратная связь и рекомендации (по филиалам)
2. Программа лояльности (бонусы за отзывы и заказы)
3. Предзаказ (выбор блюд + время самовывоза)
4. Админ-панель (ответы пользователям, рассылки, статистика)
5. QR-код для быстрого доступа
6. Акции и уведомления
"""

import os
import json
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Optional

from aiogram import Bot, Dispatcher, Router, F, types
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton,
    CallbackQuery, Message
)
from aiogram.enums import ParseMode

import aiosqlite

# ─── CONFIG ───────────────────────────────────────────────────────────────────

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "347915914").split(",") if x.strip()]
DB_PATH = "pokeway.db"

# ─── ДАННЫЕ ФИЛИАЛОВ ─────────────────────────────────────────────────────────

CITIES = {
    "mykolaiv": {
        "name": "🏙 Миколаїв",
        "branches": {
            "myk_1": {
                "name": "пр-т Центральний 160",
                "phone": "+380638332300",
                "address": "пр-т Центральний 160, Миколаїв",
            },
            "myk_2": {
                "name": "пр-т Центральний 78А",
                "phone": "+380635184233",
                "address": "пр-т Центральний 78А, Миколаїв",
            },
        }
    },
    "odesa": {
        "name": "🌊 Одеса",
        "branches": {
            "ods_1": {
                "name": "Філіал 1 (Одеса)",
                "phone": "",
                "address": "Одеса",
            },
            "ods_2": {
                "name": "Філіал 2 (Одеса)",
                "phone": "",
                "address": "Одеса",
            },
        }
    },
    "kryvyi_rih": {
        "name": "⛏ Кривий Ріг",
        "branches": {
            "kr_1": {
                "name": "Філіал 1 (Кривий Ріг)",
                "phone": "",
                "address": "Кривий Ріг",
            },
            "kr_2": {
                "name": "Філіал 2 (Кривий Ріг)",
                "phone": "",
                "address": "Кривий Ріг",
            },
        }
    },
}

# ─── МЕНЮ (категории + позиции) ──────────────────────────────────────────────

MENU = {
    "bowls": {
        "name": "🥗 Боули / Поке роли",
        "items": [
            {"id": "b1", "name": "Лосось Класік", "price": 259},
            {"id": "b2", "name": "Лосось Спайсі", "price": 269},
            {"id": "b3", "name": "Тунець Класік", "price": 279},
            {"id": "b4", "name": "З яловичиною", "price": 249},
            {"id": "b5", "name": "Чікен Теріякі", "price": 229},
            {"id": "b6", "name": "Креветка Спайсі", "price": 289},
            {"id": "b7", "name": "Sunny Bowl", "price": 239},
            {"id": "b8", "name": "Вугор Боул", "price": 299},
        ]
    },
    "vegan": {
        "name": "🌱 Веганські боули",
        "items": [
            {"id": "v1", "name": "Тофу Теріякі", "price": 219},
            {"id": "v2", "name": "Авокадо Боул", "price": 229},
            {"id": "v3", "name": "Едамаме Боул", "price": 209},
        ]
    },
    "sushi_burger": {
        "name": "🍔 Суші Бургер",
        "items": [
            {"id": "sb1", "name": "Суші Бургер Лосось", "price": 189},
            {"id": "sb2", "name": "Суші Бургер Тунець", "price": 199},
            {"id": "sb3", "name": "Суші Бургер Чікен", "price": 179},
        ]
    },
    "panko": {
        "name": "🍤 Креветка Панко",
        "items": [
            {"id": "p1", "name": "Креветка Панко сет", "price": 219},
        ]
    },
    "soups": {
        "name": "🍜 Супи",
        "items": [
            {"id": "s1", "name": "Місо суп", "price": 129},
        ]
    },
    "drinks": {
        "name": "☕ Напої",
        "items": [
            {"id": "d1", "name": "Капучіно", "price": 69},
            {"id": "d2", "name": "Латте", "price": 79},
            {"id": "d3", "name": "Матча Латте", "price": 89},
            {"id": "d4", "name": "Лимонад", "price": 79},
            {"id": "d5", "name": "Чай", "price": 49},
        ]
    },
    "desserts": {
        "name": "🍰 Десерти",
        "items": [
            {"id": "ds1", "name": "Чізкейк", "price": 109},
            {"id": "ds2", "name": "Моті", "price": 79},
        ]
    },
}

# Бонусы лояльности
BONUS_FOR_FEEDBACK = 15       # бонусов за отзыв
BONUS_FOR_RECOMMENDATION = 25 # бонусов за рекомендацию
BONUS_PER_ORDER_PERCENT = 5   # % от заказа начисляется бонусами

# ─── LOGGING ──────────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ─── DATABASE ─────────────────────────────────────────────────────────────────

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                phone TEXT,
                city TEXT,
                branch TEXT,
                bonus_points INTEGER DEFAULT 0,
                total_orders INTEGER DEFAULT 0,
                registered_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                branch_id TEXT,
                rating INTEGER,
                text TEXT,
                category TEXT,
                admin_reply TEXT,
                replied_at TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                branch_id TEXT,
                text TEXT,
                admin_reply TEXT,
                replied_at TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS preorders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                branch_id TEXT,
                items TEXT,
                total_price INTEGER,
                pickup_time TEXT,
                status TEXT DEFAULT 'new',
                comment TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS bonus_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount INTEGER,
                reason TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );
        """)
        await db.commit()


async def get_or_create_user(user_id: int, username: str = None, full_name: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        user = await cursor.fetchone()
        if not user:
            await db.execute(
                "INSERT INTO users (user_id, username, full_name) VALUES (?, ?, ?)",
                (user_id, username, full_name)
            )
            await db.commit()
            cursor = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            user = await cursor.fetchone()
        return dict(user)


async def update_user_field(user_id: int, field: str, value):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE users SET {field} = ? WHERE user_id = ?", (value, user_id))
        await db.commit()


async def add_bonus(user_id: int, amount: int, reason: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET bonus_points = bonus_points + ? WHERE user_id = ?",
            (amount, user_id)
        )
        await db.execute(
            "INSERT INTO bonus_history (user_id, amount, reason) VALUES (?, ?, ?)",
            (user_id, amount, reason)
        )
        await db.commit()


async def save_feedback(user_id: int, branch_id: str, rating: int, text: str, category: str):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO feedback (user_id, branch_id, rating, text, category) VALUES (?, ?, ?, ?, ?)",
            (user_id, branch_id, rating, text, category)
        )
        await db.commit()
        return cursor.lastrowid


async def save_recommendation(user_id: int, branch_id: str, text: str):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO recommendations (user_id, branch_id, text) VALUES (?, ?, ?)",
            (user_id, branch_id, text)
        )
        await db.commit()
        return cursor.lastrowid


async def save_preorder(user_id: int, branch_id: str, items: str, total_price: int, pickup_time: str, comment: str = ""):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO preorders (user_id, branch_id, items, total_price, pickup_time, comment) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, branch_id, items, total_price, pickup_time, comment)
        )
        await db.commit()
        return cursor.lastrowid


async def get_feedback_by_id(fb_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM feedback WHERE id = ?", (fb_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_recommendation_by_id(rec_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM recommendations WHERE id = ?", (rec_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_preorder_by_id(order_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM preorders WHERE id = ?", (order_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def reply_to_feedback(fb_id: int, reply_text: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE feedback SET admin_reply = ?, replied_at = datetime('now') WHERE id = ?",
            (reply_text, fb_id)
        )
        await db.commit()


async def reply_to_recommendation(rec_id: int, reply_text: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE recommendations SET admin_reply = ?, replied_at = datetime('now') WHERE id = ?",
            (reply_text, rec_id)
        )
        await db.commit()


async def update_preorder_status(order_id: int, status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE preorders SET status = ? WHERE id = ?",
            (status, order_id)
        )
        await db.commit()


async def get_stats():
    """Статистика для админ-панели"""
    async with aiosqlite.connect(DB_PATH) as db:
        stats = {}
        cursor = await db.execute("SELECT COUNT(*) FROM users")
        stats["users"] = (await cursor.fetchone())[0]

        cursor = await db.execute("SELECT COUNT(*) FROM feedback")
        stats["feedback_total"] = (await cursor.fetchone())[0]

        cursor = await db.execute("SELECT AVG(rating) FROM feedback WHERE rating > 0")
        avg = (await cursor.fetchone())[0]
        stats["avg_rating"] = round(avg, 1) if avg else 0

        cursor = await db.execute("SELECT COUNT(*) FROM feedback WHERE admin_reply IS NULL")
        stats["feedback_unanswered"] = (await cursor.fetchone())[0]

        cursor = await db.execute("SELECT COUNT(*) FROM recommendations WHERE admin_reply IS NULL")
        stats["recs_unanswered"] = (await cursor.fetchone())[0]

        cursor = await db.execute("SELECT COUNT(*) FROM preorders WHERE status = 'new'")
        stats["preorders_new"] = (await cursor.fetchone())[0]

        cursor = await db.execute("SELECT COUNT(*) FROM preorders")
        stats["preorders_total"] = (await cursor.fetchone())[0]

        # По городам
        cursor = await db.execute(
            "SELECT city, COUNT(*) FROM users WHERE city IS NOT NULL GROUP BY city"
        )
        stats["by_city"] = {row[0]: row[1] for row in await cursor.fetchall()}

        # По филиалам — рейтинг
        cursor = await db.execute(
            "SELECT branch_id, AVG(rating), COUNT(*) FROM feedback WHERE rating > 0 GROUP BY branch_id"
        )
        stats["branch_ratings"] = {
            row[0]: {"avg": round(row[1], 1), "count": row[2]}
            for row in await cursor.fetchall()
        }

        return stats


async def get_unanswered_feedback(limit=10):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT f.*, u.username, u.full_name FROM feedback f "
            "JOIN users u ON f.user_id = u.user_id "
            "WHERE f.admin_reply IS NULL ORDER BY f.created_at DESC LIMIT ?",
            (limit,)
        )
        return [dict(row) for row in await cursor.fetchall()]


async def get_unanswered_recommendations(limit=10):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT r.*, u.username, u.full_name FROM recommendations r "
            "JOIN users u ON r.user_id = u.user_id "
            "WHERE r.admin_reply IS NULL ORDER BY r.created_at DESC LIMIT ?",
            (limit,)
        )
        return [dict(row) for row in await cursor.fetchall()]


async def get_new_preorders(limit=10):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT p.*, u.username, u.full_name, u.phone FROM preorders p "
            "JOIN users u ON p.user_id = u.user_id "
            "WHERE p.status = 'new' ORDER BY p.created_at DESC LIMIT ?",
            (limit,)
        )
        return [dict(row) for row in await cursor.fetchall()]


async def get_all_user_ids():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT user_id FROM users")
        return [row[0] for row in await cursor.fetchall()]


async def get_user_ids_by_city(city: str):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT user_id FROM users WHERE city = ?", (city,))
        return [row[0] for row in await cursor.fetchall()]


# ─── FSM STATES ───────────────────────────────────────────────────────────────

class FeedbackStates(StatesGroup):
    choose_city = State()
    choose_branch = State()
    choose_category = State()
    choose_rating = State()
    write_text = State()

class RecommendationStates(StatesGroup):
    choose_city = State()
    choose_branch = State()
    write_text = State()

class PreorderStates(StatesGroup):
    choose_city = State()
    choose_branch = State()
    choose_category = State()
    choose_items = State()
    choose_time = State()
    write_comment = State()
    confirm = State()

class AdminReplyStates(StatesGroup):
    write_reply_feedback = State()
    write_reply_recommendation = State()
    write_bonus_amount = State()
    write_broadcast = State()
    choose_broadcast_city = State()

class PhoneStates(StatesGroup):
    waiting_phone = State()

# ─── HELPERS ──────────────────────────────────────────────────────────────────

def get_branch_name(branch_id: str) -> str:
    for city_data in CITIES.values():
        if branch_id in city_data["branches"]:
            return f"{city_data['name']} — {city_data['branches'][branch_id]['name']}"
    return branch_id


def get_main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📝 Залишити відгук"), KeyboardButton(text="💡 Рекомендація")],
            [KeyboardButton(text="🛒 Предзамовлення"), KeyboardButton(text="🎁 Мої бонуси")],
            [KeyboardButton(text="📍 Наші адреси"), KeyboardButton(text="🔥 Акції")],
            [KeyboardButton(text="ℹ️ Про нас")],
        ],
        resize_keyboard=True,
    )


def get_admin_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="📝 Невідповідані відгуки", callback_data="admin_feedback")],
        [InlineKeyboardButton(text="💡 Невідповідані рекомендації", callback_data="admin_recs")],
        [InlineKeyboardButton(text="🛒 Нові предзамовлення", callback_data="admin_preorders")],
        [InlineKeyboardButton(text="🎁 Нарахувати бонуси", callback_data="admin_bonus")],
        [InlineKeyboardButton(text="📢 Розсилка", callback_data="admin_broadcast")],
    ])


def cities_keyboard():
    buttons = []
    for city_id, city_data in CITIES.items():
        buttons.append([InlineKeyboardButton(text=city_data["name"], callback_data=f"city_{city_id}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def branches_keyboard(city_id: str):
    city = CITIES.get(city_id)
    if not city:
        return None
    buttons = []
    for branch_id, branch_data in city["branches"].items():
        buttons.append([InlineKeyboardButton(
            text=branch_data["name"],
            callback_data=f"branch_{branch_id}"
        )])
    buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back_to_cities")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def rating_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="1 ⭐", callback_data="rate_1"),
            InlineKeyboardButton(text="2 ⭐", callback_data="rate_2"),
            InlineKeyboardButton(text="3 ⭐", callback_data="rate_3"),
            InlineKeyboardButton(text="4 ⭐", callback_data="rate_4"),
            InlineKeyboardButton(text="5 ⭐", callback_data="rate_5"),
        ]
    ])


def feedback_category_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🍽 Якість їжі", callback_data="fbcat_food")],
        [InlineKeyboardButton(text="🤝 Обслуговування", callback_data="fbcat_service")],
        [InlineKeyboardButton(text="🏠 Атмосфера", callback_data="fbcat_atmosphere")],
        [InlineKeyboardButton(text="🚚 Доставка", callback_data="fbcat_delivery")],
        [InlineKeyboardButton(text="📦 Інше", callback_data="fbcat_other")],
    ])


def menu_categories_keyboard():
    buttons = []
    for cat_id, cat_data in MENU.items():
        buttons.append([InlineKeyboardButton(
            text=cat_data["name"],
            callback_data=f"menucat_{cat_id}"
        )])
    buttons.append([InlineKeyboardButton(text="✅ Завершити вибір", callback_data="menu_done")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def menu_items_keyboard(cat_id: str):
    cat = MENU.get(cat_id)
    if not cat:
        return None
    buttons = []
    for item in cat["items"]:
        buttons.append([InlineKeyboardButton(
            text=f"{item['name']} — {item['price']} грн",
            callback_data=f"menuitem_{item['id']}"
        )])
    buttons.append([InlineKeyboardButton(text="⬅️ Назад до категорій", callback_data="menu_back")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def pickup_time_keyboard():
    buttons = []
    times = ["Через 15 хв", "Через 30 хв", "Через 45 хв", "Через 1 годину", "Через 1.5 години"]
    for t in times:
        buttons.append([InlineKeyboardButton(text=t, callback_data=f"time_{t}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def find_menu_item(item_id: str):
    for cat_data in MENU.values():
        for item in cat_data["items"]:
            if item["id"] == item_id:
                return item
    return None


# ─── BOT SETUP ────────────────────────────────────────────────────────────────

from aiogram.client.default import DefaultBotProperties

bot: Bot = None  # initialized in main()
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)


# ─── HANDLERS: START & MAIN MENU ─────────────────────────────────────────────

@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user = await get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.full_name,
    )
    text = (
        f"👋 Вітаємо в <b>PokeWay</b>!\n\n"
        f"Тут ви можете:\n"
        f"📝 Залишити відгук про візит\n"
        f"💡 Запропонувати ідею або рекомендацію\n"
        f"🛒 Зробити предзамовлення\n"
        f"🎁 Накопичувати бонуси за активність\n"
        f"🔥 Дізнатися про акції\n\n"
        f"Оберіть дію з меню нижче 👇"
    )
    await message.answer(text, reply_markup=get_main_keyboard())


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ У вас немає доступу до адмін-панелі.")
        return
    await message.answer("🔧 <b>Адмін-панель PokeWay</b>", reply_markup=get_admin_keyboard())


# ─── HANDLERS: ABOUT / ADDRESSES / PROMO ─────────────────────────────────────

@router.message(F.text == "ℹ️ Про нас")
async def about_us(message: Message):
    text = (
        "🐟 <b>PokeWay</b> — мережа поке боулів та здорового харчування\n\n"
        "🌊 Свіжі інгредієнти, авторські рецепти та яскраві смаки!\n\n"
        "🏙 Ми працюємо у 3 містах:\n"
        "• Миколаїв — 2 філіали\n"
        "• Одеса — 2 філіали\n"
        "• Кривий Ріг — 2 філіали\n\n"
        "🌐 Сайт: pokeway.in.ua\n"
        "📱 Instagram: @pokeway.ua"
    )
    await message.answer(text)


@router.message(F.text == "📍 Наші адреси")
async def our_addresses(message: Message):
    text = "<b>📍 Наші філіали:</b>\n\n"
    for city_id, city_data in CITIES.items():
        text += f"{city_data['name']}\n"
        for branch_id, branch in city_data["branches"].items():
            phone = f" | 📞 {branch['phone']}" if branch['phone'] else ""
            text += f"  📌 {branch['address']}{phone}\n"
        text += "\n"
    await message.answer(text)


@router.message(F.text == "🔥 Акції")
async def promotions(message: Message):
    text = (
        "🔥 <b>Актуальні акції PokeWay:</b>\n\n"
        "🎉 <b>Бонуси за відгук!</b>\n"
        f"Залишіть відгук і отримайте {BONUS_FOR_FEEDBACK} бонусів на рахунок\n\n"
        "💡 <b>Бонуси за рекомендацію!</b>\n"
        f"Запропонуйте ідею — +{BONUS_FOR_RECOMMENDATION} бонусів\n\n"
        f"🛒 <b>{BONUS_PER_ORDER_PERCENT}% кешбек</b> з кожного предзамовлення\n\n"
        "📱 Слідкуйте за оновленнями в боті — ми регулярно радуємо акціями!"
    )
    await message.answer(text)


# ─── HANDLERS: BONUSES ───────────────────────────────────────────────────────

@router.message(F.text == "🎁 Мої бонуси")
async def my_bonuses(message: Message):
    user = await get_or_create_user(message.from_user.id)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM bonus_history WHERE user_id = ? ORDER BY created_at DESC LIMIT 10",
            (message.from_user.id,)
        )
        history = [dict(row) for row in await cursor.fetchall()]

    text = (
        f"🎁 <b>Ваш бонусний рахунок:</b> {user['bonus_points']} балів\n"
        f"📦 Всього замовлень: {user['total_orders']}\n\n"
    )

    if history:
        text += "<b>Остання історія:</b>\n"
        for h in history[:5]:
            sign = "+" if h["amount"] > 0 else ""
            text += f"  {sign}{h['amount']} — {h['reason']} ({h['created_at'][:10]})\n"
    else:
        text += "Поки немає нарахувань. Залиште відгук, щоб отримати перші бонуси! 🎉"

    await message.answer(text)


# ─── HANDLERS: FEEDBACK FLOW ─────────────────────────────────────────────────

@router.message(F.text == "📝 Залишити відгук")
async def feedback_start(message: Message, state: FSMContext):
    await state.set_state(FeedbackStates.choose_city)
    await message.answer("🏙 Оберіть місто:", reply_markup=cities_keyboard())


@router.callback_query(FeedbackStates.choose_city, F.data.startswith("city_"))
async def feedback_city(callback: CallbackQuery, state: FSMContext):
    city_id = callback.data.replace("city_", "")
    await state.update_data(city=city_id)
    await state.set_state(FeedbackStates.choose_branch)
    await callback.message.edit_text("📌 Оберіть філіал:", reply_markup=branches_keyboard(city_id))


@router.callback_query(FeedbackStates.choose_branch, F.data.startswith("branch_"))
async def feedback_branch(callback: CallbackQuery, state: FSMContext):
    branch_id = callback.data.replace("branch_", "")
    await state.update_data(branch=branch_id)
    await update_user_field(callback.from_user.id, "city", (await state.get_data())["city"])
    await update_user_field(callback.from_user.id, "branch", branch_id)
    await state.set_state(FeedbackStates.choose_category)
    await callback.message.edit_text("📋 Оберіть категорію відгуку:", reply_markup=feedback_category_keyboard())


@router.callback_query(FeedbackStates.choose_category, F.data.startswith("fbcat_"))
async def feedback_category(callback: CallbackQuery, state: FSMContext):
    category = callback.data.replace("fbcat_", "")
    await state.update_data(category=category)
    await state.set_state(FeedbackStates.choose_rating)
    await callback.message.edit_text("⭐ Оцініть ваш досвід:", reply_markup=rating_keyboard())


@router.callback_query(FeedbackStates.choose_rating, F.data.startswith("rate_"))
async def feedback_rating(callback: CallbackQuery, state: FSMContext):
    rating = int(callback.data.replace("rate_", ""))
    await state.update_data(rating=rating)
    await state.set_state(FeedbackStates.write_text)
    await callback.message.edit_text(
        f"Ви поставили: {'⭐' * rating}\n\n"
        "✏️ Напишіть ваш відгук (або надішліть /skip, щоб пропустити):"
    )


@router.message(FeedbackStates.write_text)
async def feedback_text(message: Message, state: FSMContext):
    data = await state.get_data()
    text = "" if message.text == "/skip" else message.text
    fb_id = await save_feedback(
        message.from_user.id, data["branch"], data["rating"], text, data["category"]
    )
    await add_bonus(message.from_user.id, BONUS_FOR_FEEDBACK, f"Відгук #{fb_id}")
    await state.clear()

    branch_name = get_branch_name(data["branch"])
    await message.answer(
        f"✅ Дякуємо за відгук!\n\n"
        f"📍 {branch_name}\n"
        f"⭐ Оцінка: {'⭐' * data['rating']}\n"
        f"🎁 Вам нараховано <b>+{BONUS_FOR_FEEDBACK} бонусів</b>!\n\n"
        f"Ми обов'язково розглянемо ваш відгук 🙏",
        reply_markup=get_main_keyboard()
    )

    # Уведомление админам
    user = await get_or_create_user(message.from_user.id)
    category_names = {
        "food": "Якість їжі", "service": "Обслуговування",
        "atmosphere": "Атмосфера", "delivery": "Доставка", "other": "Інше"
    }
    admin_text = (
        f"📝 <b>Новий відгук #{fb_id}</b>\n\n"
        f"👤 {user['full_name']} (@{user['username']})\n"
        f"📍 {branch_name}\n"
        f"📋 Категорія: {category_names.get(data['category'], data['category'])}\n"
        f"⭐ Оцінка: {'⭐' * data['rating']}\n"
        f"💬 {text or '(без тексту)'}\n"
    )
    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Відповісти", callback_data=f"reply_fb_{fb_id}")],
        [InlineKeyboardButton(text="🎁 Нарахувати бонус", callback_data=f"bonus_user_{message.from_user.id}")],
    ])
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, admin_text, reply_markup=admin_kb)
        except Exception:
            pass


# ─── HANDLERS: RECOMMENDATION FLOW ───────────────────────────────────────────

@router.message(F.text == "💡 Рекомендація")
async def recommendation_start(message: Message, state: FSMContext):
    await state.set_state(RecommendationStates.choose_city)
    await message.answer("🏙 Оберіть місто:", reply_markup=cities_keyboard())


@router.callback_query(RecommendationStates.choose_city, F.data.startswith("city_"))
async def rec_city(callback: CallbackQuery, state: FSMContext):
    city_id = callback.data.replace("city_", "")
    await state.update_data(city=city_id)
    await state.set_state(RecommendationStates.choose_branch)
    await callback.message.edit_text("📌 Оберіть філіал:", reply_markup=branches_keyboard(city_id))


@router.callback_query(RecommendationStates.choose_branch, F.data.startswith("branch_"))
async def rec_branch(callback: CallbackQuery, state: FSMContext):
    branch_id = callback.data.replace("branch_", "")
    await state.update_data(branch=branch_id)
    await state.set_state(RecommendationStates.write_text)
    await callback.message.edit_text("💡 Напишіть вашу рекомендацію або пропозицію:")


@router.message(RecommendationStates.write_text)
async def rec_text(message: Message, state: FSMContext):
    data = await state.get_data()
    rec_id = await save_recommendation(message.from_user.id, data["branch"], message.text)
    await add_bonus(message.from_user.id, BONUS_FOR_RECOMMENDATION, f"Рекомендація #{rec_id}")
    await state.clear()

    branch_name = get_branch_name(data["branch"])
    await message.answer(
        f"✅ Дякуємо за рекомендацію!\n\n"
        f"📍 {branch_name}\n"
        f"🎁 Вам нараховано <b>+{BONUS_FOR_RECOMMENDATION} бонусів</b>!\n\n"
        f"Ми цінуємо вашу думку! 💛",
        reply_markup=get_main_keyboard()
    )

    user = await get_or_create_user(message.from_user.id)
    admin_text = (
        f"💡 <b>Нова рекомендація #{rec_id}</b>\n\n"
        f"👤 {user['full_name']} (@{user['username']})\n"
        f"📍 {branch_name}\n"
        f"💬 {message.text}"
    )
    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Відповісти", callback_data=f"reply_rec_{rec_id}")],
        [InlineKeyboardButton(text="🎁 Нарахувати бонус", callback_data=f"bonus_user_{message.from_user.id}")],
    ])
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, admin_text, reply_markup=admin_kb)
        except Exception:
            pass


# ─── HANDLERS: PREORDER FLOW ─────────────────────────────────────────────────

@router.message(F.text == "🛒 Предзамовлення")
async def preorder_start(message: Message, state: FSMContext):
    await state.update_data(cart=[])
    await state.set_state(PreorderStates.choose_city)
    await message.answer(
        "🛒 <b>Предзамовлення</b>\n\n"
        "Оберіть місто для самовивозу:",
        reply_markup=cities_keyboard()
    )


@router.callback_query(PreorderStates.choose_city, F.data.startswith("city_"))
async def preorder_city(callback: CallbackQuery, state: FSMContext):
    city_id = callback.data.replace("city_", "")
    await state.update_data(city=city_id)
    await state.set_state(PreorderStates.choose_branch)
    await callback.message.edit_text("📌 Оберіть філіал для самовивозу:", reply_markup=branches_keyboard(city_id))


@router.callback_query(PreorderStates.choose_branch, F.data.startswith("branch_"))
async def preorder_branch(callback: CallbackQuery, state: FSMContext):
    branch_id = callback.data.replace("branch_", "")
    await state.update_data(branch=branch_id)
    await state.set_state(PreorderStates.choose_items)
    branch_name = get_branch_name(branch_id)
    await callback.message.edit_text(
        f"📍 {branch_name}\n\n"
        "🍽 Оберіть категорію меню:",
        reply_markup=menu_categories_keyboard()
    )


@router.callback_query(PreorderStates.choose_items, F.data.startswith("menucat_"))
async def preorder_category(callback: CallbackQuery, state: FSMContext):
    cat_id = callback.data.replace("menucat_", "")
    await callback.message.edit_text(
        f"🍽 {MENU[cat_id]['name']}\n\nОберіть позицію:",
        reply_markup=menu_items_keyboard(cat_id)
    )


@router.callback_query(PreorderStates.choose_items, F.data == "menu_back")
async def preorder_back_to_categories(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", [])
    cart_text = ""
    if cart:
        total = sum(item["price"] for item in cart)
        cart_text = f"\n\n🛒 У кошику: {len(cart)} поз. на {total} грн"

    await callback.message.edit_text(
        f"🍽 Оберіть категорію меню:{cart_text}",
        reply_markup=menu_categories_keyboard()
    )


@router.callback_query(PreorderStates.choose_items, F.data.startswith("menuitem_"))
async def preorder_add_item(callback: CallbackQuery, state: FSMContext):
    item_id = callback.data.replace("menuitem_", "")
    item = find_menu_item(item_id)
    if not item:
        await callback.answer("Позицію не знайдено")
        return

    data = await state.get_data()
    cart = data.get("cart", [])
    cart.append({"id": item["id"], "name": item["name"], "price": item["price"]})
    await state.update_data(cart=cart)

    total = sum(i["price"] for i in cart)
    await callback.answer(f"✅ {item['name']} додано! Кошик: {total} грн")


@router.callback_query(PreorderStates.choose_items, F.data == "menu_done")
async def preorder_finish_items(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data.get("cart", [])

    if not cart:
        await callback.answer("🛒 Кошик порожній! Додайте хоча б одну позицію.", show_alert=True)
        return

    total = sum(item["price"] for item in cart)
    items_text = "\n".join(f"  • {item['name']} — {item['price']} грн" for item in cart)

    await state.set_state(PreorderStates.choose_time)
    await callback.message.edit_text(
        f"🛒 <b>Ваше замовлення:</b>\n\n"
        f"{items_text}\n\n"
        f"💰 <b>Всього: {total} грн</b>\n\n"
        f"⏰ Оберіть час самовивозу:",
        reply_markup=pickup_time_keyboard()
    )


@router.callback_query(PreorderStates.choose_time, F.data.startswith("time_"))
async def preorder_time(callback: CallbackQuery, state: FSMContext):
    time_str = callback.data.replace("time_", "")
    await state.update_data(pickup_time=time_str)
    await state.set_state(PreorderStates.write_comment)
    await callback.message.edit_text(
        f"⏰ Самовивіз: {time_str}\n\n"
        "💬 Додайте коментар до замовлення (або /skip):"
    )


@router.message(PreorderStates.write_comment)
async def preorder_comment(message: Message, state: FSMContext):
    comment = "" if message.text == "/skip" else message.text
    await state.update_data(comment=comment)

    data = await state.get_data()
    cart = data["cart"]
    total = sum(item["price"] for item in cart)
    items_text = "\n".join(f"  • {item['name']} — {item['price']} грн" for item in cart)
    branch_name = get_branch_name(data["branch"])
    bonus_earn = int(total * BONUS_PER_ORDER_PERCENT / 100)

    await state.set_state(PreorderStates.confirm)
    confirm_kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Підтвердити", callback_data="preorder_confirm"),
            InlineKeyboardButton(text="❌ Скасувати", callback_data="preorder_cancel"),
        ]
    ])

    await message.answer(
        f"📋 <b>Підтвердіть замовлення:</b>\n\n"
        f"📍 {branch_name}\n"
        f"⏰ Самовивіз: {data['pickup_time']}\n\n"
        f"{items_text}\n\n"
        f"💰 <b>Всього: {total} грн</b>\n"
        f"🎁 Буде нараховано: +{bonus_earn} бонусів\n"
        f"💬 {comment or '(без коментаря)'}",
        reply_markup=confirm_kb
    )


@router.callback_query(PreorderStates.confirm, F.data == "preorder_confirm")
async def preorder_do_confirm(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cart = data["cart"]
    total = sum(item["price"] for item in cart)
    bonus_earn = int(total * BONUS_PER_ORDER_PERCENT / 100)
    items_json = json.dumps(cart, ensure_ascii=False)

    order_id = await save_preorder(
        callback.from_user.id, data["branch"], items_json,
        total, data["pickup_time"], data.get("comment", "")
    )
    await add_bonus(callback.from_user.id, bonus_earn, f"Предзамовлення #{order_id}")

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET total_orders = total_orders + 1 WHERE user_id = ?",
            (callback.from_user.id,)
        )
        await db.commit()

    await state.clear()
    branch_name = get_branch_name(data["branch"])

    await callback.message.edit_text(
        f"✅ <b>Замовлення #{order_id} оформлено!</b>\n\n"
        f"📍 {branch_name}\n"
        f"⏰ Самовивіз: {data['pickup_time']}\n"
        f"💰 Сума: {total} грн\n"
        f"🎁 Нараховано: +{bonus_earn} бонусів\n\n"
        f"Очікуйте підтвердження від закладу! 🙏"
    )
    await callback.message.answer("Головне меню:", reply_markup=get_main_keyboard())

    # Уведомление админам
    user = await get_or_create_user(callback.from_user.id)
    items_text = "\n".join(f"  • {item['name']} — {item['price']} грн" for item in cart)
    admin_text = (
        f"🛒 <b>Нове предзамовлення #{order_id}</b>\n\n"
        f"👤 {user['full_name']} (@{user['username']})\n"
        f"📞 {user.get('phone', 'не вказано')}\n"
        f"📍 {branch_name}\n"
        f"⏰ Самовивіз: {data['pickup_time']}\n\n"
        f"{items_text}\n\n"
        f"💰 <b>Всього: {total} грн</b>\n"
        f"💬 {data.get('comment') or '(без коментаря)'}"
    )
    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Прийняти", callback_data=f"order_accept_{order_id}")],
        [InlineKeyboardButton(text="❌ Відхилити", callback_data=f"order_reject_{order_id}")],
        [InlineKeyboardButton(text="✅ Готово", callback_data=f"order_ready_{order_id}")],
    ])
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, admin_text, reply_markup=admin_kb)
        except Exception:
            pass


@router.callback_query(PreorderStates.confirm, F.data == "preorder_cancel")
async def preorder_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Замовлення скасовано.")
    await callback.message.answer("Головне меню:", reply_markup=get_main_keyboard())


# ─── HANDLERS: ORDER STATUS (ADMIN) ──────────────────────────────────────────

@router.callback_query(F.data.startswith("order_accept_"))
async def admin_accept_order(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    order_id = int(callback.data.replace("order_accept_", ""))
    await update_preorder_status(order_id, "accepted")
    order = await get_preorder_by_id(order_id)
    if order:
        try:
            await bot.send_message(
                order["user_id"],
                f"✅ Ваше замовлення <b>#{order_id}</b> прийнято!\n"
                f"⏰ Чекаємо вас: {order['pickup_time']}"
            )
        except Exception:
            pass
    await callback.answer("Замовлення прийнято!")
    await callback.message.edit_text(callback.message.text + "\n\n✅ <b>ПРИЙНЯТО</b>")


@router.callback_query(F.data.startswith("order_reject_"))
async def admin_reject_order(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    order_id = int(callback.data.replace("order_reject_", ""))
    await update_preorder_status(order_id, "rejected")
    order = await get_preorder_by_id(order_id)
    if order:
        try:
            await bot.send_message(
                order["user_id"],
                f"❌ На жаль, замовлення <b>#{order_id}</b> не може бути виконано.\n"
                f"Зверніться за деталями."
            )
        except Exception:
            pass
    await callback.answer("Замовлення відхилено")
    await callback.message.edit_text(callback.message.text + "\n\n❌ <b>ВІДХИЛЕНО</b>")


@router.callback_query(F.data.startswith("order_ready_"))
async def admin_ready_order(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    order_id = int(callback.data.replace("order_ready_", ""))
    await update_preorder_status(order_id, "ready")
    order = await get_preorder_by_id(order_id)
    if order:
        try:
            await bot.send_message(
                order["user_id"],
                f"🎉 Замовлення <b>#{order_id}</b> готове!\n"
                f"Чекаємо вас у закладі! Смачного! 🍽"
            )
        except Exception:
            pass
    await callback.answer("Клієнт оповіщений!")
    await callback.message.edit_text(callback.message.text + "\n\n🎉 <b>ГОТОВО</b>")


# ─── HANDLERS: ADMIN REPLIES TO FEEDBACK / RECOMMENDATIONS ───────────────────

@router.callback_query(F.data.startswith("reply_fb_"))
async def admin_reply_fb_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    fb_id = int(callback.data.replace("reply_fb_", ""))
    await state.update_data(reply_fb_id=fb_id)
    await state.set_state(AdminReplyStates.write_reply_feedback)
    await callback.message.answer(f"✏️ Напишіть відповідь на відгук #{fb_id}:")


@router.message(AdminReplyStates.write_reply_feedback)
async def admin_reply_fb_send(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    data = await state.get_data()
    fb_id = data["reply_fb_id"]
    await reply_to_feedback(fb_id, message.text)
    fb = await get_feedback_by_id(fb_id)
    await state.clear()

    if fb:
        try:
            await bot.send_message(
                fb["user_id"],
                f"📩 <b>Відповідь від PokeWay</b> на ваш відгук #{fb_id}:\n\n"
                f"💬 {message.text}\n\n"
                f"Дякуємо, що залишились на зв'язку! 💛"
            )
        except Exception:
            pass

    await message.answer(f"✅ Відповідь на відгук #{fb_id} надіслана!", reply_markup=get_admin_keyboard())


@router.callback_query(F.data.startswith("reply_rec_"))
async def admin_reply_rec_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    rec_id = int(callback.data.replace("reply_rec_", ""))
    await state.update_data(reply_rec_id=rec_id)
    await state.set_state(AdminReplyStates.write_reply_recommendation)
    await callback.message.answer(f"✏️ Напишіть відповідь на рекомендацію #{rec_id}:")


@router.message(AdminReplyStates.write_reply_recommendation)
async def admin_reply_rec_send(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    data = await state.get_data()
    rec_id = data["reply_rec_id"]
    await reply_to_recommendation(rec_id, message.text)
    rec = await get_recommendation_by_id(rec_id)
    await state.clear()

    if rec:
        try:
            await bot.send_message(
                rec["user_id"],
                f"📩 <b>Відповідь від PokeWay</b> на вашу рекомендацію #{rec_id}:\n\n"
                f"💬 {message.text}\n\n"
                f"Дякуємо за вашу ідею! 💡"
            )
        except Exception:
            pass

    await message.answer(f"✅ Відповідь на рекомендацію #{rec_id} надіслана!", reply_markup=get_admin_keyboard())


# ─── HANDLERS: ADMIN BONUS ───────────────────────────────────────────────────

@router.callback_query(F.data.startswith("bonus_user_"))
async def admin_bonus_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    target_user_id = int(callback.data.replace("bonus_user_", ""))
    await state.update_data(bonus_target=target_user_id)
    await state.set_state(AdminReplyStates.write_bonus_amount)
    await callback.message.answer(
        f"🎁 Введіть кількість бонусів для нарахування користувачу {target_user_id}:"
    )


@router.message(AdminReplyStates.write_bonus_amount)
async def admin_bonus_send(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        amount = int(message.text)
    except ValueError:
        await message.answer("❌ Введіть число!")
        return

    data = await state.get_data()
    target_id = data["bonus_target"]
    await add_bonus(target_id, amount, "Бонус від адміністрації")
    await state.clear()

    try:
        await bot.send_message(
            target_id,
            f"🎁 Вам нараховано <b>+{amount} бонусів</b> від PokeWay!\n"
            f"Дякуємо за вашу лояльність! 💛"
        )
    except Exception:
        pass

    await message.answer(f"✅ {amount} бонусів нараховано!", reply_markup=get_admin_keyboard())


# ─── HANDLERS: ADMIN PANEL ───────────────────────────────────────────────────

@router.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    stats = await get_stats()

    text = (
        f"📊 <b>Статистика PokeWay Bot</b>\n\n"
        f"👥 Користувачів: {stats['users']}\n"
        f"📝 Відгуків: {stats['feedback_total']} (⭐ середня: {stats['avg_rating']})\n"
        f"❓ Невідповіданих відгуків: {stats['feedback_unanswered']}\n"
        f"💡 Невідповіданих рекомендацій: {stats['recs_unanswered']}\n"
        f"🛒 Предзамовлень всього: {stats['preorders_total']}\n"
        f"🆕 Нових предзамовлень: {stats['preorders_new']}\n\n"
    )

    if stats["by_city"]:
        text += "<b>По містах:</b>\n"
        for city, count in stats["by_city"].items():
            city_name = CITIES.get(city, {}).get("name", city)
            text += f"  {city_name}: {count}\n"
        text += "\n"

    if stats["branch_ratings"]:
        text += "<b>Рейтинг філіалів:</b>\n"
        for branch_id, data in stats["branch_ratings"].items():
            text += f"  {get_branch_name(branch_id)}: ⭐{data['avg']} ({data['count']} відгуків)\n"

    await callback.message.edit_text(text, reply_markup=get_admin_keyboard())


@router.callback_query(F.data == "admin_feedback")
async def admin_feedback_list(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    items = await get_unanswered_feedback()
    if not items:
        await callback.answer("Немає невідповіданих відгуків!", show_alert=True)
        return

    for fb in items[:5]:
        branch_name = get_branch_name(fb["branch_id"])
        text = (
            f"📝 <b>Відгук #{fb['id']}</b>\n"
            f"👤 {fb['full_name']} (@{fb['username']})\n"
            f"📍 {branch_name}\n"
            f"⭐ {'⭐' * fb['rating']}\n"
            f"💬 {fb['text'] or '(без тексту)'}\n"
            f"📅 {fb['created_at']}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💬 Відповісти", callback_data=f"reply_fb_{fb['id']}")],
        ])
        await callback.message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "admin_recs")
async def admin_recs_list(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    items = await get_unanswered_recommendations()
    if not items:
        await callback.answer("Немає невідповіданих рекомендацій!", show_alert=True)
        return

    for rec in items[:5]:
        branch_name = get_branch_name(rec["branch_id"])
        text = (
            f"💡 <b>Рекомендація #{rec['id']}</b>\n"
            f"👤 {rec['full_name']} (@{rec['username']})\n"
            f"📍 {branch_name}\n"
            f"💬 {rec['text']}\n"
            f"📅 {rec['created_at']}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💬 Відповісти", callback_data=f"reply_rec_{rec['id']}")],
        ])
        await callback.message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "admin_preorders")
async def admin_preorders_list(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    items = await get_new_preorders()
    if not items:
        await callback.answer("Немає нових предзамовлень!", show_alert=True)
        return

    for order in items[:5]:
        branch_name = get_branch_name(order["branch_id"])
        cart = json.loads(order["items"])
        items_text = "\n".join(f"  • {item['name']} — {item['price']} грн" for item in cart)
        text = (
            f"🛒 <b>Предзамовлення #{order['id']}</b>\n"
            f"👤 {order['full_name']} (@{order['username']})\n"
            f"📞 {order.get('phone', 'не вказано')}\n"
            f"📍 {branch_name}\n"
            f"⏰ {order['pickup_time']}\n\n"
            f"{items_text}\n\n"
            f"💰 {order['total_price']} грн\n"
            f"💬 {order.get('comment') or '(без коментаря)'}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Прийняти", callback_data=f"order_accept_{order['id']}")],
            [InlineKeyboardButton(text="❌ Відхилити", callback_data=f"order_reject_{order['id']}")],
            [InlineKeyboardButton(text="🎉 Готово", callback_data=f"order_ready_{order['id']}")],
        ])
        await callback.message.answer(text, reply_markup=kb)


# ─── HANDLERS: ADMIN BROADCAST ───────────────────────────────────────────────

@router.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 Всім", callback_data="broadcast_all")],
        [InlineKeyboardButton(text="🏙 Миколаїв", callback_data="broadcast_mykolaiv")],
        [InlineKeyboardButton(text="🌊 Одеса", callback_data="broadcast_odesa")],
        [InlineKeyboardButton(text="⛏ Кривий Ріг", callback_data="broadcast_kryvyi_rih")],
    ])
    await callback.message.edit_text("📢 Оберіть аудиторію розсилки:", reply_markup=kb)


@router.callback_query(F.data.startswith("broadcast_"))
async def admin_broadcast_audience(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    target = callback.data.replace("broadcast_", "")
    await state.update_data(broadcast_target=target)
    await state.set_state(AdminReplyStates.write_broadcast)
    await callback.message.edit_text(
        f"📢 Аудиторія: <b>{target}</b>\n\n"
        "Напишіть текст розсилки (підтримується HTML):"
    )


@router.message(AdminReplyStates.write_broadcast)
async def admin_broadcast_send(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    data = await state.get_data()
    target = data["broadcast_target"]
    await state.clear()

    if target == "all":
        user_ids = await get_all_user_ids()
    else:
        user_ids = await get_user_ids_by_city(target)

    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await bot.send_message(uid, message.text)
            sent += 1
            await asyncio.sleep(0.05)  # rate limiting
        except Exception:
            failed += 1

    await message.answer(
        f"📢 Розсилка завершена!\n\n"
        f"✅ Надіслано: {sent}\n"
        f"❌ Помилок: {failed}",
        reply_markup=get_admin_keyboard()
    )


# ─── HANDLERS: BACK NAVIGATION ───────────────────────────────────────────────

@router.callback_query(F.data == "back_to_cities")
async def back_to_cities(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("🏙 Оберіть місто:", reply_markup=cities_keyboard())


# ─── CATCH-ALL FOR UNKNOWN MESSAGES ──────────────────────────────────────────

@router.message(StateFilter(None))
async def catch_all(message: Message):
    await message.answer(
        "Скористайтесь меню нижче або натисніть /start 👇",
        reply_markup=get_main_keyboard()
    )


# ─── MAIN ─────────────────────────────────────────────────────────────────────

async def main():
    global bot
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await init_db()
    logger.info("PokeWay Bot started!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
