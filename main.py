# -*- coding: utf-8 -*-
"""
Главный файл бота. Запускает polling и обрабатывает сообщения.
"""

import os
import math
import json
import time
import logging
import hmac
import telebot
from telebot import types
import config
import database as db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BUILD = "SAVELKA PDF 3.1"
PDF_PATH = os.path.join(BASE_DIR, "programs", "savelka.pdf")


# ========== КНОПКИ ==========

BTN_CALC = "🏋️ Калькулятор 1ПМ"
BTN_PROGRAMS = "📋 Программы"
BTN_GUIDES = "📚 Гайды"
BTN_REVIEWS = "⭐ Отзывы"
BTN_TRAINER = "💬 Тренер"
BTN_BACK = "⬅️ В главное меню"

MENU_BUTTONS = [BTN_CALC, BTN_PROGRAMS, BTN_GUIDES, BTN_REVIEWS, BTN_TRAINER]

BTN_ADMIN_USERS = "👥 Пользователи"
BTN_ADMIN_CALCS = "📊 Расчёты"
BTN_ADMIN_PROGRAMS = "📝 Программы"
BTN_ADMIN_SETTINGS = "⚙️ Настройки"
BTN_ADMIN_BROADCAST = "📢 Рассылка"
BTN_ADMIN_PDF = "📎 Заменить PDF"
BTN_ADMIN_EXIT = "⬅️ Выйти"

ADMIN_MENU_BUTTONS = [
    BTN_ADMIN_USERS, BTN_ADMIN_CALCS, BTN_ADMIN_PROGRAMS,
    BTN_ADMIN_SETTINGS, BTN_ADMIN_BROADCAST, BTN_ADMIN_PDF, BTN_ADMIN_EXIT
]


# ========== БОТ И СОСТОЯНИЯ ==========

bot = telebot.TeleBot(config.BOT_TOKEN, threaded=False)

admin_users = set()
user_states = {}

SUBSCRIBED_STATUSES = {"member", "administrator", "creator"}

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
    if text is None:
        return ""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ========== ПРОВЕРКА ПОДПИСКИ ==========

def is_subscribed(user_id):
    """Проверяет подписку на канал. Если канал не задан — доступ разрешён."""
    if not config.CHANNEL_USERNAME:
        return True
    try:
        member = bot.get_chat_member(config.CHANNEL_USERNAME, user_id)
        return member.status in SUBSCRIBED_STATUSES
    except Exception as e:
        print(f"Ошибка проверки подписки для {user_id}: {e}")
        return False


def send_image_or_nothing(chat_id, image_path):
    """Отправляет картинку, если файл существует. Иначе — молча пропускает."""
    full_path = os.path.join(BASE_DIR, image_path)
    if os.path.exists(full_path):
        try:
            with open(full_path, 'rb') as photo:
                bot.send_photo(chat_id, photo)
            return True
        except Exception as e:
            print(f"Ошибка отправки изображения {full_path}: {e}")
    return False


def send_welcome(chat_id):
    send_image_or_nothing(chat_id, config.WELCOME_IMAGE)
    bot.send_message(chat_id, config.WELCOME_TEXT, parse_mode="HTML")


def show_subscription_screen(chat_id):
    send_image_or_nothing(chat_id, config.SUB_IMAGE)
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📢 Подписаться", url=config.CHANNEL_URL),
        types.InlineKeyboardButton("✅ Получить доступ", callback_data="check_sub"),
    )
    bot.send_message(
        chat_id,
        config.SUB_TEXT.format(channel=config.CHANNEL_USERNAME),
        reply_markup=markup
    )


# ========== РАСЧЁТ 1ПМ ==========

def calculate_1rm(weight, reps):
    w = float(weight)
    r = int(reps)
    if not math.isfinite(w) or not 20 <= w <= 500 or not 1 <= r <= 20:
        raise ValueError("Invalid weight or reps")
    results = {
        "Эпли":     w * (1 + 0.0333 * r),
        "Бжицки":   w * 36 / (37 - r),
        "Лэндера":  (100 * w) / (101.3 - 2.67123 * r),
        "Ломбарди": w * (r ** 0.10),
        "Мэйхью":   (100 * w) / (52.2 + 41.9 * math.exp(-0.055 * r)),
        "О'Коннор": w * (1 + 0.025 * r),
        "Ватана":   (100 * w) / (48.8 + 53.8 * math.exp(-0.075 * r)),
    }
    if r == 1:
        results = dict.fromkeys(results, w)
        return results, w
    avg = sum(results.values()) / len(results)
    avg_rounded = round(avg * 2) / 2
    return results, avg_rounded


# ========== КЛАВИАТУРЫ ==========

def main_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row(BTN_CALC)
    m.row(BTN_PROGRAMS, BTN_GUIDES)
    m.row(BTN_REVIEWS, BTN_TRAINER)
    return m


def back_to_main_markup():
    """Клавиатура с одной кнопкой возврата — используется, когда главное меню скрыто."""
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.add(BTN_BACK)
    return m


def admin_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row(BTN_ADMIN_USERS, BTN_ADMIN_CALCS)
    m.row(BTN_ADMIN_PROGRAMS, BTN_ADMIN_SETTINGS)
    m.row(BTN_ADMIN_BROADCAST, BTN_ADMIN_PDF)
    m.row(BTN_ADMIN_EXIT)
    return m


def send_main_menu(chat_id, text="Главное меню 👇"):
    bot.send_message(chat_id, text, reply_markup=main_menu())


# ========== КОМАНДЫ ==========

@bot.message_handler(commands=['start'])
def cmd_start(message):
    user_states.pop(message.from_user.id, None)
    u = message.from_user
    db.add_user(u.id, u.username, u.first_name)

    if message.chat.type != "private":
        return
    send_welcome(message.chat.id)

    if is_subscribed(u.id):
        bot.send_message(
            message.chat.id,
            config.SUB_SUCCESS_TEXT,
            reply_markup=main_menu()
        )
    else:
        show_subscription_screen(message.chat.id)


@bot.message_handler(commands=['admin'])
def cmd_admin(message):
    if message.chat.type != "private" or message.from_user.id not in config.ADMIN_IDS:
        return bot.send_message(message.chat.id, "Нет доступа.")
    admin_users.add(message.from_user.id)
    user_states.pop(message.from_user.id, None)
    bot.send_message(message.chat.id, "✅ Админ-панель SAVELKA", reply_markup=admin_menu())


@bot.message_handler(commands=['version'])
def cmd_version(message):
    if message.chat.type == "private":
        bot.send_message(message.chat.id, BUILD + " | PDF в проекте: " + ("да" if os.path.isfile(PDF_PATH) else "нет"))


@bot.message_handler(commands=['program', 'pdf'])
def cmd_program(message):
    if message.chat.type == "private":
        if not is_subscribed(message.from_user.id):
            return show_subscription_screen(message.chat.id)
        return send_program_pdf(message.chat.id)


@bot.message_handler(commands=['id'])
def cmd_id(message):
    if message.chat.type == "private":
        bot.send_message(message.chat.id, str(message.from_user.id))


@bot.message_handler(content_types=['document'])
def upload_program(message):
    uid = message.from_user.id
    if message.chat.type != "private" or uid not in admin_users or uid not in config.ADMIN_IDS:
        return
    if user_states.get(uid, (None,))[0] != "admin_pdf":
        return
    doc = message.document
    if not (doc.file_name or "").lower().endswith(".pdf") or not doc.file_size or doc.file_size > 20 * 1024 * 1024:
        return bot.send_message(message.chat.id, "Пришли PDF до 20 МБ.")
    try:
        data = bot.download_file(bot.get_file(doc.file_id).file_path)
        if not data.startswith(b"%PDF-"):
            return bot.send_message(message.chat.id, "Файл не похож на PDF.")
        db.set_setting("program_pdf_id", doc.file_id)
    except Exception:
        logging.exception("PDF upload failed")
        return bot.send_message(message.chat.id, "Не удалось сохранить PDF. Попробуй снова.")
    user_states.pop(uid, None)
    bot.send_message(message.chat.id, "✅ Новый PDF сохранён. Проверь раздел Программы.", reply_markup=admin_menu())


# ========== ГЛАВНЫЙ ОБРАБОТЧИК ==========

@bot.message_handler(content_types=['text'])
def text_handler(message):
    if message.chat.type != "private":
        return
    uid = message.from_user.id
    text = (message.text or "").strip()

    # Универсальный возврат в главное меню (когда скрыта основная клавиатура)
    if text == BTN_BACK:
        user_states.pop(uid, None)
        if not is_subscribed(uid):
            return show_subscription_screen(message.chat.id)
        return send_main_menu(message.chat.id)

    if text.startswith("/"):
        user_states.pop(uid, None)
        return bot.send_message(
            message.chat.id,
            "Доступные команды: /start, /admin",
            reply_markup=main_menu()
        )

    if text.casefold().endswith("программы") and text != BTN_ADMIN_PROGRAMS:
        user_states.pop(uid, None)
        return cmd_program(message)

    if text in MENU_BUTTONS:
        user_states.pop(uid, None)
        return handle_main_button(message)

    if uid in admin_users and text in ADMIN_MENU_BUTTONS:
        user_states.pop(uid, None)
        return handle_admin_button(message)

    if uid in user_states:
        state, data = user_states[uid]
        if state.startswith("admin_") and (uid not in admin_users or uid not in config.ADMIN_IDS):
            user_states.pop(uid, None)
            return
        if not state.startswith("admin_") and not is_subscribed(uid):
            user_states.pop(uid, None)
            return show_subscription_screen(message.chat.id)
        return dispatch_state(message, state, data)

    bot.send_message(
        message.chat.id,
        "Не понял. Выбери действие в меню 👇",
        reply_markup=main_menu()
    )


def handle_main_button(message):
    uid = message.from_user.id
    cid = message.chat.id

    # Проверка подписки при входе в основные разделы
    if not is_subscribed(uid):
        return show_subscription_screen(cid)

    t = message.text
    if t == BTN_CALC:     return ask_weight(cid, uid)
    if t == BTN_PROGRAMS: return show_programs(cid)
    if t == BTN_GUIDES:   return show_guides(cid)
    if t == BTN_REVIEWS:  return show_reviews(cid)
    if t == BTN_TRAINER:  return show_trainer(cid)


def handle_admin_button(message):
    t = message.text
    cid = message.chat.id
    if t == BTN_ADMIN_PDF:
        user_states[message.from_user.id] = ("admin_pdf", None)
        return bot.send_message(cid, "Пришли новый PDF документом (до 20 МБ). Для отмены — Выйти.")
    if t == BTN_ADMIN_USERS:     return admin_show_users(cid)
    if t == BTN_ADMIN_CALCS:     return admin_show_calcs(cid)
    if t == BTN_ADMIN_PROGRAMS:
        user_states[message.from_user.id] = ("admin_pdf", None)
        return bot.send_message(cid, "Пришли новый PDF документом (до 20 МБ).")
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
        reply_markup=back_to_main_markup()
    )


def process_weight(message):
    text = (message.text or "").replace(",", ".").strip()
    try:
        weight = float(text)
        if not math.isfinite(weight) or weight < 20 or weight > 500:
            raise ValueError
    except Exception:
        return bot.send_message(
            message.chat.id,
            "Введи число от 20 до 500. Попробуй ещё раз:",
            reply_markup=back_to_main_markup()
        )
    user_states[message.from_user.id] = ("wait_reps", weight)
    bot.send_message(
        message.chat.id,
        "Теперь количество повторений (1–20):",
        reply_markup=back_to_main_markup()
    )


def process_reps(message, weight):
    text = (message.text or "").strip()
    try:
        reps = int(text)
        if reps < 1 or reps > 20:
            raise ValueError
    except Exception:
        return bot.send_message(
            message.chat.id,
            "Введи целое число от 1 до 20. Попробуй ещё раз:",
            reply_markup=back_to_main_markup()
        )

    user_states.pop(message.from_user.id, None)
    results, avg = calculate_1rm(weight, reps)
    db.save_calculation(message.from_user.id, weight, reps, avg, results)

    lines = [f"💪 Расчётный разовый максимум: <b>{avg} кг</b>\n", "По формулам:"]
    for name, val in results.items():
        lines.append(f"• {name}: {round(val, 1)} кг")
    lines.append("")
    lines.append(safe(get_setting("calc_explanation")))
    if reps > 10:
        lines.append("⚠️ При более чем 10 повторениях оценка менее надёжна.")

    trainer = get_setting("trainer_username")
    reviews = get_setting("reviews_channel")

    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("💬 Спросить тренера", url=f"https://t.me/{trainer}"),
        types.InlineKeyboardButton("⭐ Отзывы", url=reviews),
    )
    markup.add(
        types.InlineKeyboardButton("📥 Программа PDF", callback_data="bench_pdf"),
        types.InlineKeyboardButton("🔁 Пересчитать", callback_data="recalc"),
        types.InlineKeyboardButton("⬅️ В главное меню", callback_data="to_main"),
    )

    bot.send_message(
        message.chat.id,
        "\n".join(lines),
        reply_markup=markup,
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


# ========== ПРОГРАММЫ ==========

def show_programs(chat_id):
    return send_program_pdf(chat_id)


def send_program_pdf(chat_id):
    caption = "🔥 SAVELKA | Силовой жим — 8 недель, 24 тренировки. Рассчитай 1ПМ перед стартом."
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(types.InlineKeyboardButton("📈 Индивидуальное ведение", callback_data="to_paid"))
    file_id = db.get_setting("program_pdf_id")
    if file_id:
        try:
            return bot.send_document(chat_id, file_id, caption=caption, reply_markup=markup)
        except Exception:
            logging.exception("Saved PDF unavailable; trying bundled PDF")
    try:
        with open(PDF_PATH, "rb") as pdf:
            return bot.send_document(chat_id, pdf, caption=caption, reply_markup=markup)
    except Exception:
        logging.exception("PDF delivery failed")
        return bot.send_message(chat_id, "Не удалось отправить PDF. Попробуй позже или напиши тренеру.")


# ========== ГАЙДЫ ==========

def is_valid_url(url):
    return isinstance(url, str) and (
        url.strip().startswith("http://") or url.strip().startswith("https://")
    )


def show_guides(chat_id):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for key, item in config.GUIDES.items():
        title = item.get("title", "Гайд")
        url = (item.get("url") or "").strip()
        if is_valid_url(url):
            markup.add(types.InlineKeyboardButton(title, url=url))
        else:
            markup.add(types.InlineKeyboardButton(title, callback_data=f"guide_empty:{key}"))
    bot.send_message(chat_id, "📚 Выбери гайд:", reply_markup=markup)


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
    # Кнопка «Назад» не добавляется: основное меню уже видно на экране
    bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML",
                     disable_web_page_preview=True)


# ========== CALLBACK-КНОПКИ ==========

@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    bot.answer_callback_query(call.id)
    if not call.message or call.message.chat.type != "private":
        return
    uid, cid = call.from_user.id, call.message.chat.id
    if call.data == "unsubscribe":
        db.set_subscribed(uid, False)
        return bot.send_message(cid, "Ты отписался от рассылки.")
    if call.data != "check_sub" and not is_subscribed(uid):
        return show_subscription_screen(cid)
    if call.data == "bench_pdf":
        return send_program_pdf(cid)
    if call.data.startswith("program:"):
        return send_program_pdf(cid)

    if call.data == "check_sub":
        if is_subscribed(uid):
            bot.send_message(cid, config.SUB_SUCCESS_TEXT, reply_markup=main_menu())
        else:
            markup = types.InlineKeyboardMarkup(row_width=2)
            markup.add(
                types.InlineKeyboardButton("📢 Подписаться", url=config.CHANNEL_URL),
                types.InlineKeyboardButton("✅ Получить доступ", callback_data="check_sub"),
            )
            bot.send_message(cid, config.SUB_NOT_FOUND_TEXT, reply_markup=markup)
        return

    if call.data == "recalc":
        return ask_weight(cid, uid)
    if call.data == "to_paid":
        return show_trainer(cid)
    if call.data == "to_payment":
        return show_payment(cid)
    if call.data == "to_main":
        user_states.pop(uid, None)
        return send_main_menu(cid)
    if call.data.startswith("guide_empty:"):
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("⬅️ В главное меню", callback_data="to_main"))
        return bot.send_message(
            cid,
            "Гайд скоро появится",
            reply_markup=markup
        )
    if call.data == "unsubscribe":
        db.set_subscribed(uid, False)
        bot.send_message(cid, "Ты отписался от рассылки. Возвращайся — /start.")


# ========== АДМИНКА ==========

def process_admin_password(message):
    if message.from_user.id in config.ADMIN_IDS and config.ADMIN_PASSWORD and hmac.compare_digest(message.text.strip(), config.ADMIN_PASSWORD):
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
        time.sleep(0.06)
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
    if not config.BOT_TOKEN or config.BOT_TOKEN == "ВСТАВЬ_СЮДА_ТОКЕН":
        raise SystemExit("Set BOT_TOKEN environment variable")
    db.init_db()
    print(f"{BUILD} | {__file__} | PDF exists: {os.path.isfile(PDF_PATH)}", flush=True)
    bot.infinity_polling(timeout=30, long_polling_timeout=30)
