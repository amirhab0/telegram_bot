"""
بررسی روزانه تولدها و ارسال پیام تبریک به چت مقصد.
از APScheduler با منطقه زمانی Asia/Tehran استفاده می‌شود.
"""
import logging
from html import escape
from datetime import time
from zoneinfo import ZoneInfo

from telegram import Bot
from telegram.ext import Application

import jdatetime

from database import get_people_birthday_today, get_target_chat

logger = logging.getLogger(__name__)

TEHRAN_TZ = ZoneInfo("Asia/Tehran")
CHECK_TIME = time(hour=8, minute=0, tzinfo=TEHRAN_TZ)  # هر روز ساعت ۸ صبح تهران


def build_birthday_message(people) -> str:
    if not people:
        return ""
    if len(people) == 1:
        p = people[0]
        return (
            f"🎂 امروز تولد <b>{escape(str(p['name']))}</b> است!\n"
            f"تاریخ تولد: {p['day']}/{p['month']}/{p['year']} (شمسی)\n\n"
            "یادت نره پیام تبریک بذاری 🎁"
        )
    lines = [f"🎂 امروز تولد <b>{len(people)} نفر</b> است! ✨\n"]
    for p in people:
        lines.append(
            f"• {escape(str(p['name']))} — {p['day']}/{p['month']}/{p['year']} (شمسی)"
        )
    lines.append("\nیادت نره به همه پیام تبریک بفرستی 🎁")
    return "\n".join(lines)


class BirthdayScheduler:
    def __init__(self, application: Application):
        self.application = application
        self.job = None

    def start(self) -> None:
        jq = self.application.job_queue
        if jq is None:
            logger.error("JobQueue فعال نیست. بررسی تولدها غیرفعال می‌ماند.")
            return
        self.job = jq.run_daily(
            self._check_birthdays,
            time=CHECK_TIME,
            name="daily_birthday_check",
        )
        logger.info("بررسی تولدها هر روز ساعت ۰۸:۰۰ آسيا/تهران برنامه‌ریزی شد.")

    async def stop(self) -> None:
        if self.job:
            self.job.schedule_removal()

    async def _check_birthdays(self, context) -> None:
        """کارjob که هر روز اجرا می‌شود."""
        today = jdatetime.date.today()
        people = get_people_birthday_today(today.day, today.month)
        if not people:
            logger.info(f"هیچ تولدی برای امروز ({today}) پیدا نشد.")
            return

        target_chat = get_target_chat()
        if target_chat is None:
            logger.warning("چت مقصد تنظیم نشده است؛ پیام تولد ارسال نمی‌شود.")
            return

        message = build_birthday_message(people)
        try:
            await self.application.bot.send_message(
                chat_id=target_chat,
                text=message,
                parse_mode="HTML",
            )
            logger.info(f"پیام تولد برای {len(people)} نفر ارسال شد.")
        except Exception as exc:
            logger.exception(f"خطا در ارسال پیام تولد: {exc}")
