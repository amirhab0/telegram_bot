"""
خواندن و نوشتن فایل اکسل تولدها.
ستون‌های مورد انتظار (بدون ترتیب خاص): نام، روز، ماه، سال.
همان‌ها به انگلیسی هم قابل پذیرش‌اند.
"""
from typing import List, Dict, Optional
import openpyxl
import os
import jdatetime

NAME_ALIASES = {"نام", "name", "fullname", "full_name"}
DAY_ALIASES = {"روز", "day"}
MONTH_ALIASES = {"ماه", "month"}
YEAR_ALIASES = {"سال", "year"}


def _normalize_header(value) -> Optional[str]:
    if value is None:
        return None
    v = str(value).strip().lower()
    if v in NAME_ALIASES:
        return "name"
    if v in DAY_ALIASES:
        return "day"
    if v in MONTH_ALIASES:
        return "month"
    if v in YEAR_ALIASES:
        return "year"
    return None


def read_excel(file_path: str) -> List[Dict]:
    """
    خواندن فایل اکسل و بازگرداندن لیست دیکشنری‌ها با کلیدهای name, day, month, year.
    """
    wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
    try:
        rows = wb.active.iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            return []

        col_map = {}
        for idx, cell in enumerate(header):
            norm = _normalize_header(cell)
            if norm:
                col_map[norm] = idx

        required = {"name", "day", "month", "year"}
        missing = required - set(col_map)
        if missing:
            raise ValueError(
                "ستون‌های ضروری در فایل پیدا نشدند: " + ", ".join(sorted(missing))
            )

        people = []
        for row_number, row in enumerate(rows, start=2):
            if not any(cell is not None and str(cell).strip() for cell in row):
                continue
            try:
                name_value = row[col_map["name"]]
                if name_value is None or not str(name_value).strip():
                    raise ValueError("نام خالی است")
                person = {
                    "name": str(name_value).strip(),
                    "day": int(row[col_map["day"]]),
                    "month": int(row[col_map["month"]]),
                    "year": int(row[col_map["year"]]),
                }
                jdatetime.date(
                    person["year"], person["month"], person["day"]
                )
            except (IndexError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"مقادیر سطر {row_number} کامل یا معتبر نیستند."
                ) from exc
            people.append(person)

        return people
    finally:
        wb.close()


def create_template(path: str = "template_birthdays.xlsx") -> str:
    """ساخت فایل اکسل مثال برای آپلود توسط کاربر."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "تولدها"
    headers = ["نام", "روز", "ماه", "سال"]
    ws.append(headers)
    # سطر‌های مثال
    ws.append(["امیرحسین احمدی", 12, 1, 1390])
    ws.append(["maryam", 5, 6, 1385])
    ws.append(["ali reza", 22, 12, 1395])
    wb.save(path)
    return path


def export_excel(people: List[Dict], path: str = "all_birthdays.xlsx") -> str:
    """خروجی اکسل از تمام افراد ذخیره‌شده."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "تولدها"
    ws.append(["id", "نام", "روز", "ماه", "سال"])
    for p in people:
        ws.append([p.get("id"), p["name"], p["day"], p["month"], p["year"]])
    wb.save(path)
    return path
