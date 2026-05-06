"""Telegram Quote Bot — subscriptions via Stars, admin panel, all via inline buttons."""
import logging
import html
import time
from datetime import datetime, timezone

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
    LabeledPrice,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    PreCheckoutQueryHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ParseMode

from config import TELEGRAM_TOKEN, ADMIN_IDS, CATEGORIES
from openrouter import generate_quote
from storage import (
    increment_stat,
    increment_requests,
    save_user,
    get_user,
    get_stats,
    get_user_count,
    get_all_user_ids,
    get_users,
    has_active_subscription,
    get_sub_status_text,
    get_plans,
    get_plan_by_id,
    add_plan,
    remove_plan,
    update_plan,
    grant_subscription,
    activate_trial,
    has_trial_available,
    add_sub_days,
    set_user_sub_end,
    is_banned,
    ban_user,
    unban_user,
    get_banned_list,
    format_ban_duration,
    format_ban_remaining,
    get_trial_hours,
    set_trial_hours,
)

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────

import re

def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def _parse_duration(s: str) -> int | None:
    """Parse duration string like '7d', '12h', '30m', '60s', '0'. Returns seconds or None."""
    s = s.strip().lower()
    if s == "0":
        return 0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(d|h|m|s)", s)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    multipliers = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return int(val * multipliers[unit])


def categories_keyboard() -> InlineKeyboardMarkup:
    btns, row = [], []
    for key, cat in CATEGORIES.items():
        row.append(InlineKeyboardButton(f"{cat['emoji']} {cat['name_ru']}", callback_data=f"cat:{key}"))
        if len(row) == 2:
            btns.append(row); row = []
    if row:
        btns.append(row)
    btns.append([InlineKeyboardButton("\U0001f4dd Своя тема", callback_data="ask_topic")])
    btns.append([InlineKeyboardButton("\U0001f519 Меню", callback_data="main_menu")])
    return InlineKeyboardMarkup(btns)


def start_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """Shown on /start — subscription plans + trial + profile."""
    plans = get_plans()
    rows = []
    if has_trial_available(user_id):
        trial_h = get_trial_hours()
        rows.append([InlineKeyboardButton(f"\U0001f381 Пробный период ({trial_h}ч) — бесплатно", callback_data="activate_trial")])
    for p in plans:
        rows.append([InlineKeyboardButton(f"{p['name']} — {p['price_stars']}\u2b50", callback_data=f"buy:{p['id']}")])
    rows.append([
        InlineKeyboardButton("\U0001f464 Профиль", callback_data="profile"),
    ])
    if is_admin(user_id):
        rows.append([InlineKeyboardButton("\U0001f527 Админ-панель", callback_data="admin:main")])
    return InlineKeyboardMarkup(rows)


def main_menu_keyboard(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("\U0001f4ac Получить цитату", callback_data="show_cats")],
        [
            InlineKeyboardButton("\U0001f464 Профиль", callback_data="profile"),
            InlineKeyboardButton("\u2b50 Подписка", callback_data="sub_menu"),
        ],
    ]
    if is_admin(user_id):
        rows.append([InlineKeyboardButton("\U0001f527 Админ-панель", callback_data="admin:main")])
    return InlineKeyboardMarkup(rows)


def sub_plans_keyboard(user_id: int) -> InlineKeyboardMarkup:
    plans = get_plans()
    rows = []
    if has_trial_available(user_id):
        trial_h = get_trial_hours()
        rows.append([InlineKeyboardButton(f"\U0001f381 Пробный ({trial_h}ч) — бесплатно", callback_data="activate_trial")])
    for p in plans:
        rows.append([InlineKeyboardButton(f"{p['name']} — {p['price_stars']}\u2b50", callback_data=f"buy:{p['id']}")])
    rows.append([InlineKeyboardButton("\U0001f519 Назад", callback_data="main_menu")])
    return InlineKeyboardMarkup(rows)


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("\U0001f4ca Статистика", callback_data="admin:stats"),
            InlineKeyboardButton("\U0001f465 Пользователи", callback_data="admin:users"),
        ],
        [
            InlineKeyboardButton("\U0001f4e2 Рассылка", callback_data="admin:broadcast"),
            InlineKeyboardButton("\U0001f4b3 Планы подписок", callback_data="admin:plans"),
        ],
        [
            InlineKeyboardButton("\u23f1 Триал", callback_data="admin:trial"),
            InlineKeyboardButton("\U0001f6ab Баны", callback_data="admin:bans"),
        ],
        [
            InlineKeyboardButton("\U0001f381 Выдать подписку", callback_data="admin:grant"),
            InlineKeyboardButton("\u270f\ufe0f Изм. подписку", callback_data="admin:edit_sub"),
        ],
        [InlineKeyboardButton("\U0001f519 Главное меню", callback_data="main_menu")],
    ])


def plans_admin_keyboard() -> InlineKeyboardMarkup:
    plans = get_plans()
    rows = []
    for p in plans:
        rows.append([InlineKeyboardButton(
            f"\u270f\ufe0f {p['name']} ({p['price_stars']}\u2b50, {p['duration_hours']}ч)",
            callback_data=f"aedit:{p['id']}",
        )])
    rows.append([
        InlineKeyboardButton("\u2795 Добавить план", callback_data="admin:add_plan"),
        InlineKeyboardButton("\U0001f519 Назад", callback_data="admin:main"),
    ])
    return InlineKeyboardMarkup(rows)


def plan_edit_keyboard(plan_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("\U0001f4b0 Изменить цену", callback_data=f"pedit:price:{plan_id}"),
            InlineKeyboardButton("\u23f0 Изменить время", callback_data=f"pedit:dur:{plan_id}"),
        ],
        [
            InlineKeyboardButton("\u270f\ufe0f Изменить название", callback_data=f"pedit:name:{plan_id}"),
            InlineKeyboardButton("\U0001f5d1 Удалить", callback_data=f"adel:{plan_id}"),
        ],
        [InlineKeyboardButton("\U0001f519 Назад", callback_data="admin:plans")],
    ])


# ── Access checks ───────────────────────────────────────────────────────

async def check_access(update: Update) -> bool:
    uid = update.effective_user.id
    if is_banned(uid):
        txt = "\u26d4 Вы заблокированы."
        if update.callback_query:
            await update.callback_query.answer(txt, show_alert=True)
        else:
            await update.effective_message.reply_text(txt)
        return False
    return True


async def check_sub(update: Update) -> bool:
    if not await check_access(update):
        return False
    uid = update.effective_user.id
    if has_active_subscription(uid):
        return True
    txt = "\u274c У тебя нет активной подписки.\nВыбери план:"
    kb = sub_plans_keyboard(uid)
    if update.callback_query:
        await update.callback_query.edit_message_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await update.effective_message.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    return False


# ── /start ──────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_user(u.id, u.username, u.first_name)
    if not await check_access(update):
        return
    has_sub = has_active_subscription(u.id)
    if has_sub:
        txt = (
            f"Привет, <b>{html.escape(u.first_name)}</b>! \U0001f44b\n\n"
            f"Подписка активна: {get_sub_status_text(u.id)}\n\n"
            f"Используй меню \u2935\ufe0f"
        )
        await update.message.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard(u.id))
    else:
        trial_h = get_trial_hours()
        trial_line = f"\n\U0001f381 Есть бесплатный пробный период на <b>{trial_h}ч</b>!" if has_trial_available(u.id) else ""
        txt = (
            f"Привет, <b>{html.escape(u.first_name)}</b>! \U0001f44b\n\n"
            f"Я — бот-генератор цитат на базе нейросети.{trial_line}\n\n"
            f"Выбери подписку для доступа \u2935\ufe0f"
        )
        await update.message.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=start_keyboard(u.id))


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = (
        "<b>Как пользоваться:</b>\n\n"
        "\U0001f4ac Нажми «Получить цитату» — выбери категорию\n"
        "\U0001f4dd Нажми «Своя тема» — напиши тему и получи цитату\n"
        "\U0001f464 «Профиль» — твои данные и статус подписки\n"
        "\u2b50 «Подписка» — купить или продлить подписку\n"
    )
    await update.message.reply_text(txt, parse_mode=ParseMode.HTML)


# ── Callbacks ───────────────────────────────────────────────────────────

async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    d = q.data
    u = q.from_user
    save_user(u.id, u.username, u.first_name)

    # ── Main menu
    if d == "main_menu":
        await q.answer()
        await q.edit_message_text("\U0001f3e0 Главное меню", reply_markup=main_menu_keyboard(u.id))
        return

    # ── Show categories
    if d == "show_cats":
        await q.answer()
        if not await check_sub(update):
            return
        await q.edit_message_text("Выбери категорию:", reply_markup=categories_keyboard())
        return

    # ── Ask topic (button "Своя тема")
    if d == "ask_topic":
        await q.answer()
        if not await check_sub(update):
            return
        ctx.user_data["waiting"] = "topic"
        await q.edit_message_text("\U0001f4dd Напиши тему или ключевое слово для цитаты:")
        return

    # ── Profile
    if d == "profile":
        await q.answer()
        if not await check_access(update):
            return
        await _send_profile(q.message, u.id)
        return

    # ── Sub menu
    if d == "sub_menu":
        await q.answer()
        if not await check_access(update):
            return
        sub = get_sub_status_text(u.id)
        await q.edit_message_text(f"\u2b50 <b>Подписка</b>\n\nСтатус: {sub}\n\nВыбери план:", parse_mode=ParseMode.HTML, reply_markup=sub_plans_keyboard(u.id))
        return

    # ── Activate trial
    if d == "activate_trial":
        if activate_trial(u.id):
            sub = get_sub_status_text(u.id)
            await q.answer("\U0001f381 Пробный период активирован!", show_alert=True)
            await q.edit_message_text(
                f"\U0001f381 Пробный период активирован!\n\nСтатус: {sub}\n\nИспользуй меню \u2935\ufe0f",
                parse_mode=ParseMode.HTML,
                reply_markup=main_menu_keyboard(u.id),
            )
        else:
            await q.answer("\u274c Пробный период уже использован.", show_alert=True)
        return

    # ── Buy plan
    if d.startswith("buy:"):
        plan_id = d.split(":", 1)[1]
        plan = get_plan_by_id(plan_id)
        if not plan:
            await q.answer("План не найден", show_alert=True)
            return
        await q.answer()
        prices = [LabeledPrice(label=f"Подписка: {plan['name']}", amount=plan["price_stars"])]
        unique_payload = f"sub:{plan_id}:{u.id}:{int(time.time())}"
        await ctx.bot.send_invoice(
            chat_id=u.id,
            title=f"Подписка: {plan['name']}",
            description=f"Доступ к генератору цитат — {plan['name']}",
            payload=unique_payload,
            provider_token="",
            currency="XTR",
            prices=prices,
        )
        return

    # ── Category quote
    if d.startswith("cat:"):
        if not await check_sub(update):
            return
        cat_key = d.split(":", 1)[1]
        ci = CATEGORIES.get(cat_key)
        if not ci:
            await q.answer("?", show_alert=True)
            return
        await q.answer()
        await q.edit_message_text(f"\u23f3 Генерирую ({ci['name_ru']})...")
        quote = await generate_quote(ci["prompt"])
        increment_stat(cat_key)
        increment_requests(u.id)
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"\U0001f504 Ещё ({ci['name_ru']})", callback_data=f"cat:{cat_key}"),
                InlineKeyboardButton("\U0001f4cb Категории", callback_data="show_cats"),
            ],
            [InlineKeyboardButton("\U0001f519 Меню", callback_data="main_menu")],
        ])
        await q.edit_message_text(f"{ci['emoji']} <b>{ci['name_ru']}</b>\n\n{quote}", parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    # ═══════════════════════════════════════════════════════════════
    #  ADMIN
    # ═══════════════════════════════════════════════════════════════

    if not is_admin(u.id):
        if d.startswith(("admin:", "aedit:", "adel:", "pedit:", "aban:", "aunban:")):
            await q.answer("\u26d4 Нет доступа", show_alert=True)
            return

    # ── Admin main
    if d == "admin:main":
        await q.answer()
        await q.edit_message_text("\U0001f527 <b>Админ-панель</b>", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
        return

    # ── Stats
    if d == "admin:stats":
        await q.answer()
        stats = get_stats()
        total = stats.get("total", 0)
        cats = stats.get("categories", {})
        uc = get_user_count()
        txt = f"\U0001f4ca <b>Статистика</b>\n\n\U0001f465 Юзеров: <b>{uc}</b>\n\U0001f4ac Запросов: <b>{total}</b>\n\n"
        if cats:
            for cn, cnt in sorted(cats.items(), key=lambda x: -x[1]):
                ci = CATEGORIES.get(cn, {})
                txt += f"  {ci.get('emoji', '\u2022')} {ci.get('name_ru', cn)}: {cnt}\n"
        else:
            txt += "  Пока нет данных\n"
        await q.edit_message_text(txt, parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
        return

    # ── Users list
    if d == "admin:users":
        await q.answer()
        users = get_users()
        txt = f"\U0001f465 <b>Пользователи ({len(users)})</b>\n\n"
        for uid_s, info in list(users.items())[:25]:
            uname = f"@{info['username']}" if info.get("username") else "\u2014"
            sub = get_sub_status_text(int(uid_s))
            txt += f"\u2022 {html.escape(info.get('first_name', '?'))} ({uname}) — {sub} [{info.get('requests', 0)}]\n"
        if len(users) > 25:
            txt += f"\n...и ещё {len(users) - 25}"
        await q.edit_message_text(txt, parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
        return

    # ── Broadcast (ask for text)
    if d == "admin:broadcast":
        await q.answer()
        ctx.user_data["waiting"] = "broadcast"
        await q.edit_message_text("\U0001f4e2 <b>Рассылка</b>\n\nНапиши текст сообщения.\n/cancel для отмены.", parse_mode=ParseMode.HTML)
        return

    # ── Plans management
    if d == "admin:plans":
        await q.answer()
        await q.edit_message_text("\U0001f4b3 <b>Планы подписок</b>\n\nНажми на план для редактирования:", parse_mode=ParseMode.HTML, reply_markup=plans_admin_keyboard())
        return

    # ── Edit plan (show buttons)
    if d.startswith("aedit:"):
        await q.answer()
        pid = d.split(":", 1)[1]
        plan = get_plan_by_id(pid)
        if not plan:
            await q.edit_message_text("План не найден.", reply_markup=admin_keyboard())
            return
        dur_txt = "Навсегда" if plan["duration_hours"] == 0 else f"{plan['duration_hours']}ч"
        txt = (
            f"\u270f\ufe0f <b>План: {plan['name']}</b>\n\n"
            f"ID: <code>{plan['id']}</code>\n"
            f"Длительность: {dur_txt}\n"
            f"Цена: {plan['price_stars']}\u2b50\n"
        )
        await q.edit_message_text(txt, parse_mode=ParseMode.HTML, reply_markup=plan_edit_keyboard(pid))
        return

    # ── Plan edit actions (price / duration / name) — ask for value via text
    if d.startswith("pedit:"):
        await q.answer()
        parts = d.split(":")
        field = parts[1]  # price, dur, name
        pid = parts[2]
        labels = {"price": "новую цену (в Stars)", "dur": "новую длительность (в часах, 0 = навсегда)", "name": "новое название"}
        ctx.user_data["waiting"] = f"pedit:{field}:{pid}"
        await q.edit_message_text(f"Введи {labels[field]}:\n\n/cancel для отмены")
        return

    # ── Delete plan
    if d.startswith("adel:"):
        await q.answer()
        pid = d.split(":", 1)[1]
        if remove_plan(pid):
            txt = f"\U0001f5d1 План <code>{pid}</code> удалён."
        else:
            txt = "План не найден."
        await q.edit_message_text(txt, parse_mode=ParseMode.HTML, reply_markup=plans_admin_keyboard())
        return

    # ── Add plan (ask for text)
    if d == "admin:add_plan":
        await q.answer()
        ctx.user_data["waiting"] = "add_plan"
        await q.edit_message_text(
            "\u2795 <b>Новый план</b>\n\nОтправь в формате:\n<code>ID Название Часы Цена</code>\n\n"
            "Пример: <code>3days 3_дня 72 30</code>\n(пробелы в названии замени на _)\n(0 часов = навсегда)\n\n/cancel для отмены",
            parse_mode=ParseMode.HTML,
        )
        return

    # ── Trial settings
    if d == "admin:trial":
        await q.answer()
        cur = get_trial_hours()
        ctx.user_data["waiting"] = "set_trial"
        await q.edit_message_text(
            f"\u23f1 <b>Пробный период</b>\n\nСейчас: <b>{cur}ч</b>\n\nОтправь новое значение (часы, 0 = выключить).\n/cancel для отмены",
            parse_mode=ParseMode.HTML,
        )
        return

    # ── Bans list
    if d == "admin:bans":
        await q.answer()
        banned = get_banned_list()
        txt = f"\U0001f6ab <b>Баны ({len(banned)})</b>\n\n"
        if banned:
            for b in banned[:20]:
                uname = f"@{b['username']}" if b.get("username") else "\u2014"
                bu = b.get("ban_until", 0)
                if bu == 0:
                    dur_txt = "навсегда"
                else:
                    remaining = bu - int(time.time())
                    dur_txt = format_ban_duration(remaining) if remaining > 0 else "истёк"
                txt += f"\u2022 {html.escape(b['first_name'])} ({uname}) <code>{b['user_id']}</code> — {dur_txt}"
                if b.get("reason"):
                    txt += f" [{b['reason']}]"
                txt += "\n"
            rows = [[InlineKeyboardButton(f"\u2705 Разбан {b['user_id']}", callback_data=f"aunban:{b['user_id']}")] for b in banned[:10]]
        else:
            txt += "Список пуст.\n"
            rows = []
        rows.append([InlineKeyboardButton("\U0001f6ab Забанить пользователя", callback_data="admin:ban_ask")])
        rows.append([InlineKeyboardButton("\U0001f519 Назад", callback_data="admin:main")])
        await q.edit_message_text(txt, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows))
        return

    # ── Ban ask
    if d == "admin:ban_ask":
        await q.answer()
        ctx.user_data["waiting"] = "ban_user"
        await q.edit_message_text(
            "\U0001f6ab <b>Забанить</b>\n\n"
            "Формат: <code>USER_ID ВРЕМЯ ПРИЧИНА</code>\n\n"
            "Время: число + буква (d/h/m/s)\n"
            "  d — дни, h — часы, m — минуты, s — секунды\n"
            "  0 или пусто — навсегда\n\n"
            "Примеры:\n"
            "  <code>123456789 7d спам</code> — бан на 7 дней\n"
            "  <code>123456789 12h флуд</code> — бан на 12 часов\n"
            "  <code>123456789 30m</code> — бан на 30 минут\n"
            "  <code>123456789 0 навсегда</code> — перманентный бан\n"
            "  <code>123456789</code> — перманентный бан без причины\n\n"
            "/cancel для отмены",
            parse_mode=ParseMode.HTML,
        )
        return

    # ── Unban
    if d.startswith("aunban:"):
        await q.answer()
        target = int(d.split(":", 1)[1])
        if unban_user(target):
            await q.edit_message_text(f"\u2705 <code>{target}</code> разбанен.", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
            try:
                await ctx.bot.send_message(target, "\u2705 Вы были разбанены. Добро пожаловать обратно!")
            except Exception:
                pass
        else:
            await q.edit_message_text("Пользователь не в бане.", reply_markup=admin_keyboard())
        return

    # ── Grant sub (ask for input)
    if d == "admin:grant":
        await q.answer()
        plans = get_plans()
        ptxt = "\n".join(f"  <code>{p['id']}</code> — {p['name']} ({p['duration_hours']}ч)" for p in plans)
        ctx.user_data["waiting"] = "grant_sub"
        await q.edit_message_text(
            f"\U0001f381 <b>Выдать подписку</b>\n\nПланы:\n{ptxt}\n\nОтправь: <code>USER_ID PLAN_ID</code>\n\nПример: <code>123456789 30days</code>\n/cancel для отмены",
            parse_mode=ParseMode.HTML,
        )
        return

    # ── Edit user subscription
    if d == "admin:edit_sub":
        await q.answer()
        ctx.user_data["waiting"] = "edit_sub"
        await q.edit_message_text(
            "\u270f\ufe0f <b>Изменить подписку</b>\n\n"
            "Формат: <code>USER_ID ДЕЙСТВИЕ</code>\n\n"
            "Действия:\n"
            "  <code>USER_ID +7</code> — добавить 7 дней\n"
            "  <code>USER_ID -3</code> — убрать 3 дня\n"
            "  <code>USER_ID +0.5</code> — добавить 12 часов\n"
            "  <code>USER_ID 0</code> — обнулить подписку\n\n"
            "/cancel для отмены",
            parse_mode=ParseMode.HTML,
        )
        return


# ── Stars payment ───────────────────────────────────────────────────────

def _parse_plan_id(payload: str) -> str | None:
    """Extract plan_id from payload like 'sub:plan_id:user_id:timestamp'."""
    if not payload.startswith("sub:"):
        return None
    parts = payload.split(":")
    if len(parts) >= 2:
        return parts[1]
    return None


async def pre_checkout(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    pq = update.pre_checkout_query
    payload = pq.invoice_payload
    logger.info("pre_checkout_query from %s, payload=%s", pq.from_user.id, payload)
    pid = _parse_plan_id(payload)
    if pid and get_plan_by_id(pid):
        await pq.answer(ok=True)
        logger.info("pre_checkout approved for plan %s", pid)
        return
    await pq.answer(ok=False, error_message="План не найден.")
    logger.warning("pre_checkout REJECTED, payload=%s", payload)


async def successful_payment(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    pay = update.message.successful_payment
    payload = pay.invoice_payload
    u = update.effective_user
    pid = _parse_plan_id(payload)
    if pid:
        plan = get_plan_by_id(pid)
        if plan:
            grant_subscription(u.id, pid, plan["duration_hours"])
            sub = get_sub_status_text(u.id)
            await update.message.reply_text(
                f"\u2705 Подписка <b>{plan['name']}</b> активирована!\nСтатус: {sub}",
                parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard(u.id),
            )
            logger.info("User %s purchased %s", u.id, pid)
            return
    await update.message.reply_text("Оплата получена, но план не найден. Напишите админу.")


# ── Profile ─────────────────────────────────────────────────────────────

async def _send_profile(target, uid: int):
    ud = get_user(uid)
    if not ud:
        if hasattr(target, "edit_text"):
            await target.edit_text("Профиль не найден. Нажми /start")
        else:
            await target.reply_text("Профиль не найден. Нажми /start")
        return
    role = "\U0001f451 Админ" if is_admin(uid) else "\U0001f464 Пользователь"
    sub = get_sub_status_text(uid)
    joined = datetime.fromtimestamp(ud.get("joined", 0), tz=timezone.utc).strftime("%d.%m.%Y")
    reqs = ud.get("requests", 0)
    uname = f"@{ud['username']}" if ud.get("username") else "\u2014"
    txt = (
        f"<b>\U0001f464 Профиль</b>\n\n"
        f"\U0001f194 ID: <code>{uid}</code>\n"
        f"\U0001f4db Имя: {html.escape(ud.get('first_name', '?'))}\n"
        f"\U0001f465 Username: {uname}\n"
        f"\U0001f3ad Статус: {role}\n"
        f"\U0001f4c5 Регистрация: {joined}\n"
        f"\u2b50 Подписка: {sub}\n"
        f"\U0001f4ac Генераций: <b>{reqs}</b>\n"
    )
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("\U0001f519 Меню", callback_data="main_menu")]])
    if hasattr(target, "edit_text"):
        await target.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await target.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)


# ── Text input handler (topic, admin actions) ──────────────────────────

async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_user(u.id, u.username, u.first_name)
    txt = update.message.text.strip()
    waiting = ctx.user_data.get("waiting")

    # ── Topic input
    if waiting == "topic":
        ctx.user_data.pop("waiting", None)
        if not await check_sub(update):
            return
        msg = await update.message.reply_text("\u23f3 Генерирую...")
        quote = await generate_quote("интересную цитату на заданную тему", txt)
        increment_stat("topic")
        increment_requests(u.id)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("\U0001f4cb Категории", callback_data="show_cats")],
            [InlineKeyboardButton("\U0001f519 Меню", callback_data="main_menu")],
        ])
        await msg.edit_text(f"\U0001f4ac {quote}", parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    # ── Admin actions
    if is_admin(u.id) and waiting:

        # Broadcast
        if waiting == "broadcast":
            ctx.user_data.pop("waiting", None)
            ids = get_all_user_ids()
            sent = failed = 0
            st = await update.message.reply_text(f"\U0001f4e2 0/{len(ids)}")
            for uid in ids:
                try:
                    await ctx.bot.send_message(uid, txt, parse_mode=ParseMode.HTML)
                    sent += 1
                except Exception:
                    failed += 1
                if (sent + failed) % 10 == 0:
                    try:
                        await st.edit_text(f"\U0001f4e2 {sent + failed}/{len(ids)}")
                    except Exception:
                        pass
            await st.edit_text(f"\U0001f4e2 <b>Готово</b>\n\u2705 {sent} | \u274c {failed}", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
            return

        # Add plan
        if waiting == "add_plan":
            ctx.user_data.pop("waiting", None)
            parts = txt.split()
            if len(parts) < 4:
                await update.message.reply_text("\u274c Формат: ID Название Часы Цена", reply_markup=admin_keyboard())
                return
            try:
                hours, price = int(parts[2]), int(parts[3])
            except ValueError:
                await update.message.reply_text("\u274c Часы и цена — числа.", reply_markup=admin_keyboard())
                return
            name = parts[1].replace("_", " ")
            add_plan(parts[0], name, hours, price)
            await update.message.reply_text(f"\u2705 План: {name} ({hours}ч, {price}\u2b50)", parse_mode=ParseMode.HTML, reply_markup=plans_admin_keyboard())
            return

        # Set trial
        if waiting == "set_trial":
            ctx.user_data.pop("waiting", None)
            try:
                h = int(txt)
            except ValueError:
                await update.message.reply_text("\u274c Введи число.", reply_markup=admin_keyboard())
                return
            set_trial_hours(h)
            st = f"{h}ч" if h > 0 else "выключен"
            await update.message.reply_text(f"\u2705 Триал: <b>{st}</b>", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
            return

        # Ban (with timed support)
        if waiting == "ban_user":
            ctx.user_data.pop("waiting", None)
            parts = txt.split(maxsplit=2)
            try:
                target = int(parts[0])
            except ValueError:
                await update.message.reply_text("\u274c Неверный ID.", reply_markup=admin_keyboard())
                return
            duration_sec = 0
            reason = ""
            if len(parts) >= 2:
                dur_str = parts[1]
                parsed_dur = _parse_duration(dur_str)
                if parsed_dur is not None:
                    duration_sec = parsed_dur
                    reason = parts[2] if len(parts) > 2 else ""
                else:
                    reason = " ".join(parts[1:])
            ban_user(target, reason, duration_sec)
            dur_txt = format_ban_duration(duration_sec)
            ban_msg = f"\U0001f6ab Вы забанены на <b>{dur_txt}</b>."
            if reason:
                ban_msg += f"\nПричина: {reason}"
            try:
                await ctx.bot.send_message(target, ban_msg, parse_mode=ParseMode.HTML)
            except Exception:
                pass
            await update.message.reply_text(
                f"\U0001f6ab <code>{target}</code> забанен на <b>{dur_txt}</b>." + (f" Причина: {reason}" if reason else ""),
                parse_mode=ParseMode.HTML, reply_markup=admin_keyboard(),
            )
            return

        # Edit subscription
        if waiting == "edit_sub":
            ctx.user_data.pop("waiting", None)
            parts = txt.split()
            if len(parts) < 2:
                await update.message.reply_text("\u274c Формат: USER_ID +ДНЕЙ или USER_ID 0", reply_markup=admin_keyboard())
                return
            try:
                target = int(parts[0])
            except ValueError:
                await update.message.reply_text("\u274c Неверный ID.", reply_markup=admin_keyboard())
                return
            val_str = parts[1]
            if val_str == "0":
                if set_user_sub_end(target, 0, None):
                    await update.message.reply_text(f"\u2705 Подписка <code>{target}</code> обнулена.", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
                else:
                    await update.message.reply_text(f"\u274c Юзер <code>{target}</code> не найден.", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
                return
            try:
                days = float(val_str)
            except ValueError:
                await update.message.reply_text("\u274c Введи число дней (например +7 или -3).", reply_markup=admin_keyboard())
                return
            if add_sub_days(target, days):
                sub = get_sub_status_text(target)
                sign = "+" if days > 0 else ""
                await update.message.reply_text(
                    f"\u2705 Подписка <code>{target}</code>: {sign}{days} дн.\nСтатус: {sub}",
                    parse_mode=ParseMode.HTML, reply_markup=admin_keyboard(),
                )
            else:
                await update.message.reply_text(f"\u274c Юзер <code>{target}</code> не найден.", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
            return

        # Grant sub
        if waiting == "grant_sub":
            ctx.user_data.pop("waiting", None)
            parts = txt.split()
            if len(parts) < 2:
                await update.message.reply_text("\u274c Формат: USER_ID PLAN_ID", reply_markup=admin_keyboard())
                return
            try:
                target = int(parts[0])
            except ValueError:
                await update.message.reply_text("\u274c Неверный ID.", reply_markup=admin_keyboard())
                return
            plan = get_plan_by_id(parts[1])
            if not plan:
                await update.message.reply_text(f"\u274c План <code>{parts[1]}</code> не найден.", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
                return
            if grant_subscription(target, parts[1], plan["duration_hours"]):
                sub = get_sub_status_text(target)
                await update.message.reply_text(f"\u2705 Подписка <b>{plan['name']}</b> → <code>{target}</code>\nСтатус: {sub}", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
                try:
                    await ctx.bot.send_message(target, f"\U0001f381 Вам выдана подписка <b>{plan['name']}</b>!\nСтатус: {sub}", parse_mode=ParseMode.HTML)
                except Exception:
                    pass
            else:
                await update.message.reply_text(f"\u274c Юзер <code>{target}</code> не найден (должен написать /start).", parse_mode=ParseMode.HTML, reply_markup=admin_keyboard())
            return

        # Plan edit (price/dur/name)
        if waiting and waiting.startswith("pedit:"):
            ctx.user_data.pop("waiting", None)
            _, field, pid = waiting.split(":")
            if field == "price":
                try:
                    val = int(txt)
                except ValueError:
                    await update.message.reply_text("\u274c Число.", reply_markup=admin_keyboard())
                    return
                update_plan(pid, price_stars=val)
                await update.message.reply_text(f"\u2705 Цена <code>{pid}</code> = {val}\u2b50", parse_mode=ParseMode.HTML, reply_markup=plans_admin_keyboard())
            elif field == "dur":
                try:
                    val = int(txt)
                except ValueError:
                    await update.message.reply_text("\u274c Число.", reply_markup=admin_keyboard())
                    return
                update_plan(pid, duration_hours=val)
                dur_txt = "навсегда" if val == 0 else f"{val}ч"
                await update.message.reply_text(f"\u2705 Длительность <code>{pid}</code> = {dur_txt}", parse_mode=ParseMode.HTML, reply_markup=plans_admin_keyboard())
            elif field == "name":
                update_plan(pid, name=txt)
                await update.message.reply_text(f"\u2705 Название <code>{pid}</code> = {txt}", parse_mode=ParseMode.HTML, reply_markup=plans_admin_keyboard())
            return

    # ── No waiting state and has subscription → generate quote on any text
    if not waiting:
        if not await check_sub(update):
            return
        msg = await update.message.reply_text("\u23f3 Генерирую...")
        quote = await generate_quote("интересную цитату на заданную тему", txt)
        increment_stat("free_text")
        increment_requests(u.id)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("\U0001f4cb Категории", callback_data="show_cats")],
            [InlineKeyboardButton("\U0001f519 Меню", callback_data="main_menu")],
        ])
        await msg.edit_text(f"\U0001f4ac {quote}", parse_mode=ParseMode.HTML, reply_markup=kb)


async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.pop("waiting", None)
    await update.message.reply_text("Отменено.", reply_markup=main_menu_keyboard(update.effective_user.id))


# ── Setup ───────────────────────────────────────────────────────────────

async def post_init(app: Application):
    cmds = [
        BotCommand("start", "Запустить бота"),
        BotCommand("help", "Помощь"),
        BotCommand("cancel", "Отменить действие"),
    ]
    await app.bot.set_my_commands(cmds)
    logger.info("Bot started!")


def main():
    app = Application.builder().token(TELEGRAM_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(PreCheckoutQueryHandler(pre_checkout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    logger.info("Starting polling...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
