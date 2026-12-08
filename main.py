"""
نقطه ورودی ربات.
"""
import logging
import os

from dotenv import load_dotenv

from bot import build_application
from birthday_scheduler import BirthdayScheduler

load_dotenv()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN در فایل .env تنظیم نشده است.")

    application = build_application(token)

    # زمان‌بندی بررسی روزانه تولدها
    scheduler = BirthdayScheduler(application)
    scheduler.start()

    logger.info("ربات در حال اجرا است...")
    application.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
