from __future__ import annotations

import logging
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("beautybot")

(
    STATE_SUBSCRIPTION,
    STATE_GROUP,
    STATE_WARMUP_1,
    STATE_WARMUP_2,
    STATE_RELATION,
    STATE_EVENT_CONFIRM,
    STATE_LAST_NAME,
    STATE_FIRST_NAME,
    STATE_MIDDLE_NAME,
    STATE_PHONE,
    STATE_CITY,
    STATE_WORKPLACE,
    STATE_PROFESSION,
    STATE_SEMINARS,
) = range(14)

GROUP_OPTIONS = {
    "group:study": "Учусь",
    "group:master": "Мастер",
    "group:walker": "Прохожий",
}

RELATION_OPTIONS = {
    "relation:client": "Я клиент",
    "relation:master": "Я мастер",
    "relation:start": "Хочу начать работать в этой сфере",
    "relation:growth": "Хочу расти в профессии и участвовать в фэшн-показах и чемпионатах",
}

SEMINARS = [
    "Укладки",
    "Причёски: база",
    "Причёски: коммерческие, вечерние, свадебные",
    "Стрижки женские: классика",
    "Стрижки женские: модные",
    "Стрижки мужские: классика",
    "Стрижки мужские: модные",
    "Колористика",
    "Блонд",
    "Быстрые техники окрашивания",
    "Макияж коммерческий",
    "Макияж свадебный/вечерний",
    "Макияж для фотосессий",
    "Макияж для себя",
    "База парикмахер с нуля",
]

WARMUP_1_TEXT = """🔥 Екатерина Рыбакова

• 18 лет в профессии
• мастер-тренер международного класса
• академик парикмахерского искусства
• серебряный призёр чемпионата мира GKot 2025 по стрижкам
• чемпионка в командном первенстве 2024
• работала с Александром Роговым и Владом Лисовцом
• 8 лет была стилистом и визажистом на неделе моды SFW
• основатель салона и Академии красоты в Ростове-на-Дону
"""

WARMUP_2_TEXT = """✨ Что вы получаете в Академии

В Академии проходят самые актуальные мастер-классы и семинары бьюти-индустрии.

Вас ждёт:
• актуальные техники и практика от сильных тренеров
• полезные профессиональные знакомства
• сертификаты о повышении квалификации
• возможность попасть в команду на фэшн-показы по России

Мы также организуем мастер-классы под конкретный запрос аудитории.
"""


@dataclass(frozen=True)
class Settings:
    bot_token: str
    channel_chat: str | None
    channel_url: str | None
    instagram_url: str
    follow_url: str
    event_date: str
    event_place: str
    db_path: Path
    admin_chat_id: int | None

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.getenv("BOT_TOKEN")
        if not token:
            raise RuntimeError("BOT_TOKEN is required")

        channel_chat = os.getenv("CHANNEL_CHAT")
        channel_url = os.getenv("CHANNEL_URL")
        if not channel_url and channel_chat and channel_chat.startswith("@"):
            channel_url = f"https://t.me/{channel_chat[1:]}"

        instagram_url = os.getenv("INSTAGRAM_URL", "https://instagram.com/lookzone")
        follow_url = os.getenv("FOLLOW_URL", channel_url or instagram_url)
        event_date = os.getenv("EVENT_DATE", "12 марта")
        event_place = os.getenv(
            "EVENT_PLACE",
            "Пространство Академии Екатерины Рыбаковой, Ростов-на-Дону",
        )
        db_path = Path(os.getenv("DB_PATH", "/app/data/leads.db"))

        admin_chat_id_raw = os.getenv("ADMIN_CHAT_ID")
        admin_chat_id = int(admin_chat_id_raw) if admin_chat_id_raw else None

        return cls(
            bot_token=token,
            channel_chat=channel_chat,
            channel_url=channel_url,
            instagram_url=instagram_url,
            follow_url=follow_url,
            event_date=event_date,
            event_place=event_place,
            db_path=db_path,
            admin_chat_id=admin_chat_id,
        )


def get_settings(context: ContextTypes.DEFAULT_TYPE) -> Settings:
    return context.application.bot_data["settings"]


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.split()).strip()


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                username TEXT,
                full_name TEXT,
                group_type TEXT,
                relation TEXT,
                event_response TEXT,
                last_name TEXT,
                first_name TEXT,
                middle_name TEXT,
                phone TEXT,
                city TEXT,
                workplace TEXT,
                profession TEXT,
                seminars TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def save_lead(settings: Settings, telegram_id: int, username: str | None, full_name: str, data: dict) -> None:
    seminars = data.get("seminars") or []
    seminars_text = ", ".join(seminars)
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute(
            """
            INSERT INTO leads (
                telegram_id, username, full_name, group_type, relation, event_response,
                last_name, first_name, middle_name, phone, city, workplace, profession, seminars
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                telegram_id,
                username,
                full_name,
                data.get("group_type"),
                data.get("relation"),
                data.get("event_response"),
                data.get("last_name"),
                data.get("first_name"),
                data.get("middle_name"),
                data.get("phone"),
                data.get("city"),
                data.get("workplace"),
                data.get("profession"),
                seminars_text,
            ),
        )


async def notify_admin(context: ContextTypes.DEFAULT_TYPE, data: dict) -> None:
    settings = get_settings(context)
    if not settings.admin_chat_id:
        return

    user = data.get("telegram_user")
    if not user:
        return

    seminars = data.get("seminars") or []
    seminars_text = ", ".join(seminars) if seminars else "-"

    text = (
        "Новая анкета\n\n"
        f"Пользователь: {user.full_name} (@{user.username or '-'})\n"
        f"Группа: {data.get('group_type', '-')}\n"
        f"Отношение к индустрии: {data.get('relation', '-')}\n"
        f"Решение по встрече: {data.get('event_response', '-')}\n"
        f"Фамилия: {data.get('last_name', '-')}\n"
        f"Имя: {data.get('first_name', '-')}\n"
        f"Отчество: {data.get('middle_name', '-')}\n"
        f"Телефон: {data.get('phone', '-')}\n"
        f"Город: {data.get('city', '-')}\n"
        f"Место работы: {data.get('workplace', '-')}\n"
        f"Профессия: {data.get('profession', '-')}\n"
        f"Интересующие семинары: {seminars_text}"
    )

    try:
        await context.bot.send_message(chat_id=settings.admin_chat_id, text=text)
    except TelegramError:
        logger.exception("Failed to notify admin")


def subscription_keyboard(settings: Settings) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if settings.channel_url:
        rows.append([InlineKeyboardButton("📢 Подписаться на канал", url=settings.channel_url)])
    rows.append([InlineKeyboardButton("✅ Проверить подписку", callback_data="check_subscription")])
    return InlineKeyboardMarkup(rows)


def group_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🎓 Учусь", callback_data="group:study")],
            [InlineKeyboardButton("✂️ Мастер", callback_data="group:master")],
            [InlineKeyboardButton("👀 Прохожий", callback_data="group:walker")],
        ]
    )


def warmup_1_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("➡️ Дальше", callback_data="warmup1:next")]]
    )


def warmup_2_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("📝 Перейти к анкете", callback_data="warmup2:next")]]
    )


def relation_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("💅 Я клиент", callback_data="relation:client")],
            [InlineKeyboardButton("✂️ Я мастер", callback_data="relation:master")],
            [
                InlineKeyboardButton(
                    "🚀 Хочу начать работать в этой сфере",
                    callback_data="relation:start",
                )
            ],
            [
                InlineKeyboardButton(
                    "🏆 Хочу расти в профессии",
                    callback_data="relation:growth",
                )
            ],
        ]
    )


def event_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🔥 Я обязательно воспользуюсь этой возможностью!",
                    callback_data="event:yes",
                )
            ],
            [InlineKeyboardButton("🙂 К сожалению, не могу", callback_data="event:no")],
        ]
    )


def seminars_keyboard(selected: set[int]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for idx, item in enumerate(SEMINARS):
        marker = "✅" if idx in selected else "▫️"
        rows.append([InlineKeyboardButton(f"{marker} {item}", callback_data=f"seminar:{idx}")])
    rows.append([InlineKeyboardButton("Готово", callback_data="seminar:done")])
    return InlineKeyboardMarkup(rows)


async def is_subscribed(
    context: ContextTypes.DEFAULT_TYPE,
    channel_chat: str,
    user_id: int,
) -> tuple[bool, str | None]:
    try:
        member = await context.bot.get_chat_member(chat_id=channel_chat, user_id=user_id)
    except TelegramError:
        logger.exception("Subscription check failed")
        return (
            False,
            "Не удалось проверить подписку. Проверьте, что бот добавлен в канал и имеет доступ к участникам.",
        )

    status = getattr(member, "status", "")
    if status in {"left", "kicked"}:
        return False, "Похоже, вы пока не подписаны на канал."

    if status == "restricted":
        return bool(getattr(member, "is_member", False)), "Похоже, вы пока не подписаны на канал."

    return True, None


async def edit_callback_message(
    query,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    disable_web_page_preview: bool | None = None,
) -> None:
    if not query.message:
        return

    try:
        await query.edit_message_text(
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=disable_web_page_preview,
        )
        return
    except BadRequest as exc:
        if "Message is not modified" in str(exc):
            return
        logger.exception("Failed to edit message. Falling back to sending a new one.")
    except TelegramError:
        logger.exception("Failed to edit message. Falling back to sending a new one.")

    await query.message.reply_text(
        text=text,
        reply_markup=reply_markup,
        disable_web_page_preview=disable_web_page_preview,
    )


async def ask_group(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    prompt = "👋 К какой группе вы себя относите?"
    query = update.callback_query
    if query:
        await edit_callback_message(
            query,
            text=prompt,
            reply_markup=group_keyboard(),
        )
        return STATE_GROUP

    if update.effective_chat is None:
        return ConversationHandler.END

    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=prompt,
        reply_markup=group_keyboard(),
    )
    return STATE_GROUP


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    if update.effective_user:
        context.user_data["telegram_user"] = update.effective_user

    settings = get_settings(context)
    if not update.message:
        return ConversationHandler.END

    if settings.channel_chat:
        await update.message.reply_text(
            "💖 Добро пожаловать!\n\n"
            "Чтобы продолжить, подпишитесь на канал и нажмите кнопку проверки 👇",
            reply_markup=subscription_keyboard(settings),
            disable_web_page_preview=True,
        )
        return STATE_SUBSCRIPTION

    return await ask_group(update, context)


async def check_subscription(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.from_user:
        return STATE_SUBSCRIPTION

    settings = get_settings(context)
    if not settings.channel_chat:
        await query.answer()
        return await ask_group(update, context)

    ok, reason = await is_subscribed(context, settings.channel_chat, query.from_user.id)
    if not ok:
        await query.answer(reason or "❌ Подписка не подтверждена.", show_alert=True)
        return STATE_SUBSCRIPTION

    await query.answer("✅ Подписка подтверждена.")
    return await ask_group(update, context)


async def select_group(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query:
        return STATE_GROUP

    selected = GROUP_OPTIONS.get(query.data or "")
    if not selected:
        await query.answer("Выберите вариант кнопкой.", show_alert=True)
        return STATE_GROUP

    context.user_data["group_type"] = selected
    await query.answer()
    await edit_callback_message(
        query,
        text=WARMUP_1_TEXT,
        reply_markup=warmup_1_keyboard(),
    )
    return STATE_WARMUP_1


async def show_warmup_2(update: Update, _: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query:
        return STATE_WARMUP_1

    await query.answer()
    await edit_callback_message(
        query,
        text=WARMUP_2_TEXT,
        reply_markup=warmup_2_keyboard(),
    )
    return STATE_WARMUP_2


async def ask_relation(update: Update, _: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query:
        return STATE_WARMUP_2

    await query.answer()
    await edit_callback_message(
        query,
        text="💬 Какое у вас отношение к индустрии красоты?",
        reply_markup=relation_keyboard(),
    )
    return STATE_RELATION


async def process_relation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.from_user:
        return STATE_RELATION

    relation = RELATION_OPTIONS.get(query.data or "")
    if not relation:
        await query.answer("Выберите вариант кнопкой.", show_alert=True)
        return STATE_RELATION

    context.user_data["relation"] = relation
    settings = get_settings(context)
    await query.answer()

    if query.data == "relation:client":
        await edit_callback_message(
            query,
            text=(
                "💖 Спасибо за ответ!\n\n"
                "Приглашаем вас в пространство салона Look Zone.\n"
                f"Посмотреть работы и записаться можно здесь: {settings.instagram_url}"
            ),
            disable_web_page_preview=True,
        )
        user = query.from_user
        save_lead(settings, user.id, user.username, user.full_name, context.user_data)
        await notify_admin(context, context.user_data)
        return ConversationHandler.END

    await edit_callback_message(
        query,
        text=(
            "🥂 Приглашаем вас на фуршет для личного знакомства с чемпионами мира "
            f"{settings.event_date} в {settings.event_place}.\n\n"
            "Вы сможете в непринуждённой обстановке задать вопросы, познакомиться с "
            "международными тренерами-стилистами и прикоснуться к закулисью "
            "фэшн-показов и чемпионатов мира по парикмахерскому искусству ✨"
        ),
        reply_markup=event_keyboard(),
    )
    return STATE_EVENT_CONFIRM


async def process_event_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.from_user:
        return STATE_EVENT_CONFIRM

    settings = get_settings(context)

    if query.data == "event:no":
        context.user_data["event_response"] = "К сожалению, не могу"
        await query.answer()
        await edit_callback_message(
            query,
            text=(
                "🙂 Понимаем.\n\n"
                "Тогда следите за новыми мастер-классами и событиями по ссылке:\n"
                f"{settings.follow_url}\n\n"
                "Будем рады видеть вас на следующих встречах 💫"
            ),
            disable_web_page_preview=True,
        )

        user = query.from_user
        save_lead(settings, user.id, user.username, user.full_name, context.user_data)
        await notify_admin(context, context.user_data)
        return ConversationHandler.END

    if query.data != "event:yes":
        await query.answer("Выберите вариант кнопкой.", show_alert=True)
        return STATE_EVENT_CONFIRM

    context.user_data["event_response"] = "Я обязательно воспользуюсь этой возможностью!"
    await query.answer()
    await edit_callback_message(
        query,
        text="🔥 Отлично! Давайте заполним анкету.\n\n✍️ Введите фамилию:",
    )
    return STATE_LAST_NAME


async def capture_last_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return STATE_LAST_NAME

    text = clean_text(update.message.text if update.message else "")
    if not text:
        await update.message.reply_text("✍️ Введите фамилию текстом.")
        return STATE_LAST_NAME

    context.user_data["last_name"] = text
    await update.message.reply_text("👤 Имя:")
    return STATE_FIRST_NAME


async def capture_first_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return STATE_FIRST_NAME

    text = clean_text(update.message.text if update.message else "")
    if not text:
        await update.message.reply_text("👤 Введите имя текстом.")
        return STATE_FIRST_NAME

    context.user_data["first_name"] = text
    await update.message.reply_text("👤 Отчество (если нет, напишите \"-\"):")
    return STATE_MIDDLE_NAME


async def capture_middle_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return STATE_MIDDLE_NAME

    text = clean_text(update.message.text if update.message else "")
    if not text:
        await update.message.reply_text("👤 Введите отчество или \"-\".")
        return STATE_MIDDLE_NAME

    context.user_data["middle_name"] = text
    phone_keyboard = ReplyKeyboardMarkup(
        [[KeyboardButton("Поделиться контактом", request_contact=True)]],
        one_time_keyboard=True,
        resize_keyboard=True,
    )
    await update.message.reply_text(
        "📞 Телефон:\n"
        "Можно отправить номер вручную или нажать кнопку «Поделиться контактом».",
        reply_markup=phone_keyboard,
    )
    return STATE_PHONE


async def capture_phone_from_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return STATE_PHONE

    text = clean_text(update.message.text if update.message else "")
    if not text:
        await update.message.reply_text("📞 Введите телефон текстом или отправьте контакт.")
        return STATE_PHONE

    context.user_data["phone"] = text
    await update.message.reply_text("🌍 Город:", reply_markup=ReplyKeyboardRemove())
    return STATE_CITY


async def capture_phone_from_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message or not update.message.contact:
        if update.message:
            await update.message.reply_text(
                "📞 Отправьте контакт кнопкой или введите номер вручную."
            )
        return STATE_PHONE

    context.user_data["phone"] = clean_text(update.message.contact.phone_number)
    await update.message.reply_text("🌍 Город:", reply_markup=ReplyKeyboardRemove())
    return STATE_CITY


async def capture_city(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return STATE_CITY

    text = clean_text(update.message.text if update.message else "")
    if not text:
        await update.message.reply_text("🌍 Введите город текстом.")
        return STATE_CITY

    context.user_data["city"] = text
    await update.message.reply_text("🏢 Место работы:")
    return STATE_WORKPLACE


async def capture_workplace(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return STATE_WORKPLACE

    text = clean_text(update.message.text if update.message else "")
    if not text:
        await update.message.reply_text("🏢 Введите место работы текстом.")
        return STATE_WORKPLACE

    context.user_data["workplace"] = text
    await update.message.reply_text("💼 Профессия:")
    return STATE_PROFESSION


async def capture_profession(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return STATE_PROFESSION

    text = clean_text(update.message.text if update.message else "")
    if not text:
        await update.message.reply_text("💼 Введите профессию текстом.")
        return STATE_PROFESSION

    context.user_data["profession"] = text
    context.user_data["seminars_selected"] = set()
    await update.message.reply_text(
        "🎯 Какие семинары вам интересны?\n"
        "Выберите один или несколько вариантов и нажмите «Готово».",
        reply_markup=seminars_keyboard(set()),
    )
    return STATE_SEMINARS


async def process_seminars(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if not query or not query.from_user:
        return STATE_SEMINARS

    data = query.data or ""
    selected: set[int] = context.user_data.setdefault("seminars_selected", set())

    if data == "seminar:done":
        if not selected:
            await query.answer("Выберите хотя бы один семинар.", show_alert=True)
            return STATE_SEMINARS

        seminars = [SEMINARS[idx] for idx in sorted(selected)]
        context.user_data["seminars"] = seminars

        settings = get_settings(context)
        user = query.from_user
        save_lead(settings, user.id, user.username, user.full_name, context.user_data)
        await notify_admin(context, context.user_data)

        await query.answer()
        await edit_callback_message(
            query,
            text=(
                "✅ Спасибо! Анкета заполнена.\n"
                "Мы свяжемся с вами по указанным контактам 🤝"
            ),
        )
        return ConversationHandler.END

    if not data.startswith("seminar:"):
        await query.answer("Используйте кнопки ниже.", show_alert=True)
        return STATE_SEMINARS

    try:
        idx = int(data.split(":", maxsplit=1)[1])
    except ValueError:
        await query.answer("Некорректный выбор.", show_alert=True)
        return STATE_SEMINARS

    if idx < 0 or idx >= len(SEMINARS):
        await query.answer("Некорректный выбор.", show_alert=True)
        return STATE_SEMINARS

    if idx in selected:
        selected.remove(idx)
    else:
        selected.add(idx)

    await query.answer()
    if query.message:
        await query.edit_message_reply_markup(reply_markup=seminars_keyboard(selected))
    return STATE_SEMINARS


async def remind_use_buttons(update: Update, _: ContextTypes.DEFAULT_TYPE) -> int | None:
    if update.message:
        await update.message.reply_text("👇 Пожалуйста, используйте кнопки в сообщении выше.")
    return None


async def cancel(update: Update, _: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message:
        await update.message.reply_text(
            "⛔ Диалог остановлен. Чтобы начать заново, отправьте /start",
            reply_markup=ReplyKeyboardRemove(),
        )
    return ConversationHandler.END


def build_conversation_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            STATE_SUBSCRIPTION: [
                CallbackQueryHandler(check_subscription, pattern=r"^check_subscription$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, remind_use_buttons),
            ],
            STATE_GROUP: [
                CallbackQueryHandler(select_group, pattern=r"^group:"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, remind_use_buttons),
            ],
            STATE_WARMUP_1: [
                CallbackQueryHandler(show_warmup_2, pattern=r"^warmup1:next$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, remind_use_buttons),
            ],
            STATE_WARMUP_2: [
                CallbackQueryHandler(ask_relation, pattern=r"^warmup2:next$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, remind_use_buttons),
            ],
            STATE_RELATION: [
                CallbackQueryHandler(process_relation, pattern=r"^relation:"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, remind_use_buttons),
            ],
            STATE_EVENT_CONFIRM: [
                CallbackQueryHandler(process_event_choice, pattern=r"^event:"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, remind_use_buttons),
            ],
            STATE_LAST_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, capture_last_name)],
            STATE_FIRST_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, capture_first_name)],
            STATE_MIDDLE_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, capture_middle_name)],
            STATE_PHONE: [
                MessageHandler(filters.CONTACT, capture_phone_from_contact),
                MessageHandler(filters.TEXT & ~filters.COMMAND, capture_phone_from_text),
            ],
            STATE_CITY: [MessageHandler(filters.TEXT & ~filters.COMMAND, capture_city)],
            STATE_WORKPLACE: [MessageHandler(filters.TEXT & ~filters.COMMAND, capture_workplace)],
            STATE_PROFESSION: [MessageHandler(filters.TEXT & ~filters.COMMAND, capture_profession)],
            STATE_SEMINARS: [CallbackQueryHandler(process_seminars, pattern=r"^seminar:")],
        },
        fallbacks=[CommandHandler("cancel", cancel), CommandHandler("start", start)],
        allow_reentry=True,
    )


def main() -> None:
    settings = Settings.from_env()
    init_db(settings.db_path)

    app = Application.builder().token(settings.bot_token).build()
    app.bot_data["settings"] = settings
    app.add_handler(build_conversation_handler())

    logger.info("Bot started")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
