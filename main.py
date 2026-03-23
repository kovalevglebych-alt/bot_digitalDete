# Recreate main.py
import asyncio
import json
import logging
import re
from typing import Optional

import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from config import get_bot_token, get_admin_ids, get_gemini_api_key
from database import (
    init_db, add_comprehensive_scenarios, get_scenario_categories,
    get_first_step_of_category, get_scenario_step, save_user_answer,
    get_user_stats, clear_user_answers, get_user_progress,
    ensure_user_exists, get_leaderboard,
    get_user_rank, grant_ai_access, revoke_ai_access,
    has_ai_access, list_ai_access_users
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = get_bot_token()
ADMIN_IDS = get_admin_ids()
GEMINI_API_KEY = get_gemini_api_key()

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

class Quiz(StatesGroup):
    select_scenario = State()
    step = State()
    main_menu = State()
    confirm_reset = State()
    admin_grant_ai = State()
    admin_revoke_ai = State()
    ai_chat = State()

# Храним подсказки для каждого пользователя
user_hints = {}

# =======================
# AI помощник (доступ по ID)
# =======================
GEMINI_MODEL = "gemini-3-flash-preview"
GEMINI_ENDPOINT = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)

DISALLOWED_PATTERN = re.compile(
    r"(оружи|взрыв|наркот|суицид|убийств|экстрем|террор|насил|child|minor|инцест)",
    re.IGNORECASE,
)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def _contains_disallowed_content(text: str) -> bool:
    return bool(DISALLOWED_PATTERN.search(text or ""))


async def _call_gemini_text(prompt_text: str, temperature: float = 0.6, max_tokens: int = 800) -> dict:
    headers = {"Content-Type": "application/json"}
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt_text}
                ]
            }
        ],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens
        }
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{GEMINI_ENDPOINT}?key={GEMINI_API_KEY}",
            headers=headers,
            json=payload,
            timeout=60
        ) as resp:
            text = await resp.text()
            if resp.status != 200:
                logger.error(f"Gemini error {resp.status}: {text}")
                return {"_error": f"HTTP {resp.status}", "_body": text}
            try:
                return json.loads(text)
            except Exception:
                logger.error(f"Gemini invalid JSON: {text[:500]}")
                return {"_error": "Invalid JSON", "_body": text}


async def _generate_ai_answer(prompt_text: str) -> Optional[str]:
    if not GEMINI_API_KEY:
        return None

    data = await _call_gemini_text(prompt_text, temperature=0.6, max_tokens=800)
    if data.get("_error"):
        return data
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        logger.error(f"Gemini unexpected response: {data}")
        return {"_error": "Bad response", "_body": json.dumps(data, ensure_ascii=False)}


# =======================
# Core logic
# =======================

def calculate_level_name(level):
    levels = {
        1: "🟢 Новичок", 2: "🟢 Ученик", 3: "🔵 Специалист",
        4: "🔵 Эксперт", 5: "🟣 Профессионал", 6: "🟣 Мастер",
        7: "🟠 Гуру", 8: "🟠 Легенда", 9: "🔴 Хакер", 10: "🔴 Неуязвимый"
    }
    return levels.get(level, "🟢 Новичок")


def calculate_progress_bar(completed, total, length=10):
    filled = int((completed / total) * length) if total > 0 else 0
    return "🟩" * filled + "⬜" * (length - filled)


def make_reply_keyboard(answers_dict):
    if not answers_dict:
        return None

    buttons = []
    for answer in answers_dict.values():
        button_text = answer["text"]
        buttons.append([types.KeyboardButton(text=button_text)])

    return types.ReplyKeyboardMarkup(
        keyboard=buttons,
        resize_keyboard=True,
        one_time_keyboard=True
    )


def make_main_menu_keyboard(user_id: Optional[int] = None):
    buttons = [
        [types.KeyboardButton(text="🎮 Начать сценарий"), types.KeyboardButton(text="📊 Моя статистика")],
        [types.KeyboardButton(text="🏆 Рейтинг игроков"), types.KeyboardButton(text="📈 Прогресс")],
        [types.KeyboardButton(text="🔄 Сбросить прогресс"), types.KeyboardButton(text="ℹ️ Помощь")]
    ]
    if user_id and has_ai_access(user_id):
        buttons.append([types.KeyboardButton(text="🤖 AI-помощник")])
    if user_id and is_admin(user_id):
        buttons.append([types.KeyboardButton(text="🔧 Админ-панель")])

    return types.ReplyKeyboardMarkup(
        keyboard=buttons,
        resize_keyboard=True
    )


def make_admin_menu_keyboard():
    buttons = [
        [types.KeyboardButton(text="✅ Выдать доступ к AI")],
        [types.KeyboardButton(text="🚫 Забрать доступ к AI")],
        [types.KeyboardButton(text="📋 Список AI-доступов")],
        [types.KeyboardButton(text="⬅️ В главное меню")]
    ]
    return types.ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)


def make_ai_chat_keyboard():
    return types.ReplyKeyboardMarkup(
        keyboard=[[types.KeyboardButton(text="⬅️ В главное меню")]],
        resize_keyboard=True
    )


async def send_hint(user_id, step_name, current_category):
    """Отправляет подсказку пользователю"""
    hints = {
        "start_phishing": "💡 *Подсказка:* Всегда проверяй отправителя перед любыми действиями. Официальные письма никогда не требуют срочных действий с кликами по ссылкам.",
        "phishing_deep_analysis": "💡 *Подсказка:* Фишинговые письма часто содержат опечатки, поддельные домены и проходят через множество стран.",
        "phishing_evidence_collection": "💡 *Подсказка:* Чем больше доказательств ты соберешь, тем проще будет защитить всю компанию.",
        "phishing_network_block": "💡 *Подсказка:* Блокировка на сетевом уровне защищает всех сотрудников сразу.",
        "phishing_logs_analysis": "💡 *Подсказка:* Анализ логов покажет, кто уже мог стать жертвой атаки.",
        "phishing_mass_account_lock": "💡 *Подсказка:* При массовой компрометации нужно действовать быстро - блокировать все скомпрометированные аккаунты.",
        "phishing_regulatory_protocol": "💡 *Подсказка:* Утечка персональных данных требует уведомления регуляторов по закону.",
        "phishing_2fa_implementation": "💡 *Подсказка:* Двухфакторная аутентификация - самая эффективная защита от утечки паролей.",

        "start_malware": "💡 *Подсказка:* При подозрении на заражение первым делом изолируй компьютер от сети.",
        "malware_physical_isolation": "💡 *Подсказка:* Шифровальщики работают быстро - нужно немедленно остановить распространение.",
        "malware_hard_shutdown": "💡 *Подсказка:* Резкое выключение может сохранить еще не зашифрованные файлы.",
        "malware_backup_restore": "💡 *Подсказка:* Регулярные бэкапы - спасение при ransomware-атаках.",
        "malware_edr_implementation": "💡 *Подсказка:* Системы EDR обнаруживают аномальное поведение в реальном времени.",
        "malware_soc_creation": "💡 *Подсказка:* SOC (Security Operations Center) - командный центр кибербезопасности.",
    }

    if step_name in hints:
        try:
            await bot.send_message(
                user_id,
                f"💡 *ПОДСКАЗКА [{current_category}]:*\n\n{hints[step_name]}",
                parse_mode="Markdown"
            )
        except Exception:
            pass


def _build_ai_assistant_prompt(user_text: str) -> str:
    return (
        "Ты AI-помощник по кибербезопасности. Отвечай кратко, ясно и практично. "
        "Разрешены только оборонительные, учебные и легальные советы. "
        "Запрещено давать инструкции для взлома, обхода защиты, вредоносных действий. "
        "Если запрос опасный или незаконный — вежливо откажись и предложи безопасную альтернативу.\n\n"
        f"Вопрос пользователя: {user_text}"
    )


@dp.message(Command("start"))
async def start_command(message: types.Message, state: FSMContext):
    await state.clear()
    ensure_user_exists(message.from_user.id, message.from_user.username)

    user_stats = get_user_stats(message.from_user.id)
    level_name = calculate_level_name(user_stats['level'])

    welcome_text = (
        f"🔐 *КИБЕРДЕТЕКТИВ*\n\n"
        f"Привет, {message.from_user.first_name}! 👋\n\n"
        f"*Твой статус:* {level_name}\n"
        f"*Баллы:* {user_stats['score']} | *Опыт:* {user_stats['total_answers']} ответов\n\n"
        "🎯 *Возможности:*\n"
        "• Реалистичные сценарии по ИБ\n"
        "• Автоподсказки во время прохождения\n"
        "• Рейтинг и прогресс\n"
        "• Новые ветки и концовки\n\n"
        "💡 *Совет:* Начни с 🎣 Фишинга для базовых знаний."
    )

    await message.answer(welcome_text, parse_mode="Markdown", reply_markup=make_main_menu_keyboard(message.from_user.id))
    await state.set_state(Quiz.main_menu)


@dp.message(Command("stats"))
async def stats_command(message: types.Message):
    user_stats = get_user_stats(message.from_user.id)
    level_name = calculate_level_name(user_stats['level'])
    rank, total_users = get_user_rank(message.from_user.id)

    stats_text = (
        f"📊 *ТВОЯ СТАТИСТИКА*\n\n"
        f"• Уровень: {level_name}\n"
        f"• Баллы: {user_stats['score']}\n"
        f"• Место в рейтинге: #{rank} из {total_users}\n"
        f"• Ответов: {user_stats['total_answers']}\n"
        f"• Правильно: {user_stats['total_correct_answers']}\n"
        f"• Ошибок: {user_stats['total_mistakes']}\n"
        f"• Точность: {user_stats['accuracy_rate']}%\n\n"
    )

    if user_stats['accuracy_rate'] > 90:
        stats_text += "🎯 *Отличная точность! Продолжай в том же духе!*\n"
    elif user_stats['accuracy_rate'] > 70:
        stats_text += "✅ *Хороший результат! Есть куда расти.*\n"
    else:
        stats_text += "💡 *Учись на ошибках - это ключ к успеху!*\n"

    await message.answer(stats_text, parse_mode="Markdown")


@dp.message(Command("help"))
async def help_command(message: types.Message):
    help_text = (
        "🆘 *ПОМОЩЬ И КОМАНДЫ*\n\n"
        "*/start* - Главное меню\n"
        "*/stats* - Твоя статистика\n"
        "*/rating* - Рейтинг игроков\n"
        "*/reset* - Сбросить прогресс\n\n"
        "🎮 *Как играть:*\n"
        "1. Выбери сценарий из списка\n"
        "2. Читай ситуацию внимательно\n"
        "3. Выбирай вариант действий\n"
        "4. Получай подсказки каждую минуту\n"
        "5. Ошибки снижают баллы, но не прерывают игру\n"
        "6. Итог подводится в конце сценария\n\n"
        "⚡ *Особенности:*\n"
        "• Многошаговые сценарии\n"
        "• Автоподсказки для обучения\n"
        "• Реалистичные ситуации из мира ИБ\n"
        "• Прогресс сохраняется автоматически\n"
    )
    await message.answer(help_text, parse_mode="Markdown")


@dp.message(Command("rating"))
async def rating_command(message: types.Message):
    leaderboard = get_leaderboard(10)
    user_rank, total_users = get_user_rank(message.from_user.id)
    user_stats = get_user_stats(message.from_user.id)

    rating_text = "🏆 *ТОП-10 ИГРОКОВ*\n\n"

    for i, player in enumerate(leaderboard, 1):
        medal = "🏅" if i <= 3 else f"{i}."
        rating_text += f"{medal} *{player['username']}* - {player['score']} баллов (Ур. {player['level']})\n"

    rating_text += f"\n📊 *Твоя позиция:* #{user_rank} из {total_users}\n"
    rating_text += f"🎯 *Твои баллы:* {user_stats['score']}\n"

    if user_rank <= 3:
        rating_text += "\n👑 *Ты в тройке лидеров! Супер!*\n"
    elif user_rank <= 10:
        rating_text += "\n🔥 *Ты в топ-10! Отличная работа!*\n"
    elif user_rank <= 50:
        rating_text += "\n⚡ *Хорошая позиция! Продолжай!*\n"

    await message.answer(rating_text, parse_mode="Markdown")


@dp.message(Command("reset"))
async def reset_command(message: types.Message, state: FSMContext):
    confirm_keyboard = types.ReplyKeyboardMarkup(
        keyboard=[
            [types.KeyboardButton(text="⚠️ ДА, сбросить всё")],
            [types.KeyboardButton(text="❌ Отмена")]
        ],
        resize_keyboard=True
    )

    user_stats = get_user_stats(message.from_user.id)

    await message.answer(
        f"⚠️ *ВНИМАНИЕ: СБРОС ПРОГРЕССА*\n\n"
        f"Ты собираешься удалить:\n"
        f"• {user_stats['score']} баллов\n"
        f"• {user_stats['total_answers']} ответов\n"
        f"• Весь прогресс по сценариям\n"
        f"• Позицию в рейтинге\n\n"
        f"*Это действие необратимо!*\n"
        f"Точно продолжаем?",
        parse_mode="Markdown",
        reply_markup=confirm_keyboard
    )
    await state.set_state(Quiz.confirm_reset)


@dp.message(Quiz.main_menu, F.text == "🎮 Начать сценарий")
async def select_scenario_menu(message: types.Message, state: FSMContext):
    categories = get_scenario_categories()
    if not categories:
        await message.answer("⏳ Сценарии загружаются...")
        return

    progress = get_user_progress(message.from_user.id)

    category_buttons = []
    for category in categories:
        cat_progress = progress.get(category, {"completed": 0, "total": 0})
        completed = cat_progress["completed"]
        total = cat_progress["total"]

        if completed >= total and total > 0:
            status = "✅"
        elif completed > 0:
            status = "🟡"
        else:
            status = "⚪"

        button_text = f"{status} {category}"
        category_buttons.append([types.KeyboardButton(text=button_text)])

    category_buttons.append([types.KeyboardButton(text="⬅️ Назад")])

    keyboard = types.ReplyKeyboardMarkup(
        keyboard=category_buttons,
        resize_keyboard=True
    )

    await message.answer(
        "🎯 *ВЫБЕРИ КАТЕГОРИЮ СЦЕНАРИЯ:*\n\n"
        "✅ - завершено\n"
        "🟡 - в процессе\n"
        "⚪ - не начато\n\n"
        "*Доступные категории зависят от базы*",
        parse_mode="Markdown",
        reply_markup=keyboard
    )
    await state.set_state(Quiz.select_scenario)


@dp.message(Quiz.main_menu, F.text == "📊 Моя статистика")
async def statistics_menu(message: types.Message):
    await stats_command(message)


@dp.message(Quiz.main_menu, F.text == "📈 Прогресс")
async def progress_menu(message: types.Message):
    user_stats = get_user_stats(message.from_user.id)
    progress_text = "📈 *ТВОЙ ПРОГРЕСС*\n\n"

    categories_progress = get_user_progress(message.from_user.id)
    for category, cat_progress in categories_progress.items():
        completed = cat_progress["completed"]
        total = cat_progress["total"]
        progress_bar = calculate_progress_bar(completed, total)
        percentage = (completed / total * 100) if total > 0 else 0
        progress_text += f"• {category}: {completed}/{total} {progress_bar} {percentage:.0f}%\n"

    progress_text += f"\n💡 *Совет:* Попробуй пройти разные сценарии для максимального прогресса!"

    await message.answer(progress_text, parse_mode="Markdown")


@dp.message(Quiz.main_menu, F.text == "🏆 Рейтинг игроков")
async def rating_menu(message: types.Message):
    await rating_command(message)


@dp.message(Quiz.main_menu, F.text == "🔄 Сбросить прогресс")
async def reset_progress_menu(message: types.Message, state: FSMContext):
    await reset_command(message, state)


@dp.message(Quiz.main_menu, F.text == "ℹ️ Помощь")
async def help_menu(message: types.Message):
    await help_command(message)

@dp.message(F.text == "⬅️ В главное меню")
async def back_to_main_menu(message: types.Message, state: FSMContext):
    await message.answer("Главное меню:", reply_markup=make_main_menu_keyboard(message.from_user.id))
    await state.set_state(Quiz.main_menu)

@dp.message(Quiz.main_menu, F.text == "🤖 AI-помощник")
async def ai_assistant_entry(message: types.Message, state: FSMContext):
    if not has_ai_access(message.from_user.id):
        await message.answer("⛔ У тебя нет доступа к AI-помощнику.")
        return
    if not GEMINI_API_KEY:
        await message.answer("⚠️ AI временно недоступен. Ключ API не настроен.")
        return
    await message.answer(
        "🤖 *AI-помощник* готов.\n"
        "Задай вопрос про кибербезопасность, защиту аккаунтов, фишинг и т.д.\n"
        "Чтобы выйти, нажми «⬅️ В главное меню».",
        parse_mode="Markdown",
        reply_markup=make_ai_chat_keyboard()
    )
    await state.set_state(Quiz.ai_chat)


@dp.message(Quiz.main_menu, F.text == "🔧 Админ-панель")
async def admin_menu(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ У тебя нет прав для доступа к админ-панели.")
        return
    await message.answer("🔧 *Админ-панель*", parse_mode="Markdown", reply_markup=make_admin_menu_keyboard())
    await state.set_state(Quiz.main_menu)


@dp.message(F.text == "✅ Выдать доступ к AI")
async def admin_ai_grant_entry(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ У тебя нет прав для этой команды.")
        return
    await message.answer(
        "Отправь ID пользователя, которому выдать доступ к AI-помощнику.",
        reply_markup=types.ReplyKeyboardMarkup(
            keyboard=[[types.KeyboardButton(text="⬅️ В главное меню")]],
            resize_keyboard=True
        )
    )
    await state.set_state(Quiz.admin_grant_ai)


@dp.message(Quiz.admin_grant_ai)
async def admin_ai_grant(message: types.Message, state: FSMContext):
    if message.text == "⬅️ В главное меню":
        await message.answer("Главное меню:", reply_markup=make_main_menu_keyboard(message.from_user.id))
        await state.set_state(Quiz.main_menu)
        return
    if not is_admin(message.from_user.id):
        await message.answer("⛔ У тебя нет прав для этой команды.")
        await state.set_state(Quiz.main_menu)
        return
    try:
        target_id = int(message.text.strip())
    except ValueError:
        await message.answer("Нужен числовой ID пользователя.")
        return
    grant_ai_access(target_id, message.from_user.id)
    await message.answer(f"✅ Доступ к AI-помощнику выдан: {target_id}")
    await state.set_state(Quiz.main_menu)


@dp.message(F.text == "🚫 Забрать доступ к AI")
async def admin_ai_revoke_entry(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ У тебя нет прав для этой команды.")
        return
    await message.answer(
        "Отправь ID пользователя, у которого нужно забрать доступ.",
        reply_markup=types.ReplyKeyboardMarkup(
            keyboard=[[types.KeyboardButton(text="⬅️ В главное меню")]],
            resize_keyboard=True
        )
    )
    await state.set_state(Quiz.admin_revoke_ai)


@dp.message(Quiz.admin_revoke_ai)
async def admin_ai_revoke(message: types.Message, state: FSMContext):
    if message.text == "⬅️ В главное меню":
        await message.answer("Главное меню:", reply_markup=make_main_menu_keyboard(message.from_user.id))
        await state.set_state(Quiz.main_menu)
        return
    if not is_admin(message.from_user.id):
        await message.answer("⛔ У тебя нет прав для этой команды.")
        await state.set_state(Quiz.main_menu)
        return
    try:
        target_id = int(message.text.strip())
    except ValueError:
        await message.answer("Нужен числовой ID пользователя.")
        return
    revoke_ai_access(target_id)
    await message.answer(f"✅ Доступ к AI-помощнику отозван: {target_id}")
    await state.set_state(Quiz.main_menu)


@dp.message(F.text == "📋 Список AI-доступов")
async def admin_ai_list(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ У тебя нет прав для этой команды.")
        return
    ids = list_ai_access_users()
    if not ids:
        await message.answer("Список пуст.")
        return
    text = "📋 *Пользователи с доступом к AI:*\n\n" + "\n".join(str(i) for i in ids)
    await message.answer(text, parse_mode="Markdown")


@dp.message(Quiz.ai_chat)
async def ai_chat_handler(message: types.Message, state: FSMContext):
    if message.text == "⬅️ В главное меню":
        await message.answer("Главное меню:", reply_markup=make_main_menu_keyboard(message.from_user.id))
        await state.set_state(Quiz.main_menu)
        return
    if not has_ai_access(message.from_user.id):
        await message.answer("⛔ У тебя нет доступа к AI-помощнику.")
        await state.set_state(Quiz.main_menu)
        return
    if _contains_disallowed_content(message.text):
        await message.answer("⚠️ Не могу помочь с этим. Могу рассказать о защите и безопасных практиках.")
        return
    prompt = _build_ai_assistant_prompt(message.text.strip())
    await message.answer("⏳ Думаю...")
    result = await _generate_ai_answer(prompt)
    if not result:
        await message.answer("⚠️ AI временно недоступен. Попробуй позже.")
        return
    if isinstance(result, dict) and result.get("_error"):
        short_body = (result.get("_body") or "")[:700]
        await message.answer(f"⚠️ Ошибка AI: {result.get('_error')}\n\n{short_body}")
        return
    await message.answer(result, reply_markup=make_ai_chat_keyboard())


@dp.message(Quiz.confirm_reset, F.text == "⚠️ ДА, сбросить всё")
async def confirm_reset(message: types.Message, state: FSMContext):
    clear_user_answers(message.from_user.id)
    await message.answer(
        "🔄 *ВЕСЬ ПРОГРЕСС СБРОШЕН!*\n\n"
        "Начинаем с чистого листа!\n"
        "Твой уровень: 🟢 Новичок\n"
        "Баллы: 0\n\n"
        "Удачи в новом пути!",
        parse_mode="Markdown",
        reply_markup=make_main_menu_keyboard(message.from_user.id)
    )
    await state.set_state(Quiz.main_menu)


@dp.message(Quiz.confirm_reset, F.text == "❌ Отмена")
async def cancel_reset(message: types.Message, state: FSMContext):
    await message.answer(
        "✅ Сброс отменен. Прогресс сохранен.",
        reply_markup=make_main_menu_keyboard(message.from_user.id)
    )
    await state.set_state(Quiz.main_menu)


@dp.message(Quiz.select_scenario)
async def select_scenario_handler(message: types.Message, state: FSMContext):
    if message.text == "⬅️ Назад":
        await message.answer("Главное меню:", reply_markup=make_main_menu_keyboard(message.from_user.id))
        await state.set_state(Quiz.main_menu)
        return

    raw_text = message.text
    category = None

    available_categories = get_scenario_categories()
    for cat in available_categories:
        if cat in raw_text:
            category = cat
            break

    if not category:
        await message.answer("❌ Выбери категорию из списка")
        return

    await start_scenario(message, state, category)


@dp.message(Quiz.step)
async def handle_answer(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    data = await state.get_data()
    step_name = data.get("step_name")
    answers = data.get("step_answers", {})
    current_category = data.get("current_category", "Неизвестно")
    errors = data.get("errors", 0)
    total_points = data.get("total_points", 0)

    # Останавливаем предыдущую подсказку
    if user_id in user_hints:
        user_hints[user_id]["task"].cancel()
        del user_hints[user_id]

    if not step_name or not answers:
        await message.answer("🔄 Начинаем заново!", reply_markup=make_main_menu_keyboard(message.from_user.id))
        await state.set_state(Quiz.main_menu)
        return

    chosen_id = None
    user_clean_text = message.text

    for ans_id, answer_data in answers.items():
        answer_clean_text = answer_data["text"]
        if answer_clean_text == user_clean_text:
            chosen_id = ans_id
            break

    if not chosen_id:
        await message.answer("❌ Выбери вариант из предложенных")
        return

    chosen_answer = answers[chosen_id]
    next_step = chosen_answer["next_step"]
    points = chosen_answer["points"]

    # Сохраняем ответ
    save_user_answer(user_id, step_name, chosen_answer["text"], points)

    # Считаем ошибки и баллы
    if points < 0:
        errors += 1
    total_points += points

    await state.update_data(errors=errors, total_points=total_points)

    intro, question, next_answers, feedback, difficulty = get_scenario_step(next_step)

    if next_answers:
        message_text = f"**{current_category}**\n\n"
        if intro and intro.strip():
            message_text += f"{intro}\n\n"
        message_text += f"*{question}*"

        # Запускаем подсказку через минуту
        hint_task = asyncio.create_task(
            send_delayed_hint(user_id, next_step, current_category)
        )
        user_hints[user_id] = {"task": hint_task, "step": next_step}

        keyboard = make_reply_keyboard(next_answers)

        if keyboard:
            await message.answer(message_text, parse_mode="Markdown", reply_markup=keyboard)
        else:
            await message.answer(message_text, parse_mode="Markdown")

        await state.update_data(
            step_name=next_step,
            step_answers=next_answers,
            errors=errors,
            total_points=total_points
        )
    else:
        # Конец сценария - показываем итоги
        user_stats = get_user_stats(user_id)
        level_name = calculate_level_name(user_stats['level'])

        # Останавливаем подсказку
        if user_id in user_hints:
            user_hints[user_id]["task"].cancel()
            del user_hints[user_id]

        final_text = f"**{current_category}** 🎉 *СЦЕНАРИЙ ЗАВЕРШЕН!*\n\n"

        if intro and intro.strip():
            final_text += f"{intro}\n\n"

        final_text += f"*{question}*\n\n"

        if feedback and feedback.strip():
            final_text += f"💡 *Анализ:* {feedback}\n\n"

        # Итоговая статистика
        accuracy = 100 - (errors * 12.5) if errors > 0 else 100
        final_text += (
            f"📊 *ИТОГОВАЯ СТАТИСТИКА:*\n"
            f"• Получено баллов: {total_points}\n"
            f"• Допущено ошибок: {errors}\n"
            f"• Точность прохождения: {accuracy:.0f}%\n"
            f"• Общий счет: {user_stats['score']}\n"
            f"• Уровень: {level_name}\n\n"
        )

        if errors == 0:
            final_text += "🏆 *ИДЕАЛЬНОЕ ПРОХОЖДЕНИЕ!* Ты эксперт кибербезопасности!\n\n"
        elif errors <= 2:
            final_text += "✅ *ОТЛИЧНЫЙ РЕЗУЛЬТАТ!* Минимум ошибок!\n\n"
        elif errors <= 4:
            final_text += "⚠️ *ХОРОШО!* Учись на ошибках для лучшего результата!\n\n"
        else:
            final_text += "💡 *ЕСТЬ КУДА РАСТИ!* Повтори сценарий для улучшения навыков!\n\n"

        final_text += "Выбери следующее действие:"

        await message.answer(final_text, parse_mode="Markdown", reply_markup=make_main_menu_keyboard(message.from_user.id))
        await state.set_state(Quiz.main_menu)


async def send_delayed_hint(user_id, step_name, current_category):
    """Отправляет подсказку через минуту"""
    await asyncio.sleep(60)  # Ждем 1 минуту
    await send_hint(user_id, step_name, current_category)


async def start_scenario(message: types.Message, state: FSMContext, category: str):
    user_id = message.from_user.id

    # Останавливаем предыдущую подсказку если была
    if user_id in user_hints:
        user_hints[user_id]["task"].cancel()
        del user_hints[user_id]

    first_step = get_first_step_of_category(category)
    if not first_step:
        await message.answer("⚠️ Сценарий временно недоступен", reply_markup=make_main_menu_keyboard(message.from_user.id))
        await state.set_state(Quiz.main_menu)
        return

    intro, question, answers, _, difficulty = get_scenario_step(first_step)

    difficulty_stars = "⭐" * difficulty

    start_text = f"🔍 *НАЧИНАЕМ: {category}* {difficulty_stars}\n\n"
    if intro and intro.strip():
        start_text += f"{intro}\n\n"
    start_text += f"*{question}*\n\n"
    start_text += "💡 *Автоподсказка появится через 1 минуту*\n"
    start_text += "⚠️ *Ошибки снижают баллы, но не прерывают сценарий*"

    keyboard = make_reply_keyboard(answers)

    if keyboard:
        await message.answer(start_text, parse_mode="Markdown", reply_markup=keyboard)
    else:
        await message.answer(start_text, parse_mode="Markdown")

    # Запускаем подсказку через минуту
    hint_task = asyncio.create_task(
        send_delayed_hint(user_id, first_step, category)
    )
    user_hints[user_id] = {"task": hint_task, "step": first_step}

    await state.set_state(Quiz.step)
    await state.update_data(
        step_name=first_step,
        step_answers=answers,
        current_category=category,
        errors=0,
        total_points=0
    )


@dp.message()
async def handle_other_messages(message: types.Message, state: FSMContext):
    text = message.text.lower()

    if text in ["привет", "hello", "hi", "старт", "меню"]:
        await start_command(message, state)
    elif text in ["статистика", "стата", "stats"]:
        await stats_command(message)
    elif text in ["рейтинг", "топ", "лидеры"]:
        await rating_command(message)
    elif text in ["помощь", "help", "команды"]:
        await help_command(message)
    else:
        current_state = await state.get_state()
        if current_state == Quiz.main_menu:
            await message.answer(
                "🤖 Используй кнопки меню для навигации",
                reply_markup=make_main_menu_keyboard(message.from_user.id)
            )
        else:
            await message.answer(
                "🔄 Используй /start для возврата в меню",
                reply_markup=make_main_menu_keyboard(message.from_user.id)
            )
            await state.set_state(Quiz.main_menu)


async def main():
    print("🚀 ЗАПУСК КИБЕРДЕТЕКТИВ")
    print("=" * 50)
    print("🔧 Инициализация базы данных...")
    init_db()
    add_comprehensive_scenarios()
    print("✅ База данных готова")
    print("🤖 Бот запускается...")
    print("=" * 50)

    try:
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Ошибка: {e}")
    finally:
        # Отменяем все подсказки при выходе
        for user_data in user_hints.values():
            user_data["task"].cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())

