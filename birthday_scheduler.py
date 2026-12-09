"""
بررسی روزانه تولدها و ارسال پیام تبریک برای مالک و کاربران مجاز.
از APScheduler با منطقه زمانی Asia/Tehran استفاده می‌شود.
"""
import logging
import os
from html import escape
from datetime import datetime, time
from zoneinfo import ZoneInfo

from telegram.ext import Application

import jdatetime

from database import get_admin_ids, get_people_birthday_today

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
        today = jdatetime.date.fromgregorian(
            date=datetime.now(TEHRAN_TZ).date()
        )
        people = get_people_birthday_today(today.day, today.month)
        if not people:
            logger.info(f"هیچ تولدی برای امروز ({today}) پیدا نشد.")
            return

        try:
            owner_id = int(os.getenv("OWNER_ID", "0"))
        except ValueError:
            logger.exception("OWNER_ID معتبر نیست؛ اعلان تولد ارسال نشد.")
            return
        admin_ids = get_admin_ids(owner_id)
        if not admin_ids:
            logger.warning("هیچ مدیری برای دریافت اعلان پیدا نشد.")
            return

        message = build_birthday_message(people)
        sent = 0
        for admin_id in admin_ids:
            try:
                await self.application.bot.send_message(
                    chat_id=admin_id,
                    text=message,
                    parse_mode="HTML",
                )
                sent += 1
            except Exception:
                logger.exception(
                    "ارسال اعلان تولد به مدیر %s ناموفق بود.", admin_id
                )
        logger.info(
            "اعلان تولد برای %s نفر به %s از %s مدیر ارسال شد.",
            len(people), sent, len(admin_ids),
        )
