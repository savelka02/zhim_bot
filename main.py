# -*- coding: utf-8 -*-
"""
Главный файл бота. Запускает polling и обрабатывает сообщения.
"""

import math
import json
import telebot
from telebot import types
import config
import database as db


# ========== КНОПКИ ==========

BTN_CALC = "🏋️ Калькулятор 1ПМ"
BTN_PROGRAMS = "📋 Программы"
BTN_REVIEWS = "⭐ Отзывы"
BTN_TRAINER = "💬 Тренер"
MENU_BUTTONS = [BTN_CALC, BTN_PROGRAMS, BTN_REVIEWS, BTN_TRAINER]

BTN_ADMIN_USERS = "👥 Пользователи"
BTN_ADMIN_CALCS = "📊 Расчёты"
BTN_ADMIN_PROGRAMS = "📝 Программы"
BTN_ADMIN_SETTINGS = "⚙️ Настройки"
BTN_ADMIN_BROADCAST = "📢 Рассылка"
BTN_ADMIN_EXIT = "⬅️ Выйти"
ADMIN_MENU_BUTTONS = [
    BTN_ADMIN_USERS, BTN_ADMIN_CALCS, BTN_ADMIN_PROGRAMS,
    BTN_ADMIN_SETTINGS, BTN_ADMIN_BROADCAST, BTN_ADMIN_EXIT
]


# ========== БОТ И СОСТОЯНИЯ ==========

bot = telebot.TeleBot(config.BOT_TOKEN)

admin_users = set()   # авторизованные админы (в памяти)
user_states = {}      # состояния: uid -> (state, data)

# Значения по умолчанию (используются, если в БД ничего нет)
DEFAULTS = {
    "welcome_text": config.WELCOME_TEXT,
    "calc_explanation": config.CALC_EXPLANATION,
    "paid_description": config.PAID_DESCRIPTION,
    "payment_text": config.PAYMENT_TEXT,
    "reviews_text": config.REVIEWS_TEXT,
    "free_programs": json.dumps(config.FREE_PROGRAMS, ensure_ascii=False),
    "reviews_channel": config.REVIEWS_CHANNEL,
    "trainer_username": config.TRAINER_USERNAME,
    "price_rub": str(config.PRICE_RUB),
}


def get_setting(key):
    """Берёт значение из БД, если нет — из DEFAULTS."""
    v = db.get_setting(key)
    if v is None:
        return DEFAULTS.get(key, "")
    return v


def get_programs():
    try:
        return json.loads(get_setting("free_programs"))
    except Exception:
        return config.FREE_PROGRAMS


def safe(text):
    """Экранирует HTML-символы в тексте."""
    if text is None:
        return ""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ========== РАСЧЁТ 1ПМ ==========

def calculate_1rm(weight, reps):
    """Возвращает (словарь формул, среднее с округлением до 0.5)."""
    w = float(weight)
    r = int(reps)
    results = {
        "Эпли":     w * (1 + 0.0333 * r),
        "Бжицки":   w * 36 / (37 - r),
        "Лэндера":  (100 * w) / (101.3 - 2.67123 * r),
        "Ломбарди": w * (r ** 0.10),
        "Мэйхью":   (100 * w) / (52.2 + 41.9 * math.exp(-0.055 * r)),
        "О'Коннор": w * (1 + 0.025 * r),
        "Ватана":   (100 * w) / (48.8 + 53.8 * math.exp(-0.075 * r)),
    }
    avg = sum(results.values()) / len(results)
    avg_rounded = round(avg * 2) / 2
    return results, avg_rounded


# ========== КЛАВИАТУРЫ ==========

def main_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row(BTN_CALC)
    m.row(BTN_PROGRAMS, BTN_REVIEWS)
    m.row(BTN_TRAINER)
    return m


def admin_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row(BTN_ADMIN_USERS, BTN_ADMIN_CALCS)
    m.row(BTN_ADMIN_PROGRAMS, BTN_ADMIN_SETTINGS)
    m.row(BTN_ADMIN_BROADCAST)
    m.row(BTN_ADMIN_EXIT)
    return m


# ========== КОМАНДЫ ==========

@bot.message_handler(commands=['start'])
def cmd_start(message):
    user_states.pop(message.from_user.id, None)
    u = message.from_user
    db.add_user(u.id, u.username, u.first_name)
    bot.send_message(
        message.chat.id,
        get_setting("welcome_text"),
        reply_markup=main_menu(),
    )


@bot.message_handler(commands=['admin'])
def cmd_admin(message):
    user_states[message.from_user.id] = ("admin_password", None)
    bot.send_message(message.chat.id, "🔐 Введи пароль администратора:")


# ========== ГЛАВНЫЙ ОБРАБОТЧИК ==========

@bot.message_handler(content_types=['text'])
def text_handler(message):
    uid = message.from_user.id
    text = message.text or ""

    # Любая команда (кроме /start и /admin) — сбрасываем состояние
    if text.startswith("/"):
        user_states.pop(uid, None)
        return bot.send_message(
            message.chat.id,
            "Доступные команды: /start, /admin",
            reply_markup=main_menu()
        )

    # Кнопки главного меню — приоритет
    if text in MENU_BUTTONS:
        user_states.pop(uid, None)
        return handle_main_button(message)

    # Кнопки админ-меню — только для авторизованных
    if uid in admin_users and text in ADMIN_MENU_BUTTONS:
        user_states.pop(uid, None)
        return handle_admin_button(message)

    # Активное состояние
    if uid in user_states:
        state, data = user_states[uid]
        return dispatch_state(message, state, data)

    bot.send_message(
        message.chat.id,
        "Не понял. Выбери действие в меню 👇",
        reply_markup=main_menu()
    )


def handle_main_button(message):
    t = message.text
    cid, uid = message.chat.id, message.from_user.id
    if t == BTN_CALC:     return ask_weight(cid, uid)
    if t == BTN_PROGRAMS: return show_programs(cid)
    if t == BTN_REVIEWS:  return show_reviews(cid)
    if t == BTN_TRAINER:  return show_trainer(cid)


def handle_admin_button(message):
    t = message.text
    cid = message.chat.id
    if t == BTN_ADMIN_USERS:     return admin_show_users(cid)
    if t == BTN_ADMIN_CALCS:     return admin_show_calcs(cid)
    if t == BTN_ADMIN_PROGRAMS:  return admin_show_programs(cid, message.from_user.id)
    if t == BTN_ADMIN_SETTINGS:  return admin_show_settings(cid, message.from_user.id)
    if t == BTN_ADMIN_BROADCAST: return admin_start_broadcast(cid, message.from_user.id)
    if t == BTN_ADMIN_EXIT:
        admin_users.discard(message.from_user.id)
        return bot.send_message(cid, "Вышел из админки.", reply_markup=main_menu())


def dispatch_state(message, state, data):
    if state == "wait_weight":            return process_weight(message)
    if state == "wait_reps":              return process_reps(message, data)
    if state == "admin_password":         return process_admin_password(message)
    if state == "admin_edit_program":     return process_admin_edit_program(message, data)
    if state == "admin_edit_setting":     return process_admin_edit_setting(message, data)
    if state == "admin_broadcast_text":   return process_admin_broadcast_text(message)
    if state == "admin_broadcast_confirm": return process_admin_broadcast_confirm(message, data)


# ========== КАЛЬКУЛЯТОР ==========

def ask_weight(chat_id, user_id):
    user_states[user_id] = ("wait_weight", None)
    bot.send_message(
        chat_id,
        "Введи вес штанги в кг (например, 80):",
        reply_markup=types.ReplyKeyboardRemove()
    )


def process_weight(message):
    try:
        weight = float(message.text.replace(",", "."))
        if weight < 20 or weight > 500:
            raise ValueError
    except Exception:
        return bot.send_message(
            message.chat.id,
            "Введи число от 20 до 500. Попробуй ещё раз:"
        )
    user_states[message.from_user.id] = ("wait_reps", weight)
    bot.send_message(message.chat.id, "Теперь количество повторений (1–15):")


def process_reps(message, weight):
    try:
        reps = int(message.text.strip())
        if reps < 1 or reps > 15:
            raise ValueError
    except Exception:
        return bot.send_message(
            message.chat.id,
            "Введи целое число от 1 до 15. Попробуй ещё раз:"
        )

    user_states.pop(message.from_user.id, None)
    results, avg = calculate_1rm(weight, reps)
    db.save_calculation(message.from_user.id, weight, reps, avg, results)

    lines = [f"💪 Твой разовый максимум: <b>{avg} кг</b>\n", "По формулам:"]
    for name, val in results.items():
        lines.append(f"• {name}: {round(val, 1)} кг")
    lines.append("")
    lines.append(safe(get_setting("calc_explanation")))

    trainer = get_setting("trainer_username")
    reviews = get_setting("reviews_channel")
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("💬 Спросить тренера", url=f"https://t.me/{trainer}"),
        types.InlineKeyboardButton("⭐ Отзывы", url=reviews),
    )
    markup.add(types.InlineKeyboardButton("🔁 Пересчитать", callback_data="recalc"))

    bot.send_message(
        message.chat.id,
        "\n".join(lines),
        reply_markup=markup,
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


# ========== ПРОГРАММЫ ==========

def show_programs(chat_id):
    programs = get_programs()
    if not programs:
        return bot.send_message(chat_id, "Программ пока нет. Заходи позже.")

    reviews = get_setting("reviews_channel")
    parts = []
    for p in programs:
        parts.append(f"<b>{safe(p['title'])}</b>\n\n{safe(p['text'])}")
    text = "\n\n———\n\n".join(parts)

    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📈 Хочу индивидуально", callback_data="to_paid"),
        types.InlineKeyboardButton("⭐ Отзывы", url=reviews),
    )
    bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


# ========== ОТЗЫВЫ ==========

def show_reviews(chat_id):
    reviews = get_setting("reviews_channel")
    text = safe(get_setting("reviews_text"))
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("⭐ Открыть канал", url=reviews),
        types.InlineKeyboardButton("📈 Хочу индивидуально", callback_data="to_paid"),
    )
    bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


# ========== ПЛАТНАЯ УСЛУГА ==========

def show_trainer(chat_id):
    trainer = get_setting("trainer_username")
    reviews = get_setting("reviews_channel")

    text = (
        safe(get_setting("paid_description"))
        + f"\n\n💬 Тренер: @{safe(trainer)}"
        + f"\n⭐ Отзывы: {safe(reviews)}"
    )
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("💳 Оплатить", callback_data="to_payment"),
        types.InlineKeyboardButton("⭐ Отзывы", url=reviews),
    )
    bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML",
                     disable_web_page_preview=True)


def show_payment(chat_id):
    trainer = get_setting("trainer_username")
    reviews = get_setting("reviews_channel")
    text = safe(get_setting("payment_text"))
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("💬 Написать тренеру", url=f"https://t.me/{trainer}"),
        types.InlineKeyboardButton("⭐ Отзывы", url=reviews),
    )
    markup.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="to_paid"))
    bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML",
                     disable_web_page_preview=True)


# ========== CALLBACK-КНОПКИ ==========

@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    bot.answer_callback_query(call.id)
    uid, cid = call.from_user.id, call.message.chat.id

    if call.data == "recalc":
        return ask_weight(cid, uid)
    if call.data == "to_paid":
        return show_trainer(cid)
    if call.data == "to_payment":
        return show_payment(cid)
    if call.data == "unsubscribe":
        db.set_subscribed(uid, False)
        bot.send_message(cid, "Ты отписался от рассылки. Возвращайся — /start.")


# ========== АДМИНКА ==========

def process_admin_password(message):
    if message.text.strip() == config.ADMIN_PASSWORD:
        admin_users.add(message.from_user.id)
        user_states.pop(message.from_user.id, None)
        bot.send_message(message.chat.id, "✅ Добро пожаловать в админку.",
                         reply_markup=admin_menu())
    else:
        user_states.pop(message.from_user.id, None)
        bot.send_message(message.chat.id, "❌ Неверный пароль.", reply_markup=main_menu())


def admin_show_users(chat_id):
    users = db.get_all_users()
    if not users:
        return bot.send_message(chat_id, "Пользователей пока нет.")
    lines = [f"👥 Всего пользователей: {len(users)}\n"]
    for u in users:
        uname = f"@{u['username']}" if u['username'] else "—"
        date = (u['registered_at'] or "")[:10]
        lines.append(f"• {u['first_name']} ({uname}), id={u['user_id']}, {date}")
    text = "\n".join(lines[:50])
    if len(lines) > 50:
        text += f"\n\n...и ещё {len(lines) - 50}"
    bot.send_message(chat_id, text)


def admin_show_calcs(chat_id):
    calcs = db.get_recent_calculations(30)
    if not calcs:
        return bot.send_message(chat_id, "Расчётов пока нет.")
    lines = ["📊 Последние расчёты:\n"]
    for c in calcs:
        name = c['first_name'] or "—"
        uname = f"@{c['username']}" if c['username'] else "—"
        date = (c['created_at'] or "")[:16].replace("T", " ")
        lines.append(
            f"• {name} ({uname}): {c['weight']}кг × {c['reps']} → {c['result_avg']}кг [{date}]"
        )
    bot.send_message(chat_id, "\n".join(lines))


def admin_show_programs(chat_id, user_id):
    programs = get_programs()
    lines = ["📝 Бесплатные программы:\n"]
    for i, p in enumerate(programs, 1):
        lines.append(f"{i}. {p['title']}")
    lines.append("\nВведи номер программы для редактирования:")
    user_states[user_id] = ("admin_edit_program", {"step": "choose"})
    bot.send_message(chat_id, "\n".join(lines))


def process_admin_edit_program(message, data):
    step = data.get("step")
    programs = get_programs()

    if step == "choose":
        try:
            idx = int(message.text.strip()) - 1
            if idx < 0 or idx >= len(programs):
                raise ValueError
        except Exception:
            return bot.send_message(message.chat.id, "Введи корректный номер.")
        user_states[message.from_user.id] = ("admin_edit_program",
                                             {"step": "title", "idx": idx})
        return bot.send_message(
            message.chat.id,
            f"Текущее название:\n{programs[idx]['title']}\n\n"
            "Введи новое название (или «-», чтобы оставить):"
        )

    if step == "title":
        idx = data["idx"]
        if message.text.strip() != "-":
            programs[idx]["title"] = message.text.strip()
            db.set_setting("free_programs", json.dumps(programs, ensure_ascii=False))
        user_states[message.from_user.id] = ("admin_edit_program",
                                             {"step": "text", "idx": idx})
        return bot.send_message(
            message.chat.id,
            f"Текущий текст:\n\n{programs[idx]['text']}\n\n"
            "Введи новый текст (или «-», чтобы оставить):"
        )

    if step == "text":
        idx = data["idx"]
        if message.text.strip() != "-":
            programs[idx]["text"] = message.text
            db.set_setting("free_programs", json.dumps(programs, ensure_ascii=False))
            bot.send_message(message.chat.id, "✅ Программа обновлена.")
        else:
            bot.send_message(message.chat.id, "Оставил без изменений.")
        user_states.pop(message.from_user.id, None)


SETTING_LABELS = {
    "trainer_username": "Ник тренера (без @)",
    "reviews_channel":  "Ссылка на канал отзывов",
    "price_rub":        "Цена услуги (руб.)",
    "welcome_text":     "Приветствие",
    "paid_description": "Описание платной услуги",
    "payment_text":     "Текст экрана оплаты",
    "reviews_text":     "Текст экрана отзывов",
    "calc_explanation": "Пояснение к калькулятору",
}


def admin_show_settings(chat_id, user_id):
    keys = list(SETTING_LABELS.keys())
    lines = ["⚙️ Текущие настройки:\n"]
    for i, key in enumerate(keys, 1):
        val = get_setting(key)
        short = val if len(val) <= 80 else val[:80] + "…"
        lines.append(f"{i}. {SETTING_LABELS[key]}:\n   {short}\n")
    lines.append("Введи номер настройки для изменения:")
    user_states[user_id] = ("admin_edit_setting", {"step": "choose"})
    bot.send_message(chat_id, "\n".join(lines))


def process_admin_edit_setting(message, data):
    step = data.get("step")
    keys = list(SETTING_LABELS.keys())

    if step == "choose":
        try:
            idx = int(message.text.strip()) - 1
            if idx < 0 or idx >= len(keys):
                raise ValueError
        except Exception:
            return bot.send_message(message.chat.id, "Введи корректный номер.")
        key = keys[idx]
        user_states[message.from_user.id] = ("admin_edit_setting",
                                             {"step": "value", "key": key})
        return bot.send_message(
            message.chat.id,
            f"Текущее значение ({SETTING_LABELS[key]}):\n{get_setting(key)}\n\n"
            "Введи новое значение:"
        )

    if step == "value":
        key = data["key"]
        new_val = message.text
        if key == "price_rub":
            try:
                int(new_val)
            except Exception:
                return bot.send_message(message.chat.id, "Цена должна быть числом. Введи ещё раз:")
        db.set_setting(key, new_val)
        user_states.pop(message.from_user.id, None)
        bot.send_message(message.chat.id, "✅ Настройка сохранена.")


def admin_start_broadcast(chat_id, user_id):
    user_states[user_id] = ("admin_broadcast_text", None)
    bot.send_message(chat_id, "📢 Введи текст рассылки:")


def process_admin_broadcast_text(message):
    text = message.text
    user_states[message.from_user.id] = ("admin_broadcast_confirm", {"text": text})
    bot.send_message(
        message.chat.id,
        f"Текст:\n\n{text}\n\nОтправить всем? Введи «да» для отправки или «нет» для отмены:"
    )


def process_admin_broadcast_confirm(message, data):
    user_states.pop(message.from_user.id, None)
    if message.text.strip().lower() != "да":
        return bot.send_message(message.chat.id, "Рассылка отменена.")

    text = data["text"]
    user_ids = db.get_subscribed_users()
    sent = failed = 0

    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("Отписаться", callback_data="unsubscribe"))

    for uid in user_ids:
        try:
            bot.send_message(uid, text, reply_markup=markup)
            sent += 1
        except Exception:
            failed += 1

    bot.send_message(
        message.chat.id,
        f"✅ Отправлено: {sent}\n❌ Ошибок: {failed}"
    )


# ========== ЗАПУСК ==========

if __name__ == "__main__":
    db.init_db()
    print("Бот запущен. Остановить — Ctrl+C.")
    bot.infinity_polling(timeout=30, long_polling_timeout=30)