"""
نقطه ورودی ربات.
"""
import logging
import os

from dotenv import load_dotenv

# Load configuration before importing bot.py, which reads OWNER_ID at
# module import time.
load_dotenv()

from bot import build_application
from birthday_scheduler import BirthdayScheduler

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token or token.startswith("123456789:"):
        raise RuntimeError(
            "BOT_TOKEN تنظیم نشده یا هنوز مقدار نمونه است. "
            "توکن واقعی را در فایل .env یا متغیرهای محیطی قرار دهید."
        )

    application = build_application(token)

    # زمان‌بندی بررسی روزانه تولدها
    scheduler = BirthdayScheduler(application)
    scheduler.start()

    logger.info("ربات در حال اجرا است...")
    application.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
