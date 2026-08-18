"""Generate HET Energo-savdo bot project plan as Word document."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "HET_Energo_Savdo_Bot_Loyiha_Rejasi.docx"


def _set_normal_style(doc: Document) -> None:
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)


def _add_title(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)


def _add_subtitle(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(text)
    run.font.size = Pt(12)
    run.font.color.rgb = RGBColor(0x44, 0x72, 0xC4)


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    doc.add_heading(text, level=level)


def _add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        doc.add_paragraph(item, style="List Bullet")


def _add_numbered(doc: Document, items: list[str]) -> None:
    for item in items:
        doc.add_paragraph(item, style="List Number")


def build_document() -> Document:
    doc = Document()
    _set_normal_style(doc)

    section = doc.sections[0]
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2)

    _add_title(doc, "HET ENERGO-SAVDO TELEGRAM BOT")
    _add_subtitle(doc, "Loyiha rejasi va texnik tavsifnoma")
    doc.add_paragraph()
    meta = doc.add_paragraph()
    meta.add_run("Tizim: HET Billing (het.xdevs.uz) — Hududiy Elektr Tarmoqlari\n")
    meta.add_run("Versiya: 0.1.0 | Til: Python 3.11+ | Sana: 2026-yil")
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.add_page_break()

  # 1
    _add_heading(doc, "1. Loyihaning maqsadi va qisqacha tavsifi", 1)
    doc.add_paragraph(
        "HET Energo-savdo Telegram bot — Toshkent shahridagi 12 tumanga tegishli "
        "Hududiy Elektr Tarmoqlari (HET) billing tizimidan ma'lumotlarni avtomatik "
        "olib, tahlil qilib va xodimlarga Telegram orqali yetkazadigan dasturiy yechim."
    )
    doc.add_paragraph(
        "Loyiha ikki asosiy qismdan tashkil topgan: (1) billing saytidan ma'lumot "
        "yig'ish va Excel hisobotlar yaratish konveyeri; (2) Telegram bot interfeysi "
        "orqali hisobotlarni yuborish, qidiruv, inspektor topshiriqlari va billing "
        "yangilash funksiyalari."
    )

    _add_heading(doc, "1.1. Asosiy muammo va yechim", 2)
    _add_bullets(
        doc,
        [
            "Muammo: billing tizimida 12 tuman bo'yicha qarzdorlar ro'yxatini qo'lda "
            "eksport qilish, birlashtirish va xodimlarga yetkazish ko'p vaqt oladi.",
            "Yechim: Chrome CDP + Playwright orqali sayt bilan avtomatik ishlash, "
            "Excel fayllarni yig'ish, Обобщение.xlsx va Дашборд.xlsx yaratish.",
            "Qo'shimcha: Telegram bot orqali xodimlar hisobotlarni, qidiruv natijalarini "
            "va inspektor topshiriqlarini mobil qurilmadan oladi.",
        ],
    )

  # 2
    _add_heading(doc, "2. Loyihaning asosiy funksiyalari", 1)
    _add_numbered(
        doc,
        [
            "Billing tizimiga avtomatik kirish (login, ISigner D-KEY, EDS kalit tanlash).",
            "12 tuman bo'yicha «Список должников» Excel eksporti.",
            "Обобщение.xlsx — barcha tumanlar uchun yig'ma hisobot.",
            "Дашборд.xlsx — qisqacha tahliliy dashboard.",
            "Telegram bot: hisobotlarni yuborish, parol himoyasi, billing yangilash.",
            "Potrebitel qidiruv: yuridik va byt abonentlar (shartnoma, kod, lits. schet).",
            "Hisoblagich qidiruv: seriya raqam bo'yicha (tuman tanlash bilan).",
            "Inspektor rejasi: tuman → inspektor → svet o'chirish topshiriqlari Excel.",
            "Operatsiyalarni to'xtatish (Stop) — uzoq jarayonlarni bekor qilish.",
        ],
    )

  # 3
    _add_heading(doc, "3. Ishlatilgan texnologiyalar", 1)

    _add_heading(doc, "3.1. Dasturlash tillari va muhit", 2)
    _add_bullets(
        doc,
        [
            "Python 3.11+ — asosiy backend va avtomatizatsiya.",
            "TypeScript / React (sayt/ papkasi) — qo'shimcha veb-interfeys (ixtiyoriy).",
            "PowerShell — Windows muhitida ishga tushirish.",
        ],
    )

    _add_heading(doc, "3.2. Asosiy kutubxonalar", 2)
    _add_bullets(
        doc,
        [
            "Playwright — brauzer avtomatizatsiyasi (billing UI bilan ishlash).",
            "Chrome DevTools Protocol (CDP) — Chrome brauzeriga tashqi ulanish.",
            "python-telegram-bot 21+ — Telegram Bot API.",
            "OpenPyXL — Excel (.xlsx) o'qish va yozish.",
            "pywinauto — Windows ISigner (D-KEY) native dialog boshqaruvi.",
            "python-dotenv — muhit o'zgaruvchilari (.env).",
            "pytest — unit testlar.",
        ],
    )

    _add_heading(doc, "3.3. Tashqi tizimlar", 2)
    _add_bullets(
        doc,
        [
            "HET Billing — het.xdevs.uz (Angular Material, AG Grid, CDK overlay).",
            "Telegram Bot API — xabarlar, inline tugmalar, fayl yuborish.",
            "Google Chrome — CDP rejimida ishlaydigan brauzer.",
            "ISigner / D-KEY — elektron imzo (EЦП) autentifikatsiyasi.",
        ],
    )

  # 4
    _add_heading(doc, "4. Loyiha arxitekturasi va tuzilmasi", 1)
    doc.add_paragraph(
        "Loyiha modulli arxitekturaga ega. Har bir modul aniq vazifani bajaradi; "
        "kod src/app/ papkasida joylashgan."
    )

    _add_heading(doc, "4.1. Papka tuzilmasi", 2)
    _add_bullets(
        doc,
        [
            "het_bot.py — Telegram botni ishga tushirish nuqtasi.",
            "src/app/pipeline.py — to'liq konveyer (Chrome → login → export → Excel).",
            "src/app/telegram_bot.py — bot logikasi, menyular, callback handlerlar.",
            "src/app/browser/cdp.py — Chrome CDP ishga tushirish va ulanish.",
            "src/app/browser/het_auth.py — billing tizimiga kirish (login, EDS kalit).",
            "src/app/browser/isigner.py — D-KEY parol dialogi (Windows).",
            "src/app/billing/debtors_export.py — qarzdorlar ro'yxati eksporti.",
            "src/app/billing/consumer_search.py — abonent va hisoblagich qidiruv.",
            "src/app/billing/navigation.py — billing sahifalarida navigatsiya.",
            "src/app/billing/aggregate_workbook.py — Обобщение.xlsx yaratish.",
            "src/app/billing/dashboard_workbook.py — Дашборд.xlsx yaratish.",
            "src/app/billing/inspector_tasks.py — inspektor topshiriqlari.",
            "src/app/billing/cancellation.py — uzoq operatsiyalarni bekor qilish.",
            "data/exports/debtors/ — eksport natijalari va manifest.json.",
            "tests/ — avtomatlashtirilgan testlar.",
        ],
    )

    _add_heading(doc, "4.2. Kod yozish uslubi", 2)
    _add_bullets(
        doc,
        [
            "Type hints (mypy strict) — barcha funksiyalarda aniq tiplar.",
            "dataclass (frozen, slots) — ma'lumot modellari (District, ConsumerHit).",
            "Enum — qidiruv turi va abonent turi (LEGAL / HOUSEHOLD).",
            "Modullar bo'linishi — har bir fayl bitta mas'uliyat (SRP).",
            "asyncio.to_thread() — Playwright bloklovchi kodni bot event loopdan ajratish.",
            "threading.Event — foydalanuvchi Stop tugmasi orqali bekor qilish.",
            "Logging + print — operatsiya bosqichlari kuzatish uchun.",
            "pytest — kritik funksiyalar uchun unit testlar.",
        ],
    )

  # 5
    _add_heading(doc, "5. Billing saytidan ma'lumot olish mexanizmi", 1)
    doc.add_paragraph(
        "Billing tizimi REST API emas, veb-interfeys orqali ishlaydi. Shuning uchun "
        "loyiha brauzer avtomatizatsiyasidan foydalanadi — bu rasmiy API o'rniga "
        "foydalanuvchi harakatlarini dasturiy takrorlash usuli."
    )

    _add_heading(doc, "5.1. Chrome CDP ulanishi", 2)
    _add_numbered(
        doc,
        [
            "Chrome --remote-debugging-port=9222 bilan ishga tushiriladi.",
            "Playwright connect_over_cdp() orqali mavjud Chrome sessiyasiga ulanadi.",
            "Profil (.chrome-profile) saqlanadi — sessiya va cookie qayta ishlatiladi.",
        ],
    )

    _add_heading(doc, "5.2. Autentifikatsiya zanjiri", 2)
    _add_numbered(
        doc,
        [
            "het.xdevs.uz/sign-in sahifasiga kirish.",
            "Login va parol kiritish, «Войти» tugmasi.",
            "ISigner (D-KEY) native dialog — pywinauto orqali parol kiritish.",
            "«Выберите ключ» modali — EDS kalit ro'yxatidan oxirgi kalit tanlash.",
            "«Подтвердить» — billing asosiy sahifasiga (/home) o'tish.",
        ],
    )

    _add_heading(doc, "5.3. Qarzdorlar eksporti", 2)
    doc.add_paragraph(
        "Har bir tuman uchun: billingda tuman kodini almashtirish (input[name=code] "
        "orqali enterprise picker), «Список должников» sahifasiga navigatsiya, "
        "«Экспорт в Excel» tugmasi, Playwright download event orqali fayl saqlash."
    )
    _add_bullets(
        doc,
        [
            "12 tuman: UCHTEPA, BEKTEMIR, YUNUSOBOD, MIRZO ULUGBEK, MIROBOD, "
            "SHAYHONTOHUR, OLMAZOR, SERGELI, YAKKASAROY, YASHNOBOD, YANGI HAYOT, CHILONZOR.",
            "Har eksport manifest.json ga yoziladi — status, xato, fayl yo'li.",
            "summary.csv va latest.json — keyingi qadamlar uchun ko'rsatkich.",
        ],
    )

    _add_heading(doc, "5.4. Abonent va hisoblagich qidiruv", 2)
    doc.add_paragraph(
        "AG Grid jadvalida filtrlash: Playwright locatorlar orqali ustun filter inputiga "
        "qiymat yozish, Enter bosish, natija qatorini o'qish. Byt hisoblagich qidiruvida "
        "avval seriya raqamdan lits. schet aniqlanadi, keyin oborotnaya kartochka sahifasida "
        "qidiruv bajariladi. Footer panel (het-label) dan qo'shimcha ma'lumot olinadi."
    )

    _add_heading(doc, "5.5. UI elementlari bilan ishlash", 2)
    _add_bullets(
        doc,
        [
            "Angular Material: mat-dialog-container, mat-select, cdk-overlay-pane.",
            "Ant Design (ng-zorro): ant-select, ant-select-dropdown (login EDS kalit).",
            "AG Grid: .ag-header-cell, .ag-row, floating filter inputlar.",
            "JavaScript evaluate() — murakkab DOM holatlarini o'qish va bosish.",
        ],
    )

  # 6
    _add_heading(doc, "6. Ma'lumotlar oqimi (Data Flow)", 1)
    flow = (
        "HET Billing (veb) → Playwright/CDP → Excel fayllar (tumanlar) → "
        "manifest.json → Обобщение.xlsx + Дашборд.xlsx → Telegram bot → "
        "Foydalanuvchi (xodim / inspektor)"
    )
    p = doc.add_paragraph()
    run = p.add_run(flow)
    run.bold = True

    _add_heading(doc, "6.1. Konveyer bosqichlari", 2)
    _add_numbered(
        doc,
        [
            "Шаг 1: Chrome CDP ishga tushirish.",
            "Шаг 2: HET billing autentifikatsiya.",
            "Шаг 3: 12 tuman uchun qarzdorlar eksporti.",
            "Шаг 4: Обобщение.xlsx va Дашборд.xlsx yaratish.",
        ],
    )

  # 7
    _add_heading(doc, "7. Telegram bot funksiyalari", 1)

    _add_heading(doc, "7.1. Foydalanuvchi rollari", 2)
    _add_bullets(
        doc,
        [
            "Admin (hisobotlar) — parol talab qilinadi; Обобщение, Дашборд, yangilash.",
            "Inspektor — tuman tanlash, o'zini tanlash, svet o'chirish topshiriqlari Excel.",
        ],
    )

    _add_heading(doc, "7.2. Interfeys xususiyatlari", 2)
    _add_bullets(
        doc,
        [
            "Inline tugmalar (InlineKeyboardMarkup) — navigatsiya va tanlov.",
            "edit_message_text — yangi xabar o'rniga mavjud xabarni yangilash.",
            "Parol himoyasi — data/bot_password.txt yoki TELEGRAM_BOT_PASSWORD.",
            "Stop tugmasi — threading.Event orqali Playwright jarayonini bekor qilish.",
            "Fayl yuborish — InputFile orqali Excel hujjatlar.",
        ],
    )

  # 8
    _add_heading(doc, "8. Boshqa loyihalardan farqlari", 1)
    _add_bullets(
        doc,
        [
            "Billing API yo'q — to'liq brauzer avtomatizatsiyasi (CDP + Playwright); "
            "bu HET tizimining ochiq API bermaganligi sababli tanlangan yechim.",
            "12 tuman — bitta konveyerda barcha Toshkent tumalarini qamrab oladi.",
            "ISigner integratsiyasi — Windows D-KEY native dialog avtomatlashtirilgan.",
            "EDS kalit tanlash — elektron imzo kalitini avtomatik tanlash zanjiri.",
            "Ikki tur abonent — yuridik (LC) va byt (household) alohida navigatsiya.",
            "Inspektor workflow — Обобщение.xlsx dan inspektor bo'yicha qarzdorlar "
            "filtrlash va Telegram orqali topshiriq berish (boshqa oddiy botlarda yo'q).",
            "Operatsiya bekor qilish — uzoq eksport/qidiruv jarayonini Stop bilan to'xtatish.",
            "Strukturali eksport arxitekturasi — manifest.json, runs/, by-district/ "
            "tarix va audit uchun.",
            "Excel pipeline — eksport → yig'ma → dashboard zanjiri bir loyihada.",
            "Mobil-first — xodimlar kompyuterda billing ochmasdan Telegram orqali ishlaydi.",
        ],
    )

  # 9
    _add_heading(doc, "9. Xavfsizlik va maxfiylik", 1)
    _add_bullets(
        doc,
        [
            ".env faylida login, parol, D-KEY, Telegram token — gitga kiritilmaydi.",
            "bot_password.txt va data/exports/ .gitignore da.",
            "Telegram bot parol himoyasi — admin funksiyalari uchun.",
            "Chrome profil lokal — sessiya faqat ishchi kompyuterda.",
            "GitHub push uchun PAT (token) — parol o'rniga ishlatiladi.",
        ],
    )

  # 10
    _add_heading(doc, "10. Ishga tushirish", 1)
    _add_numbered(
        doc,
        [
            ".env.example dan .env yaratish va HET_LOGIN, HET_PASSWORD, HET_DKEY_PASSWORD, "
            "TELEGRAM_BOT_TOKEN to'ldirish.",
            "pip install -e .[dev] va playwright install chromium.",
            "python het_bot.py — Telegram botni ishga tushirish.",
            "Billing yangilash — botdagi «Yangilash» tugmasi yoki: het (pipeline CLI).",
        ],
    )

  # 11
    _add_heading(doc, "11. Testlash va sifat nazorati", 1)
    _add_bullets(
        doc,
        [
            "pytest — test_het_auth, test_telegram_bot, test_consumer_search, "
            "test_inspector_tasks, test_cancellation.",
            "ruff — kod uslubi va lint.",
            "mypy strict — tip tekshiruvi.",
            "data/debug/ — xato paytida skrinshotlar (avtomatik).",
        ],
    )

  # 12
    _add_heading(doc, "12. Rivojlanish rejasi (kelajak)", 1)
    _add_bullets(
        doc,
        [
            "EDS kalit tanlash barqarorligini yanada oshirish (turli UI versiyalari).",
            "Billing API chiqsa — Playwright o'rniga API ga o'tish imkoniyati.",
            "Ko'proq tuman / viloyat qo'llab-quvvatlash.",
            "Hisobotlar uchun PDF va grafik dashboard.",
            "Inspektor topshiriqlarini bajarilgan deb belgilash (feedback loop).",
            "Docker konteyner — Windows ISigner tashqarisida qismlarni izolyatsiya qilish.",
            "CI/CD — GitHub Actions orqali avtomatik testlar.",
        ],
    )

    doc.add_paragraph()
    footer = doc.add_paragraph()
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("— Hujjat avtomatik yaratilgan: HET Energo-savdo Bot loyihasi —").italic = True

    return doc


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc = build_document()
    doc.save(OUTPUT)
    print(f"Yaratildi: {OUTPUT}")


if __name__ == "__main__":
    main()
