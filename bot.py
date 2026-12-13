"""
هندلرهای ربات تلگرام با منوی اینلاین مدرن (CallbackQuery).
"""
import logging
import os
import tempfile
from datetime import datetime
from functools import wraps
from typing import Dict
from zoneinfo import ZoneInfo

from telegram import Update, InputFile, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    ConversationHandler,
    CallbackQueryHandler,
    ApplicationHandlerStop,
    filters,
)

import jdatetime

from database import (
    init_db,
    add_person,
    add_people,
    get_all_people,
    count_people,
    delete_person,
    update_person,
    replace_people,
    get_admin_ids,
    is_authorized,
    add_authorized,
    remove_authorized,
    get_authorized,
)
from excel_handler import read_excel, create_template, export_excel

logger = logging.getLogger(__name__)

try:
    OWNER_ID = int(os.getenv("OWNER_ID", "0"))
except ValueError as exc:
    raise RuntimeError("OWNER_ID باید یک شناسه عددی معتبر باشد.") from exc

# ---------------------------------------------------------------- Callback data ---
CB_MAIN = "menu_main"
CB_LIST = "menu_list"
CB_ADD = "menu_add"
CB_EXCEL = "menu_excel"
CB_EXCEL_UPLOAD = "excel_upload"
CB_EXCEL_IMPORT_ADD = "excel_import_add"
CB_EXCEL_IMPORT_REPLACE = "excel_import_replace"
CB_EXCEL_IMPORT_CANCEL = "excel_import_cancel"
CB_TEMPLATE = "menu_template"
CB_EXPORT = "menu_export"
CB_SETTINGS = "menu_settings"
CB_STATS = "menu_stats"
CB_MYID = "menu_myid"
CB_HELP = "menu_help"
CB_ADMIN = "menu_admin"
CB_ADMIN_ADD = "admin_add"
CB_ADMIN_REMOVE = "admin_remove"
CB_ADMIN_LIST = "admin_list"
CB_BACK = "menu_back"
CB_LIST_PAGE = "people_page"
CB_PERSON_DELETE = "people_delete"
CB_PERSON_DELETE_CONFIRM = "people_delete_confirm"
CB_PERSON_DELETE_CANCEL = "people_delete_cancel"
CB_LIST_MONTHS = "people_months"
CB_LIST_MONTH = "people_month"
CB_LIST_SEARCH = "people_search"
CB_LIST_SEARCH_CANCEL = "people_search_cancel"
CB_LIST_SEARCH_CLEAR = "people_search_clear"
CB_PERSON_DETAILS = "people_details"
CB_PERSON_EDIT = "people_edit"
PEOPLE_PER_PAGE = 8
JALALI_MONTHS = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)
TEHRAN_TZ = ZoneInfo("Asia/Tehran")

# حالت‌های dialogue برای افزودن دستی
ASK_NAME, ASK_DAY, ASK_MONTH, ASK_YEAR = range(4)
EDIT_NAME, EDIT_DAY, EDIT_MONTH, EDIT_YEAR = range(4, 8)

# موقت نگه‌داشتن اطلاعات در حال وارد کردن
user_input: Dict[int, Dict] = {}


def is_valid_jalali_date(day: int, month: int, year: int) -> bool:
    if not (1 <= month <= 12):
        return False
    if not (1 <= day <= 31):
        return False
    if not (1300 <= year <= 1500):
        return False
    try:
        jdatetime.date(year, month, day)
        return True
    except ValueError:
        return False


def is_owner(user_id: int) -> bool:
    return bool(OWNER_ID) and user_id == OWNER_ID


def check_auth(user_id: int) -> bool:
    return is_authorized(user_id, OWNER_ID if OWNER_ID else None)


# ---------------------------------------------------------------- کیبوردها ---
def main_keyboard(is_owner_flag: bool = False) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton("📋 لیست تولدها", callback_data=CB_LIST)],
        [InlineKeyboardButton("🎂 افزودن همکار", callback_data=CB_ADD)],
        [InlineKeyboardButton("📁 فایل اکسل", callback_data=CB_EXCEL)],
        [InlineKeyboardButton("⚙️ تنظیمات", callback_data=CB_SETTINGS)],
        [InlineKeyboardButton("🆔 شناسه من", callback_data=CB_MYID)],
        [InlineKeyboardButton("❓ راهنما", callback_data=CB_HELP)],
    ]
    if is_owner_flag:
        buttons.insert(
            4, [InlineKeyboardButton("👤 مدیریت کاربران", callback_data=CB_ADMIN)]
        )
    return InlineKeyboardMarkup(buttons)


def excel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📤 بارگذاری فایل اکسل", callback_data=CB_EXCEL_UPLOAD)],
            [InlineKeyboardButton("📄 قالب فایل اکسل", callback_data=CB_TEMPLATE)],
            [InlineKeyboardButton("📥 خروجی همه تولدها", callback_data=CB_EXPORT)],
            [InlineKeyboardButton("🔙 بازگشت", callback_data=CB_MAIN)],
        ]
    )


def settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📊 آمار و دریافت‌کنندگان اعلان", callback_data=CB_STATS)],
            [InlineKeyboardButton("🔙 بازگشت", callback_data=CB_MAIN)],
        ]
    )


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "➕ اضافه کردن کاربر مجاز", callback_data=CB_ADMIN_ADD
                )
            ],
            [
                InlineKeyboardButton(
                    "➖ حذف کاربر مجاز", callback_data=CB_ADMIN_REMOVE
                )
            ],
            [
                InlineKeyboardButton(
                    "📋 لیست کاربران مجاز", callback_data=CB_ADMIN_LIST
                )
            ],
            [InlineKeyboardButton("🔙 بازگشت", callback_data=CB_MAIN)],
        ]
    )


def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔙 بازگشت به منوی اصلی", callback_data=CB_MAIN)]]
    )


# ---------------------------------------------------------------- کمک‌کننده ---
async def send_or_edit(
    update: Update,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    parse_mode: str | None = None,
) -> None:
    """اگر پاسخ به کالبک کوئری باشد، متن پیام را ویرایش می‌کند؛ در غیر این صورت پیام جدید می‌فرستد."""
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            text, reply_markup=reply_markup, parse_mode=parse_mode
        )
    else:
        await update.effective_message.reply_text(
            text, reply_markup=reply_markup, parse_mode=parse_mode
        )


async def send_excel_document(
    message,
    path: str,
    filename: str,
    caption: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Send a generated workbook as binary data and remove its temporary file."""
    try:
        with open(path, "rb") as workbook_file:
            await message.reply_document(
                document=InputFile(workbook_file, filename=filename),
                caption=caption,
                reply_markup=reply_markup,
            )
    finally:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def temporary_excel_path(prefix: str) -> str:
    """Reserve a unique temporary path for a workbook generator."""
    fd, path = tempfile.mkstemp(prefix=prefix, suffix=".xlsx")
    os.close(fd)
    return path


def require_auth(func):
    """دکوراتور برای بررسی دسترسی کاربر (برای پیام و کالبک)."""

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if user is None:
            return
        if not check_auth(user.id):
            if update.callback_query:
                await update.callback_query.answer(
                    "⛔ شما به ربات دسترسی ندارید.", show_alert=True
                )
            else:
                await update.effective_message.reply_text(
                    "⛔ شما به ربات دسترسی ندارید."
                )
            return
        return await func(update, context)

    return wrapper


# ---------------------------------------------------------------- منوی اصلی ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    auth = check_auth(user.id)

    if not auth:
        await send_or_edit(
            update,
            "👋 سلام! من ربات یادآور تولد همکاران هستم.\n\n"
            "⛔ شما به ربات دسترسی ندارید.\n"
            "ابتدا با دستور /myid شناسه خود را بگیرید و به مدیر ربات بفرستید تا دسترسی فعال شود.",
            reply_markup=InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("🆔 شناسه من", callback_data=CB_MYID)],
                    [InlineKeyboardButton("❓ راهنما", callback_data=CB_HELP)],
                ]
            ),
        )
        return

    status = "✅ شما به ربات دسترسی دارید."
    text = f"🏠 منوی اصلی ربات تولدها\n\n{status}"
    await send_or_edit(
        update,
        text,
        reply_markup=main_keyboard(is_owner(user.id)),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "📖 راهنمای استفاده:\n\n"
        "(دستورات زیر از طریق منو هم قابل دسترسی هستند)\n"
        "• 📋 لیست تولدها — نمایش تولدهای ماه جاری، انتخاب ماه و جستجو بر اساس نام\n"
        "• 🎂 افزودن همکار — افزودن دستی فرد جدید\n"
        "• 📁 فایل اکسل — بارگذاری فایل یا دریافت قالب/خروجی\n"
        "• ⚙️ تنظیمات — مشاهده آمار و دریافت‌کنندگان اعلان\n"
        "• 🆔 شناسه من — نمایش شناسه عددی خودتان\n"
        "• ❓ راهنما — این پیام\n\n"
        "(فقط مالک ربات)\n"
        "• 👤 مدیریت کاربران — اضافه/حذف/لیست کاربران مجاز\n\n"
        "📁 فرمت اکسل:\nستون‌های جداگانه «نام»، «روز»، «ماه»، «سال» (شمسی).\n\n"
        "⏰ هر روز ساعت ۰۸:۰۰ به وقت تهران، تولدهای امروز اعلام می‌شود."
    )
    await send_or_edit(update, text, reply_markup=back_keyboard())


async def myid_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    await send_or_edit(
        update,
        f"🆔 شناسه کاربری شما: <code>{user.id}</code>\n"
        "این شناسه را به مدیر ربات بفرستید تا دسترسی به شما داده شود.",
        reply_markup=back_keyboard(),
        parse_mode="HTML",
    )


async def cb_myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the inline button that displays the user's Telegram ID."""
    await myid_cmd(update, context)


async def cb_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the inline button that displays the help text."""
    await help_command(update, context)


# ---------------------------------------------------------------- هندلرهای منو ---
async def cb_main(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await start(update, context)


@require_auth
async def cb_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    current_month = jdatetime.date.fromgregorian(
        date=datetime.now(TEHRAN_TZ).date()
    ).month
    context.user_data["birthday_list_month"] = current_month
    context.user_data["birthday_list_search"] = ""
    await show_people_list(update, context, page=0)


async def show_people_list(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    page: int = 0,
    notice: str | None = None,
) -> None:
    people = get_all_people()
    month = context.user_data.get("birthday_list_month", 0)
    search = context.user_data.get("birthday_list_search", "")
    if month:
        people = [person for person in people if person["month"] == month]
    if search:
        normalized_search = normalize_person_name(search)
        people = [
            person for person in people
            if normalized_search in normalize_person_name(person["name"])
        ]

    page_count = (len(people) + PEOPLE_PER_PAGE - 1) // PEOPLE_PER_PAGE
    page = max(0, min(page, page_count - 1)) if page_count else 0
    start = page * PEOPLE_PER_PAGE
    page_people = people[start : start + PEOPLE_PER_PAGE]
    lines = []
    if notice:
        lines.extend([notice, ""])
    keyboard = []
    month_label = JALALI_MONTHS[month - 1] if month else "همه ماه‌ها"
    if people:
        lines.extend(
            [
                f"🎂 تولدهای {month_label} ({start + 1} تا {start + len(page_people)} از {len(people)})",
                "برای ویرایش یا حذف، نام شخص را انتخاب کنید:",
                "",
            ]
        )
    else:
        lines.append(f"🎂 تولدی در {month_label} پیدا نشد.")
        if search:
            lines.append(f"عبارت جستجو: «{search}»")
        lines.append("")

    keyboard.append(
        [InlineKeyboardButton("📅 انتخاب ماه", callback_data=CB_LIST_MONTHS)]
    )
    keyboard.append(
        [InlineKeyboardButton("🔎 جستجو بر اساس نام", callback_data=CB_LIST_SEARCH)]
    )
    if search:
        keyboard.append(
            [InlineKeyboardButton("پاک کردن جستجو", callback_data=CB_LIST_SEARCH_CLEAR)]
        )

    for index, person in enumerate(page_people, start=start + 1):
        name = " ".join(str(person["name"]).split())[:100]
        birthday = f"{person['day']}/{person['month']}/{person['year']}"
        label_prefix = f"{index}. "
        label_suffix = f" — 🎂 {birthday}"
        button_name = name[: max(1, 64 - len(label_prefix) - len(label_suffix))]
        keyboard.append(
            [
                InlineKeyboardButton(
                    f"{label_prefix}{button_name}{label_suffix}",
                    callback_data=f"{CB_PERSON_DETAILS}:{person['id']}:{page}",
                )
            ]
        )

    navigation = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️ قبلی", callback_data=f"{CB_LIST_PAGE}:{page - 1}"
            )
        )
    if page + 1 < page_count:
        navigation.append(
            InlineKeyboardButton("بعدی ➡️", callback_data=f"{CB_LIST_PAGE}:{page + 1}")
        )
    if navigation:
        keyboard.append(navigation)
    keyboard.append(
        [InlineKeyboardButton("🔙 بازگشت به منوی اصلی", callback_data=CB_MAIN)]
    )
    await send_or_edit(
        update, "\n".join(lines), reply_markup=InlineKeyboardMarkup(keyboard)
    )


def normalize_person_name(value: str) -> str:
    return (
        " ".join(str(value).split())
        .casefold()
        .replace("ي", "ی")
        .replace("ك", "ک")
        .replace("\u200c", "")
    )


@require_auth
async def cb_list_months(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    buttons = [[InlineKeyboardButton("همه ماه‌ها", callback_data=f"{CB_LIST_MONTH}:0")]]
    for start_month in range(1, 13, 3):
        buttons.append(
            [
                InlineKeyboardButton(
                    JALALI_MONTHS[month - 1],
                    callback_data=f"{CB_LIST_MONTH}:{month}",
                )
                for month in range(start_month, min(start_month + 3, 13))
            ]
        )
    buttons.append(
        [InlineKeyboardButton("🔙 بازگشت به فهرست", callback_data=CB_LIST)]
    )
    await send_or_edit(
        update,
        "ماه موردنظر را برای دیدن تولدها انتخاب کنید:",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


@require_auth
async def cb_list_month(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    month = int(update.callback_query.data.rsplit(":", 1)[1])
    context.user_data["birthday_list_month"] = month
    context.user_data["birthday_list_search"] = ""
    await show_people_list(update, context, page=0)


@require_auth
async def cb_list_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["birthday_list_search_pending"] = True
    month = context.user_data.get("birthday_list_month", 0)
    scope = JALALI_MONTHS[month - 1] if month else "همه ماه‌ها"
    query = update.callback_query
    await query.answer()
    await query.message.reply_text(
        f"نام یا بخشی از نام همکار را بفرستید تا در تولدهای {scope} جستجو کنم:",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("لغو", callback_data=f"{CB_LIST_SEARCH_CANCEL}:{month}")]]
        ),
    )


async def receive_list_search(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if not context.user_data.get("birthday_list_search_pending"):
        return
    user = update.effective_user
    if user is None or not check_auth(user.id):
        context.user_data["birthday_list_search_pending"] = False
        if user is not None:
            await update.effective_message.reply_text(
                "⛔ شما به ربات دسترسی ندارید."
            )
        raise ApplicationHandlerStop
    search = update.effective_message.text.strip()
    context.user_data["birthday_list_search_pending"] = False
    context.user_data["birthday_list_search"] = search
    await show_people_list(update, context, page=0)
    raise ApplicationHandlerStop


@require_auth
async def cb_list_search_cancel(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    month = int(update.callback_query.data.rsplit(":", 1)[1])
    context.user_data["birthday_list_search_pending"] = False
    context.user_data["birthday_list_month"] = month
    await show_people_list(update, context, page=0)


@require_auth
async def cb_list_search_clear(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    context.user_data["birthday_list_search"] = ""
    await show_people_list(update, context, page=0)


@require_auth
async def cb_list_page(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    page = int(update.callback_query.data.rsplit(":", 1)[1])
    await show_people_list(update, context, page=page)


@require_auth
async def cb_person_details(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _, person_id, page = update.callback_query.data.split(":")
    person_id, page = int(person_id), int(page)
    person = next((p for p in get_all_people() if p["id"] == person_id), None)
    if person is None:
        await show_people_list(update, context, page, "این همکار قبلاً حذف شده است.")
        return
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✏️ ویرایش", callback_data=f"{CB_PERSON_EDIT}:{person_id}:{page}")],
            [InlineKeyboardButton("🗑 حذف", callback_data=f"{CB_PERSON_DELETE}:{person_id}:{page}")],
            [InlineKeyboardButton("🔙 بازگشت به فهرست", callback_data=f"{CB_LIST_PAGE}:{page}")],
        ]
    )
    await send_or_edit(
        update,
        f"🎂 {person['name']}\nتاریخ تولد: {person['day']}/{person['month']}/{person['year']} (شمسی)\nشناسه: #{person['id']}",
        reply_markup=keyboard,
    )


@require_auth
async def person_edit_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    _, person_id, page = update.callback_query.data.split(":")
    person_id, page = int(person_id), int(page)
    person = next((p for p in get_all_people() if p["id"] == person_id), None)
    if person is None:
        await show_people_list(update, context, page, "این همکار قبلاً حذف شده است.")
        return ConversationHandler.END
    context.user_data["editing_person_id"] = person_id
    context.user_data["editing_person_page"] = page
    user_input[update.effective_user.id] = {"name": person["name"]}
    await update.callback_query.answer()
    await update.callback_query.edit_message_text(
        f"نام فعلی: {person['name']}\nنام جدید را بفرستید. برای لغو /cancel را بفرستید."
    )
    return EDIT_NAME


async def edit_person_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.effective_message.text.strip()
    if not name:
        await update.effective_message.reply_text("نام نمی‌تواند خالی باشد. دوباره بفرستید:")
        return EDIT_NAME
    user_input[update.effective_user.id]["name"] = name
    await update.effective_message.reply_text("روز تولد جدید را بفرستید (۱ تا ۳۱):")
    return EDIT_DAY


async def edit_person_day(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        day = int(update.effective_message.text.strip())
    except ValueError:
        await update.effective_message.reply_text("لطفاً روز را به صورت عدد بفرستید:")
        return EDIT_DAY
    user_input[update.effective_user.id]["day"] = day
    await update.effective_message.reply_text("ماه تولد جدید را بفرستید (۱ تا ۱۲):")
    return EDIT_MONTH


async def edit_person_month(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        month = int(update.effective_message.text.strip())
    except ValueError:
        await update.effective_message.reply_text("لطفاً ماه را به صورت عدد بفرستید:")
        return EDIT_MONTH
    user_input[update.effective_user.id]["month"] = month
    await update.effective_message.reply_text("سال تولد جدید را بفرستید (شمسی):")
    return EDIT_YEAR


async def edit_person_year(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        year = int(update.effective_message.text.strip())
    except ValueError:
        await update.effective_message.reply_text("لطفاً سال را به صورت عدد بفرستید:")
        return EDIT_YEAR
    data = user_input.pop(update.effective_user.id, {})
    person_id = context.user_data.pop("editing_person_id", None)
    page = context.user_data.pop("editing_person_page", 0)
    if not is_valid_jalali_date(data.get("day"), data.get("month"), year):
        await update.effective_message.reply_text(
            "تاریخ واردشده معتبر نیست. ویرایش لغو شد؛ از فهرست دوباره تلاش کنید."
        )
        return ConversationHandler.END
    if not person_id or not update_person(person_id, data["name"], data["day"], data["month"], year):
        await update.effective_message.reply_text(
            "این تغییر ذخیره نشد؛ ممکن است اطلاعات تکراری باشد یا همکار حذف شده باشد."
        )
        return ConversationHandler.END
    await update.effective_message.reply_text("✅ اطلاعات تولد به‌روزرسانی شد.")
    await show_people_list(update, context, page)
    return ConversationHandler.END


@require_auth
async def cb_person_delete(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _, person_id, page = update.callback_query.data.split(":")
    person_id, page = int(person_id), int(page)
    person = next((p for p in get_all_people() if p["id"] == person_id), None)
    if person is None:
        await show_people_list(update, context, page, "این همکار قبلاً حذف شده است.")
        return

    name = " ".join(str(person["name"]).split())[:100]
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "✅ بله، حذف شود",
                    callback_data=f"{CB_PERSON_DELETE_CONFIRM}:{person_id}:{page}",
                ),
                InlineKeyboardButton(
                    "لغو", callback_data=f"{CB_PERSON_DELETE_CANCEL}:{page}"
                ),
            ]
        ]
    )
    await send_or_edit(
        update, f"همکار «{name}» از فهرست حذف شود؟", reply_markup=keyboard
    )


@require_auth
async def cb_person_delete_confirm(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    _, person_id, page = update.callback_query.data.split(":")
    person_id, page = int(person_id), int(page)
    person = next((p for p in get_all_people() if p["id"] == person_id), None)
    if person is None:
        await show_people_list(update, context, page, "این همکار قبلاً حذف شده است.")
        return
    delete_person(person_id)
    name = " ".join(str(person["name"]).split())[:100]
    await show_people_list(update, context, page, f"✅ «{name}» حذف شد.")


@require_auth
async def cb_person_delete_cancel(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    page = int(update.callback_query.data.rsplit(":", 1)[1])
    await show_people_list(update, context, page)


@require_auth
async def cb_excel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_or_edit(
        update, "📁 گزینه‌های فایل اکسل:", reply_markup=excel_keyboard()
    )


@require_auth
async def cb_excel_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_or_edit(
        update,
        "📤 لطفاً فایل اکسل با پسوند .xlsx را همین‌جا ارسال کنید.",
        reply_markup=back_keyboard(),
    )


@require_auth
async def cb_template(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    path = create_template(temporary_excel_path("template_birthdays_"))
    await send_excel_document(
        query.message,
        path,
        "template_birthdays.xlsx",
        caption="📄 فایل مثال اکسل. ستون‌ها: نام | روز | ماه | سال (شمسی).",
    )
    await query.edit_message_text("فایل قالب ارسال شد.", reply_markup=back_keyboard())


@require_auth
async def cb_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    people = get_all_people()
    if not people:
        await send_or_edit(
            update, "هیچ فردی ذخیره نشده است.", reply_markup=back_keyboard()
        )
        return
    await query.answer()
    path = export_excel(people, temporary_excel_path("all_birthdays_"))
    await send_excel_document(
        query.message,
        path,
        "all_birthdays.xlsx",
        caption=f"📥 لیست کامل {len(people)} نفر ذخیره‌شده.",
    )
    await query.edit_message_text("فایل خروجی ارسال شد.", reply_markup=back_keyboard())


@require_auth
async def cb_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_or_edit(
        update, "⚙️ منوی تنظیمات:", reply_markup=settings_keyboard()
    )


@require_auth
async def cb_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    n = count_people()
    recipients = len(get_admin_ids(OWNER_ID))
    await send_or_edit(
        update,
        f"📊 تعداد افراد ذخیره‌شده: {n}\n"
        f"🎂 اعلان تولد برای {recipients} مدیر (مالک و کاربران مجاز) ارسال می‌شود.",
        reply_markup=back_keyboard(),
    )


# ---------------------------------------------------------------- آپلود اکسل ---
@require_auth
async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    document = update.effective_message.document
    if not document:
        return

    file_name = (document.file_name or "").lower()
    if not file_name.endswith(".xlsx"):
        await update.effective_message.reply_text(
            "❗ لطفاً فقط فایل اکسل (.xlsx) بفرستید."
        )
        return

    with tempfile.NamedTemporaryFile(prefix="birthday_upload_", suffix=".xlsx", delete=False) as tmp_file:
        tmp_path = tmp_file.name
    try:
        file = await context.bot.get_file(document.file_id)
        await file.download_to_drive(tmp_path)
        people = read_excel(tmp_path)
    except ValueError as exc:
        await update.effective_message.reply_text(f"❌ خطا در خواندن فایل:\n{exc}")
        return
    except Exception as exc:
        logger.exception("خطای نامشخص در خواندن اکسل")
        await update.effective_message.reply_text(f"❌ خطای نامشخص: {exc}")
        return
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    if not people:
        await update.effective_message.reply_text("فایل خالی است یا داده‌ای پیدا نشد.")
        return

    context.user_data["pending_excel_people"] = people
    await update.effective_message.reply_text(
        f"فایل معتبر است و {len(people)} تولد دارد. چه کاری انجام دهم؟\n\n"
        "افزودن، اطلاعات فعلی را نگه می‌دارد و موارد تکراری را نادیده می‌گیرد.\n"
        "جایگزینی، کل فهرست فعلی را با اطلاعات این فایل عوض می‌کند.",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("➕ افزودن به فهرست فعلی", callback_data=CB_EXCEL_IMPORT_ADD)],
                [InlineKeyboardButton("🔄 جایگزینی کل فهرست", callback_data=CB_EXCEL_IMPORT_REPLACE)],
                [InlineKeyboardButton("لغو", callback_data=CB_EXCEL_IMPORT_CANCEL)],
            ]
        ),
    )


@require_auth
async def cb_excel_import_choice(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    people = context.user_data.pop("pending_excel_people", None)
    await query.answer()
    if not people:
        await query.edit_message_text("فایل آماده واردکردن نیست؛ لطفاً دوباره آن را بفرستید.")
        return

    replace = query.data == CB_EXCEL_IMPORT_REPLACE
    result = replace_people(people) if replace else add_people(people)
    action = "جایگزین شد" if replace else "به فهرست اضافه شد"
    await query.edit_message_text(
        f"✅ فایل اکسل {action}.\n"
        f"افزوده شده: {result['added']} نفر\n"
        f"تکراری (نادیده گرفته‌شده): {result['skipped']} نفر\n"
        f"کل ذخیره‌شده: {count_people()} نفر",
        reply_markup=main_keyboard(is_owner(update.effective_user.id)),
    )


@require_auth
async def cb_excel_import_cancel(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    context.user_data.pop("pending_excel_people", None)
    await update.callback_query.answer()
    await update.callback_query.edit_message_text(
        "واردکردن فایل لغو شد.",
        reply_markup=main_keyboard(is_owner(update.effective_user.id)),
    )


# ---------------------------------------------------------------- افزودن دستی ---
@require_auth
async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "📝 لطفاً نام شخص را بفرست:\n(برای لغو /cancel بفرست)"
        )
    else:
        await update.effective_message.reply_text(
            "📝 لطفاً نام شخص را بفرست:\n(برای لغو /cancel بفرست)"
        )
    return ASK_NAME


async def add_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.effective_message.text.strip()
    if not name:
        await update.effective_message.reply_text("❗ نام نمی‌تواند خالی باشد. دوباره بفرست:")
        return ASK_NAME
    user_input[update.effective_user.id] = {"name": name}
    await update.effective_message.reply_text("روز تولد را بفرست (عدد ۱ تا ۳۱):")
    return ASK_DAY


async def add_day(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        day = int(update.effective_message.text.strip())
    except ValueError:
        await update.effective_message.reply_text("❗ لطفاً عدد معتبر بفرست.")
        return ASK_DAY
    user_input[update.effective_user.id]["day"] = day
    await update.effective_message.reply_text("ماه تولد را بفرست (عدد ۱ تا ۱۲):")
    return ASK_MONTH


async def add_month(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        month = int(update.effective_message.text.strip())
    except ValueError:
        await update.effective_message.reply_text("❗ لطفاً عدد معتبر بفرست.")
        return ASK_MONTH
    user_input[update.effective_user.id]["month"] = month
    await update.effective_message.reply_text("سال تولد (شمسی) را بفرست (مثلاً ۱۳۹۰):")
    return ASK_YEAR


async def add_year(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        year = int(update.effective_message.text.strip())
    except ValueError:
        await update.effective_message.reply_text("❗ لطفاً عدد معتبر بفرست.")
        return ASK_YEAR

    data = user_input.pop(update.effective_user.id, {})
    name = data.get("name")
    day = data.get("day")
    month = data.get("month")

    if not is_valid_jalali_date(day, month, year):
        await update.effective_message.reply_text(
            "❗ تاریخ وارد شده معتبر نیست (شمسی). لطفاً با /add دوباره سعی کن."
        )
        return ConversationHandler.END

    ok = add_person(name, day, month, year)
    if ok:
        await update.effective_message.reply_text(
            f"✅ {name} با تاریخ {day}/{month}/{year} ذخیره شد."
        )
    else:
        await update.effective_message.reply_text(
            "ℹ️ این شخص با همین تاریخ قبلاً ذخیره شده بود (تکراری نبود اضافه نشد)."
        )
    await update.effective_message.reply_text(
        "بازگشت به منو:", reply_markup=main_keyboard(is_owner(update.effective_user.id))
    )
    return ConversationHandler.END


async def add_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_input.pop(update.effective_user.id, None)
    context.user_data.pop("editing_person_id", None)
    context.user_data.pop("editing_person_page", None)
    await update.effective_message.reply_text(
        "❌ لغو شد.", reply_markup=main_keyboard(is_owner(update.effective_user.id))
    )
    return ConversationHandler.END


# ---------------------------------------------------------------- لیست / حذف ---
@require_auth
async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await cb_list(update, context)


@require_auth
async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.effective_message.reply_text(
            "نحوه استفاده: /delete <id>\nشناسه را از لیست بگیرید."
        )
        return
    try:
        pid = int(context.args[0])
    except ValueError:
        await update.effective_message.reply_text("❗ شناسه باید عدد باشد.")
        return
    if delete_person(pid):
        await update.effective_message.reply_text(
            f"✅ شخص #{pid} حذف شد.",
            reply_markup=main_keyboard(is_owner(update.effective_user.id)),
        )
    else:
        await update.effective_message.reply_text(
            f"ℹ️ کسی با شناسه #{pid} یافت نشد."
        )


# ---------------------------------------------------------------- مدیریت دسترسی ---
@require_auth
async def cb_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_owner(user.id):
        if update.callback_query:
            await update.callback_query.answer("⛔ فقط مالک ربات.", show_alert=True)
        else:
            await update.effective_message.reply_text("⛔ فقط مالک ربات.")
        return
    await send_or_edit(
        update, "👤 منوی مدیریت کاربران:", reply_markup=admin_keyboard()
    )


@require_auth
async def cb_admin_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_owner(user.id):
        if update.callback_query:
            await update.callback_query.answer("⛔ فقط مالک ربات.", show_alert=True)
        return
    query = update.callback_query
    await query.answer()
    await send_or_edit(
        update,
        "➕ برای اضافه کردن کاربر مجاز، دستور زیر را بفرستید:\n"
        "/addadmin <user_id>\n\n"
        "شناسه عددی کاربر را می‌توانید از /myid بگیرید.",
        reply_markup=back_keyboard(),
    )


@require_auth
async def cb_admin_remove(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_owner(user.id):
        if update.callback_query:
            await update.callback_query.answer("⛔ فقط مالک ربات.", show_alert=True)
        return
    query = update.callback_query
    await query.answer()
    await send_or_edit(
        update,
        "➖ برای حذف کاربر مجاز، دستور زیر را بفرستید:\n"
        "/removeadmin <user_id>\n\n"
        "نمی‌توانید دسترسی مالک ربات را حذف کنید.",
        reply_markup=back_keyboard(),
    )


@require_auth
async def cb_admin_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_owner(user.id):
        if update.callback_query:
            await update.callback_query.answer("⛔ فقط مالک ربات.", show_alert=True)
        return
    query = update.callback_query
    await query.answer()
    users = get_authorized()
    lines = [f"👑 مالک ربات: <code>{OWNER_ID}</code>" if OWNER_ID else "👑 مالک ربات: تنظیم نشده است"]
    if users:
        lines.append("\n👥 کاربران مجاز:")
        for u in users:
            lines.append(f"• <code>{u['user_id']}</code> (افزوده شده در {u['added_at']})")
    else:
        lines.append("\nهیچ کاربر مجاز اضافی‌ای وجود ندارد.")
    await send_or_edit(
        update, "\n".join(lines), reply_markup=back_keyboard(), parse_mode="HTML"
    )


@require_auth
async def addadmin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_owner(user.id):
        await update.effective_message.reply_text("⛔ فقط مالک ربات.")
        return
    if not context.args:
        await update.effective_message.reply_text("نحوه استفاده: /addadmin <user_id>")
        return
    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.effective_message.reply_text("❗ شناسه باید عدد باشد.")
        return
    if add_authorized(target_id, user.id):
        await update.effective_message.reply_text(
            f"✅ کاربر {target_id} به عنوان کاربر مجاز اضافه شد.",
            reply_markup=main_keyboard(True),
        )
    else:
        await update.effective_message.reply_text(f"ℹ️ کاربر {target_id} قبلاً مجاز بود.")


@require_auth
async def removeadmin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_owner(user.id):
        await update.effective_message.reply_text("⛔ فقط مالک ربات.")
        return
    if not context.args:
        await update.effective_message.reply_text("نحوه استفاده: /removeadmin <user_id>")
        return
    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.effective_message.reply_text("❗ شناسه باید عدد باشد.")
        return
    if target_id == OWNER_ID:
        await update.effective_message.reply_text("ℹ️ نمی‌توانید دسترسی مالک ربات را حذف کنید.")
        return
    if remove_authorized(target_id):
        await update.effective_message.reply_text(
            f"✅ دسترسی کاربر {target_id} حذف شد.",
            reply_markup=main_keyboard(True),
        )
    else:
        await update.effective_message.reply_text(f"ℹ️ کاربر {target_id} در لیست مجازان نبود.")


@require_auth
async def admins_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await cb_admin_list(update, context)


# ---------------------------------------------------------------- دستورات Legacy ---
@require_auth
async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    n = count_people()
    recipients = len(get_admin_ids(OWNER_ID))
    await update.effective_message.reply_text(
        f"📊 تعداد افراد ذخیره‌شده: {n}\n"
        f"🎂 اعلان تولد برای {recipients} مدیر (مالک و کاربران مجاز) ارسال می‌شود.",
        reply_markup=main_keyboard(is_owner(update.effective_user.id)),
    )


@require_auth
async def template_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    path = create_template(temporary_excel_path("template_birthdays_"))
    await send_excel_document(
        update.effective_message,
        path,
        "template_birthdays.xlsx",
        caption="📄 فایل مثال اکسل. ستون‌ها: نام | روز | ماه | سال (شمسی).",
        reply_markup=main_keyboard(is_owner(update.effective_user.id)),
    )


@require_auth
async def export_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    people = get_all_people()
    if not people:
        await update.effective_message.reply_text("هیچ فردی ذخیره نشده است.")
        return
    path = export_excel(people, temporary_excel_path("all_birthdays_"))
    await send_excel_document(
        update.effective_message,
        path,
        "all_birthdays.xlsx",
        caption=f"📥 لیست کامل {len(people)} نفر ذخیره‌شده.",
        reply_markup=main_keyboard(is_owner(update.effective_user.id)),
    )


# ---------------------------------------------------------------- ساخت اپلیکیشن ---
def build_application(token: str) -> Application:
    init_db()
    application = Application.builder().token(token).build()

    # دستورات عمومی
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("menu", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("myid", myid_cmd))

    # دستور افزودن دستی (از طریق دستور یا دکمه منو)
    add_conv = ConversationHandler(
        entry_points=[
            CommandHandler("add", add_start),
            CallbackQueryHandler(add_start, pattern=f"^{CB_ADD}$"),
            CallbackQueryHandler(person_edit_start, pattern=rf"^{CB_PERSON_EDIT}:\d+:\d+$"),
        ],
        states={
            ASK_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_name)],
            ASK_DAY: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_day)],
            ASK_MONTH: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_month)],
            ASK_YEAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_year)],
            EDIT_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_person_name)],
            EDIT_DAY: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_person_day)],
            EDIT_MONTH: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_person_month)],
            EDIT_YEAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_person_year)],
        },
        fallbacks=[CommandHandler("cancel", add_cancel)],
        allow_reentry=True,
    )
    application.add_handler(add_conv)
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_list_search,
        ),
        group=-1,
    )

    # دکمه‌های منو (CallbackQuery)
    application.add_handler(CallbackQueryHandler(cb_main, pattern=f"^{CB_MAIN}$"))
    application.add_handler(CallbackQueryHandler(cb_list, pattern=f"^{CB_LIST}$"))
    application.add_handler(
        CallbackQueryHandler(cb_excel_upload, pattern=f"^{CB_EXCEL_UPLOAD}$")
    )
    application.add_handler(
        CallbackQueryHandler(
            cb_excel_import_choice,
            pattern=rf"^(?:{CB_EXCEL_IMPORT_ADD}|{CB_EXCEL_IMPORT_REPLACE})$",
        )
    )
    application.add_handler(
        CallbackQueryHandler(cb_excel_import_cancel, pattern=f"^{CB_EXCEL_IMPORT_CANCEL}$")
    )
    application.add_handler(
        CallbackQueryHandler(cb_list_months, pattern=f"^{CB_LIST_MONTHS}$")
    )
    application.add_handler(
        CallbackQueryHandler(cb_list_month, pattern=rf"^{CB_LIST_MONTH}:(?:[0-9]|1[0-2])$")
    )
    application.add_handler(
        CallbackQueryHandler(cb_list_search, pattern=f"^{CB_LIST_SEARCH}$")
    )
    application.add_handler(
        CallbackQueryHandler(
            cb_list_search_cancel,
            pattern=rf"^{CB_LIST_SEARCH_CANCEL}:(?:[0-9]|1[0-2])$",
        )
    )
    application.add_handler(
        CallbackQueryHandler(
            cb_list_search_clear, pattern=f"^{CB_LIST_SEARCH_CLEAR}$"
        )
    )
    application.add_handler(
        CallbackQueryHandler(cb_list_page, pattern=rf"^{CB_LIST_PAGE}:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(cb_person_details, pattern=rf"^{CB_PERSON_DETAILS}:\d+:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(
            cb_person_delete, pattern=rf"^{CB_PERSON_DELETE}:\d+:\d+$"
        )
    )
    application.add_handler(
        CallbackQueryHandler(
            cb_person_delete_confirm,
            pattern=rf"^{CB_PERSON_DELETE_CONFIRM}:\d+:\d+$",
        )
    )
    application.add_handler(
        CallbackQueryHandler(
            cb_person_delete_cancel, pattern=rf"^{CB_PERSON_DELETE_CANCEL}:\d+$"
        )
    )
    application.add_handler(CallbackQueryHandler(cb_excel, pattern=f"^{CB_EXCEL}$"))
    application.add_handler(CallbackQueryHandler(cb_template, pattern=f"^{CB_TEMPLATE}$"))
    application.add_handler(CallbackQueryHandler(cb_export, pattern=f"^{CB_EXPORT}$"))
    application.add_handler(CallbackQueryHandler(cb_settings, pattern=f"^{CB_SETTINGS}$"))
    application.add_handler(CallbackQueryHandler(cb_stats, pattern=f"^{CB_STATS}$"))
    application.add_handler(CallbackQueryHandler(cb_myid, pattern=f"^{CB_MYID}$"))
    application.add_handler(CallbackQueryHandler(cb_help, pattern=f"^{CB_HELP}$"))
    application.add_handler(CallbackQueryHandler(cb_admin, pattern=f"^{CB_ADMIN}$"))
    application.add_handler(CallbackQueryHandler(cb_admin_add, pattern=f"^{CB_ADMIN_ADD}$"))
    application.add_handler(CallbackQueryHandler(cb_admin_remove, pattern=f"^{CB_ADMIN_REMOVE}$"))
    application.add_handler(CallbackQueryHandler(cb_admin_list, pattern=f"^{CB_ADMIN_LIST}$"))

    # دستورات مدیریت (فقط مالک)
    application.add_handler(CommandHandler("addadmin", addadmin))
    application.add_handler(CommandHandler("removeadmin", removeadmin))
    application.add_handler(CommandHandler("admins", admins_list))

    # دستورات legacy (معمولی) برای کاربران مجاز
    application.add_handler(CommandHandler("stats", stats_cmd))
    application.add_handler(CommandHandler("template", template_cmd))
    application.add_handler(CommandHandler("export", export_cmd))
    application.add_handler(CommandHandler("list", list_cmd))
    application.add_handler(CommandHandler("delete", delete_cmd))

    # آپلود فایل اکسل
    application.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    return application
