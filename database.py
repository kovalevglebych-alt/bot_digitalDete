import sqlite3
import json
import logging
from random import shuffle
import random
from datetime import datetime

DB_NAME = "detective.db"
logger = logging.getLogger(__name__)

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            score INTEGER DEFAULT 0,
            level INTEGER DEFAULT 1,
            total_mistakes INTEGER DEFAULT 0,
            total_answers INTEGER DEFAULT 0,
            total_correct_answers INTEGER DEFAULT 0,
            is_blocked INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS scenario (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            step_name TEXT UNIQUE NOT NULL,
            intro TEXT DEFAULT '',
            question TEXT NOT NULL,
            answers TEXT NOT NULL,
            feedback TEXT DEFAULT '',
            difficulty INTEGER DEFAULT 1
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            step_name TEXT NOT NULL,
            chosen TEXT NOT NULL,
            points INTEGER DEFAULT 0,
            is_correct BOOLEAN DEFAULT FALSE,
            answered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS global_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            total_users INTEGER DEFAULT 0,
            total_answers INTEGER DEFAULT 0,
            total_correct_answers INTEGER DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ai_access (
            user_id INTEGER PRIMARY KEY,
            granted_by INTEGER,
            granted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('INSERT OR IGNORE INTO global_stats (id) VALUES (1)')
    _ensure_user_columns(cursor)
    conn.commit()
    conn.close()

def _ensure_user_columns(cursor: sqlite3.Cursor) -> None:
    cursor.execute("PRAGMA table_info(users)")
    columns = {row[1] for row in cursor.fetchall()}
    if "is_blocked" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN is_blocked INTEGER DEFAULT 0")

def ensure_user_exists(user_id, username=None):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
        (user_id, username or f"User_{user_id}")
    )
    cursor.execute(
        "UPDATE users SET last_active = CURRENT_TIMESTAMP, username = COALESCE(?, username) WHERE user_id = ?",
        (username, user_id)
    )
    conn.commit()
    conn.close()

def is_user_blocked(user_id: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT is_blocked FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return bool(row and row[0])

def set_user_blocked(user_id: int, blocked: bool) -> None:
    ensure_user_exists(user_id)
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE users SET is_blocked = ? WHERE user_id = ?",
        (1 if blocked else 0, user_id)
    )
    conn.commit()
    conn.close()

def get_all_user_ids() -> list[int]:
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users")
    rows = cursor.fetchall()
    conn.close()
    return [r[0] for r in rows]

def grant_ai_access(user_id: int, admin_id: int) -> None:
    ensure_user_exists(user_id)
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO ai_access (user_id, granted_by) VALUES (?, ?)",
        (user_id, admin_id)
    )
    conn.commit()
    conn.close()

def revoke_ai_access(user_id: int) -> None:
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM ai_access WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def has_ai_access(user_id: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM ai_access WHERE user_id = ? LIMIT 1", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return bool(row)

def list_ai_access_users() -> list[int]:
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM ai_access ORDER BY granted_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [r[0] for r in rows]

def update_global_stats(correct_answer=False):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE global_stats 
        SET total_answers = total_answers + 1,
            total_correct_answers = total_correct_answers + ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = 1
    ''', (1 if correct_answer else 0,))

    cursor.execute('SELECT COUNT(*) FROM users')
    total_users = cursor.fetchone()[0]
    cursor.execute('UPDATE global_stats SET total_users = ? WHERE id = 1', (total_users,))
    conn.commit()
    conn.close()

def get_global_stats():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM global_stats WHERE id = 1')
    row = cursor.fetchone()

    cursor.execute('SELECT AVG(level) FROM users WHERE score > 0')
    avg_level = cursor.fetchone()[0] or 1.0

    cursor.execute('SELECT AVG(score) FROM users WHERE score > 0')
    avg_score = cursor.fetchone()[0] or 0

    cursor.execute('SELECT COUNT(*) FROM users WHERE is_blocked = 1')
    blocked = cursor.fetchone()[0]

    conn.close()

    if row:
        return {
            'total_users': row[1],
            'total_answers': row[2],
            'total_correct_answers': row[3],
            'accuracy_rate': round((row[3] / row[2] * 100) if row[2] > 0 else 0, 1),
            'average_level': round(avg_level, 1),
            'average_score': round(avg_score, 1),
            'blocked_users': blocked
        }
    return None

def add_comprehensive_scenarios():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # ========== 🎣 ФИШИНГ - ПОЛНАЯ ЦЕПОЧКА 8 ШАГОВ ==========
    scenarios = [
        {
            "category": "🎣 Фишинг",
            "step_name": "start_phishing",
            "intro": "📧 *Понедельник, 9:15. Офис крупной IT-компании.* Ты проверяешь корпоративную почту после выходных. Среди писем выделяется сообщение от 'IT Security Department' с темой: '🚨 КРИТИЧЕСКОЕ ОБНОВЛЕНИЕ БЕЗОПАСНОСТИ: Требуется немедленная верификация учетной записи!'",
            "question": "Письмо выглядит официально, но что-то настораживает. Что сделаешь первым делом?",
            "answers": {
                "1": {"text": "Внимательно изучить адрес отправителя и заголовки", "next_step": "phishing_deep_analysis", "points": 12},
                "2": {"text": "Нажать 'Проверить учетную запись' - время ограничено!", "next_step": "phishing_deep_analysis", "points": -15}
            },
            "feedback": "",
            "difficulty": 2
        },
        {
            "category": "🎣 Фишинг",
            "step_name": "phishing_deep_analysis",
            "intro": "🔍 Ты открываешь полные заголовки письма. Обнаруживаешь: отправитель `security@microsoft-security-alert.com` (поддельный домен), письмо прошло через серверы в Нигерии. SPF/DKIM проверки провалены!",
            "question": "Это явно фишинг! Ты понимаешь - атака целевая. Какие следующие шаги?",
            "answers": {
                "1": {"text": "Собрать все доказательства для отчета в ИБ", "next_step": "phishing_evidence_collection", "points": 14},
                "2": {"text": "Просто удалить письмо и забыть", "next_step": "phishing_evidence_collection", "points": -10}
            },
            "feedback": "",
            "difficulty": 3
        },
        {
            "category": "🎣 Фишинг",
            "step_name": "phishing_evidence_collection",
            "intro": "📊 Ты создаешь детальный отчет: делаешь скриншоты, сохраняешь исходный код письма, извлекаешь все IP-адреса. Обнаруживаешь интересное: письмо содержит скрытый пиксель-трекер!",
            "question": "Ты собрал убедительные доказательства. Теперь нужно защитить всю компанию. Выбери приоритетное направление:",
            "answers": {
                "1": {"text": "Передать данные в ИБ для блокировки на уровне сети", "next_step": "phishing_network_block", "points": 16},
                "2": {"text": "Просто предупредить коллег по чату", "next_step": "phishing_network_block", "points": -8}
            },
            "feedback": "",
            "difficulty": 3
        },
        {
            "category": "🎣 Фишинг",
            "step_name": "phishing_network_block",
            "intro": "🌐 Ты передаешь данные команде безопасности. Они мгновенно блокируют домен на корпоративном firewall. Анализ показывает: фишинговый сайт активен всего 6 часов, но уже получил 142 посещения из вашей сети!",
            "question": "142 посещения означают потенциальные жертвы! Команда ИБ собирается на экстренное совещание. Твоя роль?",
            "answers": {
                "1": {"text": "Возглавить проверку логов доступа к сайту", "next_step": "phishing_logs_analysis", "points": 18},
                "2": {"text": "Ждать указаний от руководства", "next_step": "phishing_logs_analysis", "points": -12}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🎣 Фишинг",
            "step_name": "phishing_logs_analysis",
            "intro": "🔎 Вместе с ИБ анализируете прокси-логи. Шокирующая находка: 8 сотрудников ввели свои учетные данные на фишинговом сайте! Среди них - 2 менеджера с доступом к финансовым системам!",
            "question": "Обнаружена МАССОВАЯ компрометация! Действия по протоколу кризисного реагирования:",
            "answers": {
                "1": {"text": "НЕМЕДЛЕННАЯ блокировка ВСЕХ скомпрометированных учетных записей", "next_step": "phishing_mass_account_lock", "points": 20},
                "2": {"text": "Дать время сотрудникам самим сменить пароли", "next_step": "phishing_mass_account_lock", "points": -18}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🎣 Фишинг",
            "step_name": "phishing_mass_account_lock",
            "intro": "🔒 Все 8 учетных записей заблокированы в течение 7 минут. Начинается аудит активности: злоумышленники успели получить доступ к CRM системе, скачали базу клиентов!",
            "question": "Обнаружена УТЕЧКА КОНФИДЕНЦИАЛЬНЫХ ДАННЫХ КЛИЕНТОВ! По закону необходимо действовать в течение 24 часов. План действий:",
            "answers": {
                "1": {"text": "Активировать протокол уведомления регуляторов и клиентов", "next_step": "phishing_regulatory_protocol", "points": 19},
                "2": {"text": "Скрыть факт утечки чтобы избежать репутационных потерь", "next_step": "phishing_regulatory_protocol", "points": -30}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🎣 Фишинг",
            "step_name": "phishing_regulatory_protocol",
            "intro": "🏛️ Подключаются юристы, готовятся уведомления. PR-отдел разрабатывает стратегию коммуникации с клиентами. Техническая команда восстанавливает системы из резервных копий.",
            "question": "Через 4 часа ситуация стабилизирована. Руководство поручает тебе разработать СИСТЕМНЫЕ меры чтобы подобное никогда не повторилось. Твой план:",
            "answers": {
                "1": {"text": "Внедрить обязательную двухфакторную аутентификацию везде", "next_step": "phishing_2fa_implementation", "points": 22},
                "2": {"text": "Просто усилить фильтрацию почты", "next_step": "phishing_2fa_implementation", "points": -15}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🎣 Фишинг",
            "step_name": "phishing_2fa_implementation",
            "intro": "📱 Внедряется обязательная 2FA для всех сотрудников. Через месяц статистика поражает: фишинговые атаки обнаруживаются на 95% чаще, успешных компрометаций - НОЛЬ!",
            "question": "Твоя система защиты от фишинга успешно внедрена и работает!",
            "answers": {},
            "feedback": "🏆 ОТЛИЧНАЯ РАБОТА! Ты прошел полный цикл защиты от фишинга: от обнаружения до внедрения системных мер! Компания теперь защищена от подобных атак.",
            "difficulty": 5
        },

        # ========== 🦠 ВРЕДОНОСНОЕ ПО - ПОЛНАЯ ЦЕПОЧКА 8 ШАГОВ ==========
        {
            "category": "🦠 Вредоносное ПО",
            "step_name": "start_malware",
            "intro": "💻 *Пятница, 16:47. Конец рабочей недели.* Ты заканчиваешь отчет когда компьютер внезапно начинает дико тормозить. Курсор двигается с задержкой. Антивирус исчезает из трея. На экране появляется окно: 'Windows Defender обнаружил критическую угрозу.'",
            "question": "Это классический признак 'scareware' - ложного антивируса! Но симптомы реальные. Твои первые действия?",
            "answers": {
                "1": {"text": "Немедленно отключить Ethernet и Wi-Fi физически", "next_step": "malware_physical_isolation", "points": 22},
                "2": {"text": "Нажать на окно 'антивируса' чтобы почистить", "next_step": "malware_physical_isolation", "points": -25}
            },
            "feedback": "",
            "difficulty": 3
        },
        {
            "category": "🦠 Вредоносное ПО",
            "step_name": "malware_physical_isolation",
            "intro": "🔌 Ты выдергиваешь сетевой кабель, отключаешь Wi-Fi на роутере. Компьютер продолжает вести себя странно: процессы запускаются и исчезают. На рабочем столе появляются новые файлы с расширением .encrypted!",
            "question": "Это ШИФРОВАЛЬЩИК в реальном времени! Файлы шифруются прямо сейчас! Действия:",
            "answers": {
                "1": {"text": "Немедленно выключить компьютер кнопкой питания", "next_step": "malware_hard_shutdown", "points": 20},
                "2": {"text": "Попробовать найти и убить процесс шифровальщика", "next_step": "malware_hard_shutdown", "points": -18}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🦠 Вредоносное ПО",
            "step_name": "malware_hard_shutdown",
            "intro": "⚡ Ты зажимаешь кнопку питания 10 секунд. Компьютер выключается. Через 2 минуты прибывает команда ИБ с оборудованием для анализа. Они подключают твой диск к чистой системе для исследования.",
            "question": "Анализ показывает: ransomware типа 'LockBit 3.0', один из самых опасных. Зашифровано 40% файлов. Обнаружен backdoor для удаленного доступа. Дальнейший план:",
            "answers": {
                "1": {"text": "Начать восстановление из бекапов на чистые системы", "next_step": "malware_backup_restore", "points": 21},
                "2": {"text": "Попробовать заплатить выкуп за дешифратор", "next_step": "malware_backup_restore", "points": -35}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🦠 Вредоносное ПО",
            "step_name": "malware_backup_restore",
            "intro": "💾 Последний бэкап был 3 часа назад. Можно восстановить 92% данных. Процесс займет 4 часа. Тем временем ИБ находит источник: ты вчера скачал 'бесплатный PDF-конвертер' с подозрительного сайта!",
            "question": "Пока идет восстановление, нужно усилить защиту на будущее. Приоритетные меры:",
            "answers": {
                "1": {"text": "Установить EDR (Endpoint Detection and Response) систему", "next_step": "malware_edr_implementation", "points": 24},
                "2": {"text": "Просто поставить еще один антивирус", "next_step": "malware_edr_implementation", "points": -15}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🦠 Вредоносное ПО",
            "step_name": "malware_edr_implementation",
            "intro": "🛡️ Внедряется система CrowdStrike Falcon. Она использует AI для обнаружения аномального поведения. Уже в первую неделю предотвращает 8 попыток заражения!",
            "question": "Система стала проактивной. Что следующее для создания эшелонированной обороны?",
            "answers": {
                "1": {"text": "Создать SOC (Security Operations Center)", "next_step": "malware_soc_creation", "points": 26},
                "2": {"text": "Ограничиться установленными мерами", "next_step": "malware_soc_creation", "points": -20}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🦠 Вредоносное ПО",
            "step_name": "malware_soc_creation",
            "intro": "🚨 SOC работает 24/7, мониторит все конечные точки. Обнаружены и предотвращены 3 целевые атаки на компанию. Твоя система стала эталоном в отрасли.",
            "question": "Компания приглашает тебя выступить на конференции по кибербезопасности. Тема выступления:",
            "answers": {
                "1": {"text": "Как одна ошибка сотрудника создала лучшую систему защиты", "next_step": "malware_conference_success", "points": 28},
                "2": {"text": "Отказаться от выступления - недостаточно опыта", "next_step": "malware_conference_success", "points": -22}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🦠 Вредоносное ПО",
            "step_name": "malware_conference_success",
            "intro": "🌟 Твое выступление стало вирусным. Тебя приглашают консультантом в правительственные структуры. Твоя система защиты внедрена в крупнейшие компании страны.",
            "question": "Ты превратил катастрофу в триумф кибербезопасности!",
            "answers": {},
            "feedback": "🏆 АБСОЛЮТНАЯ ПОБЕДА! Из жертвы ransomware ты стал архитектором национальной системы киберзащиты! Легендарный результат!",
            "difficulty": 5
        },

                # ========== 🕵️‍♂️ ВЗЛОМ АККАУНТА - РАСШИРЕННЫЕ ВЕТКИ ==========
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_start",
            "intro": "🕘 Утро понедельника. В SOC приходит алерт: *необычный вход* в аккаунт финансового менеджера из другой страны. Внутри — доступ к платежам.",
            "question": "Что ты делаешь первым делом?",
            "answers": {
                "1": {"text": "Проверить активные сессии и логи входа", "next_step": "acc_log_review", "points": 14, "effects": {"risk": -1}},
                "2": {"text": "Считать алерт ложным и подождать", "next_step": "acc_compromise_notice", "points": -12, "effects": {"risk": 1}}
            },
            "feedback": "",
            "difficulty": 3
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_log_review",
            "intro": "🔎 Логи показывают вход с нового устройства и активную сессию через неизвестный IP. Одновременно замечены попытки изменить реквизиты.",
            "question": "Твое решение?",
            "answers": {
                "1": {"text": "Отозвать все сессии и принудительно сбросить пароль + включить 2FA", "next_step": "acc_containment", "points": 18, "effects": {"risk": -1}},
                "2": {"text": "Отправить предупреждение пользователю по почте и ждать ответа", "next_step": "acc_compromise_notice", "points": -10, "effects": {"risk": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_compromise_notice",
            "intro": "🚨 Уже через 15 минут фиксируются несанкционированные действия: подготовка перевода и экспорт данных.",
            "question": "Что делать сейчас?",
            "answers": {
                "1": {"text": "Немедленно заблокировать учетку и отозвать токены", "next_step": "acc_containment", "points": 16, "effects": {"risk": -1}},
                "2": {"text": "Ждать подтверждения от пользователя", "next_step": "acc_damage", "points": -15, "effects": {"risk": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_damage",
            "intro": "💥 Задержка стоит дорого: еще два платежа ушли, а данные оказались выгружены в неизвестный канал.",
            "question": "Твоя следующая реакция?",
            "answers": {
                "1": {"text": "Запустить инцидент и изолировать все подозрительные учетные записи", "next_step": "acc_containment", "points": 12, "effects": {"risk": 0}},
                "2": {"text": "Попытаться замять ситуацию и не эскалировать", "next_step": "acc_regulatory", "points": -25, "effects": {"risk": 2}}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_containment",
            "intro": "🔒 Доступы отозваны, аккаунт закрыт. Теперь нужно понять, как злоумышленник вошел.",
            "question": "Что расследуем в первую очередь?",
            "answers": {
                "1": {"text": "Проверить утечки паролей и credential stuffing", "next_step": "acc_root_cause", "points": 16, "effects": {"risk": -1}},
                "2": {"text": "Искать фишинговую страницу и цепочку писем", "next_step": "acc_phishing_track", "points": 12, "effects": {"risk": 0}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_phishing_track",
            "intro": "🧭 Ты находишь поддельную страницу логина, копирующую дизайн портала. На ней уже десятки попыток входа.",
            "question": "Твои действия?",
            "answers": {
                "1": {"text": "Запросить блокировку домена и уведомить пользователей", "next_step": "acc_root_cause", "points": 14, "effects": {"risk": -1}},
                "2": {"text": "Отложить, сначала завершить расследование", "next_step": "acc_spread", "points": -12, "effects": {"risk": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_spread",
            "intro": "📉 Пока атака продолжается, еще несколько сотрудников вводят данные на поддельной странице.",
            "question": "Как остановить распространение?",
            "answers": {
                "1": {"text": "Орг-уровень: сброс паролей + обязательная 2FA", "next_step": "acc_root_cause", "points": 14, "effects": {"risk": -1}},
                "2": {"text": "Только предупредить в чате", "next_step": "acc_regulatory", "points": -18, "effects": {"risk": 1}}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_root_cause",
            "intro": "🧩 Выясняется, что учетные данные сотрудника были в утечке. Атака похожа на credential stuffing.",
            "question": "Какая мера критична для защиты?",
            "answers": {
                "1": {"text": "Включить rate-limit, антибот-защиту и 2FA", "next_step": "acc_hardening", "points": 18, "effects": {"risk": -1}},
                "2": {"text": "Просто сбросить пароли", "next_step": "acc_hardening", "points": -8, "effects": {"risk": 1}}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_hardening",
            "intro": "🛡️ Защита усилена: 2FA, rate-limit, поведенческая аналитика. Теперь важна работа с пользователями.",
            "question": "Что закрепит результат?",
            "answers": {
                "1": {"text": "Коммуникация и обучение сотрудников", "next_step": "acc_outcome", "points": 12, "effects": {"risk": -1}},
                "2": {"text": "Сделать вид, что все решено, и закрыть тему", "next_step": "acc_outcome", "points": -10, "effects": {"risk": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_regulatory",
            "intro": "⚖️ Появляются признаки утечки данных. Юристы напоминают про обязательные уведомления.",
            "question": "Как поступишь?",
            "answers": {
                "1": {"text": "Уведомить регуляторов и пользователей в срок", "next_step": "acc_outcome", "points": 14, "effects": {"risk": -1}},
                "2": {"text": "Скрыть инцидент, чтобы избежать репутационных потерь", "next_step": "acc_outcome", "points": -30, "effects": {"risk": 2}}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_outcome",
            "intro": "📌 Инцидент завершен. Команда готовит отчет и обновляет процедуры защиты.",
            "question": "Подвести итог?",
            "answers": {
                "1": {
                    "text": "Подвести итоги",
                    "next_step": {
                        "by_var": [
                            {"var": "risk", "gte": 3, "next": "acc_bad_end"},
                            {"var": "risk", "gte": 1, "next": "acc_neutral_end"}
                        ],
                        "default": "acc_good_end"
                    },
                    "points": 0
                }
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_good_end",
            "intro": "🏆 Инцидент закрыт образцово. Учетные записи защищены, команда усилила контроль.",
            "question": "Итог: ты превратил кризис в усиление безопасности компании!",
            "answers": {},
            "feedback": "Лучшая концовка. Минимальный ущерб и сильные системные меры.",
            "difficulty": 5
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_neutral_end",
            "intro": "✅ Инцидент закрыт. Ущерб есть, но команда справилась и усилила защиту.",
            "question": "Итог: ты удержал ситуацию и сохранил контроль.",
            "answers": {},
            "feedback": "Нейтральная концовка. Есть потери, но сценарий не вышел из-под контроля.",
            "difficulty": 5
        },
        {
            "category": "🕵️‍♂️ Взлом аккаунта",
            "step_name": "acc_bad_end",
            "intro": "🟥 Инцидент вышел из-под контроля: потери велики, репутация пострадала.",
            "question": "Итог: кризис показал слабые места системы.",
            "answers": {},
            "feedback": "Плохая концовка. Нужен глубокий пересмотр процессов и защиты.",
            "difficulty": 5
        },
        # ========== 🌐 DDoS - РАСШИРЕННЫЕ ВЕТКИ ==========
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_start",
            "intro": "🌪️ В 12:40 трафик на API резко вырос в 40 раз. Сервисы перестают отвечать, клиенты жалуются на недоступность.",
            "question": "Твое первое действие?",
            "answers": {
                "1": {"text": "Зафиксировать инцидент и перейти к триажу", "next_step": "ddos_triage", "points": 14, "effects": {"reputation": -1}},
                "2": {"text": "Перезапустить сервисы в надежде на стабилизацию", "next_step": "ddos_worse", "points": -10, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 3
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_worse",
            "intro": "⚠️ Перезапуск не помогает. Очереди растут, время ответа увеличивается, а SLA уже нарушен.",
            "question": "Что делать дальше?",
            "answers": {
                "1": {"text": "Включить rate limit и WAF", "next_step": "ddos_mitigation", "points": 12, "effects": {"reputation": 0}},
                "2": {"text": "Ждать, пока атака сама утихнет", "next_step": "ddos_outage", "points": -18, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_triage",
            "intro": "🧭 Метрики показывают всплеск запросов. Нужно определить тип атаки, чтобы выбрать верную защиту.",
            "question": "Что анализируем первым?",
            "answers": {
                "1": {"text": "Поведение запросов и паттерны L7", "next_step": "ddos_l7", "points": 14, "effects": {"reputation": -1}},
                "2": {"text": "Сетевой трафик и объемы (volumetric)", "next_step": "ddos_vol", "points": 12, "effects": {"reputation": 0}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_l7",
            "intro": "🧨 Видны массированные POST-запросы к /login, имитирующие реальные действия пользователей.",
            "question": "Какая мера поможет быстрее всего?",
            "answers": {
                "1": {"text": "Кэш + челленджи + ограничение тяжелых эндпоинтов", "next_step": "ddos_mitigation", "points": 16, "effects": {"reputation": -1}},
                "2": {"text": "Блокировать IP вручную", "next_step": "ddos_bypass", "points": -8, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_vol",
            "intro": "🌊 Каналы забиты огромным объемом трафика. Нагрузку не выдерживает даже балансировщик.",
            "question": "Какая защита критична?",
            "answers": {
                "1": {"text": "Подключить CDN/скраббинг провайдера", "next_step": "ddos_scrubbing", "points": 18, "effects": {"reputation": -1}},
                "2": {"text": "Только масштабировать инфраструктуру", "next_step": "ddos_costly", "points": -12, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_mitigation",
            "intro": "🛡️ Частичное снижение нагрузки достигнуто, но атака адаптируется.",
            "question": "Следующий шаг?",
            "answers": {
                "1": {"text": "Подключить внешний скраббинг у провайдера", "next_step": "ddos_scrubbing", "points": 16, "effects": {"reputation": -1}},
                "2": {"text": "Оставить только локальные ограничения", "next_step": "ddos_bypass", "points": -10, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_costly",
            "intro": "💸 Масштабирование съедает бюджет, а атака продолжается. Клиенты по-прежнему испытывают недоступность.",
            "question": "Что делать?",
            "answers": {
                "1": {"text": "Срочно включить скраббинг", "next_step": "ddos_scrubbing", "points": 14, "effects": {"reputation": 0}},
                "2": {"text": "Продолжать масштабировать", "next_step": "ddos_outage", "points": -16, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_bypass",
            "intro": "🔁 Атакующие меняют IP и обходят блокировки. Локальные меры не помогают.",
            "question": "Твое решение?",
            "answers": {
                "1": {"text": "Включить челленджи и бот-защиту на уровне WAF", "next_step": "ddos_scrubbing", "points": 12, "effects": {"reputation": 0}},
                "2": {"text": "Смириться с недоступностью", "next_step": "ddos_outage", "points": -20, "effects": {"reputation": 2}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_scrubbing",
            "intro": "✅ Трафик очищен, сервисы начинают восстанавливаться. Осталось правильно закрыть инцидент.",
            "question": "Как действовать дальше?",
            "answers": {
                "1": {"text": "Оповестить клиентов и обновить статус-страницу", "next_step": "ddos_outcome", "points": 12, "effects": {"reputation": -1}},
                "2": {"text": "Молчать, чтобы избежать обсуждений", "next_step": "ddos_outcome", "points": -8, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_reputation",
            "intro": "📣 Молчание вызывает волну негатива в соцсетях. Клиенты требуют объяснений.",
            "question": "Что делать сейчас?",
            "answers": {
                "1": {"text": "Провести публичный постмортем и объяснить меры", "next_step": "ddos_outcome", "points": 10, "effects": {"reputation": -1}},
                "2": {"text": "Игнорировать запросы", "next_step": "ddos_outcome", "points": -12, "effects": {"reputation": 1}}
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_outage",
            "intro": "🟥 Сервис недоступен уже час. Потери растут, клиенты уходят.",
            "question": "Какая мера спасет ситуацию?",
            "answers": {
                "1": {"text": "Активировать DR-план и временные ограничения", "next_step": "ddos_outcome", "points": 10, "effects": {"reputation": 0}},
                "2": {"text": "Оставить как есть", "next_step": "ddos_outcome", "points": -18, "effects": {"reputation": 2}}
            },
            "feedback": "",
            "difficulty": 5
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_outcome",
            "intro": "🧠 Команда собирает итоги, пересматривает защиту и обновляет playbook.",
            "question": "Подвести итог?",
            "answers": {
                "1": {
                    "text": "Подвести итоги",
                    "next_step": {
                        "by_var": [
                            {"var": "reputation", "gte": 3, "next": "ddos_bad_end"},
                            {"var": "reputation", "gte": 1, "next": "ddos_neutral_end"}
                        ],
                        "default": "ddos_good_end"
                    },
                    "points": 0
                }
            },
            "feedback": "",
            "difficulty": 4
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_good_end",
            "intro": "🏆 Сервис восстановлен, коммуникация прозрачна, доверие клиентов укрепилось.",
            "question": "Итог: ты превратил атаку в усиление устойчивости инфраструктуры.",
            "answers": {},
            "feedback": "Лучшая концовка. Минимальные потери и сильные меры защиты.",
            "difficulty": 5
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_neutral_end",
            "intro": "✅ Атака отбита, но репутационные издержки ощутимы.",
            "question": "Итог: ты удержал систему, но есть пространство для улучшений.",
            "answers": {},
            "feedback": "Нейтральная концовка. Уроки усвоены, но ущерб заметен.",
            "difficulty": 5
        },
        {
            "category": "🌐 DDoS",
            "step_name": "ddos_bad_end",
            "intro": "🟥 Длительный простой и негатив в медиа ударили по бизнесу.",
            "question": "Итог: защита нуждается в серьезной модернизации.",
            "answers": {},
            "feedback": "Плохая концовка. Нужен пересмотр архитектуры и процессов.",
            "difficulty": 5
        }
    ]

    for step in scenarios:
        answers_json = json.dumps(step["answers"], ensure_ascii=False)
        cursor.execute("""
            INSERT OR REPLACE INTO scenario 
            (category, step_name, intro, question, answers, feedback, difficulty) 
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            step["category"], step["step_name"], step.get("intro", ""),
            step["question"], answers_json, step.get("feedback", ""),
            step.get("difficulty", 1)
        ))

    conn.commit()
    conn.close()
    logger.info("Seeded scenarios.")


def reset_scenarios() -> None:
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM scenario")
    conn.commit()
    conn.close()
    add_comprehensive_scenarios()

def insert_scenario_steps(category: str, steps: list[dict]) -> None:
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    for step in steps:
        answers_json = json.dumps(step.get("answers", {}), ensure_ascii=False)
        cursor.execute("""
            INSERT INTO scenario
            (category, step_name, intro, question, answers, feedback, difficulty)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            category,
            step["step_name"],
            step.get("intro", ""),
            step.get("question", ""),
            answers_json,
            step.get("feedback", ""),
            step.get("difficulty", 1)
        ))
    conn.commit()
    conn.close()

def get_scenario_categories():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT category FROM scenario ORDER BY category")
    rows = cursor.fetchall()
    conn.close()
    return [r[0] for r in rows]

def get_first_step_of_category(category):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT step_name FROM scenario WHERE category=? ORDER BY id LIMIT 1", (category,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else None

def get_scenario_step(step_name):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT intro, question, answers, feedback, difficulty FROM scenario WHERE step_name=?", (step_name,))
    row = cursor.fetchone()
    conn.close()

    if row:
        intro, question, answers, feedback, difficulty = row
        answers_dict = json.loads(answers) if answers else {}

        if answers_dict:
            keys = list(answers_dict.keys())
            shuffle(keys)
            shuffled_answers = {k: answers_dict[k] for k in keys}
        else:
            shuffled_answers = {}

        return (
            intro or "",
            question or "Что будем делать дальше?",
            shuffled_answers,
            feedback or "",
            difficulty or 1
        )
    return "🎉 Сценарий завершен!", "Ты успешно прошел этот вызов!", {}, "", 1

def save_user_answer(user_id, step_name, chosen, points):
    ensure_user_exists(user_id)
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    is_correct = points > 0

    cursor.execute("""
        INSERT INTO user_answers (user_id, step_name, chosen, points, is_correct)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, step_name, chosen, points, is_correct))

    cursor.execute("UPDATE users SET score = score + ?, total_answers = total_answers + 1 WHERE user_id = ?", (points, user_id))

    if points < 0:
        cursor.execute("UPDATE users SET total_mistakes = total_mistakes + 1 WHERE user_id = ?", (user_id,))
    else:
        cursor.execute("UPDATE users SET total_correct_answers = total_correct_answers + 1 WHERE user_id = ?", (user_id,))

    cursor.execute("SELECT score FROM users WHERE user_id = ?", (user_id,))
    score = cursor.fetchone()[0]
    new_level = calculate_user_level(score)
    cursor.execute("UPDATE users SET level = ? WHERE user_id = ?", (new_level, user_id))

    conn.commit()
    conn.close()

    update_global_stats(is_correct)

def calculate_user_level(score):
    if score >= 1000: return 10
    elif score >= 800: return 9
    elif score >= 600: return 8
    elif score >= 450: return 7
    elif score >= 300: return 6
    elif score >= 200: return 5
    elif score >= 120: return 4
    elif score >= 60: return 3
    elif score >= 20: return 2
    else: return 1

def get_user_stats(user_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT score, level, total_mistakes, total_answers, total_correct_answers
        FROM users WHERE user_id=?
    """, (user_id,))
    result = cursor.fetchone()
    conn.close()

    if result:
        accuracy = (result[4] / result[3] * 100) if result[3] > 0 else 0
        return {
            'score': result[0],
            'level': result[1],
            'total_mistakes': result[2],
            'total_answers': result[3],
            'total_correct_answers': result[4],
            'accuracy_rate': round(accuracy, 1)
        }
    return {'score': 0, 'level': 1, 'total_mistakes': 0, 'total_answers': 0, 'total_correct_answers': 0, 'accuracy_rate': 0}

def clear_user_answers(user_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM user_answers WHERE user_id=?", (user_id,))
    cursor.execute("UPDATE users SET score = 0, level = 1, total_mistakes = 0, total_answers = 0, total_correct_answers = 0 WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()

def get_user_progress(user_id):
    ensure_user_exists(user_id)
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT s.category, 
               COUNT(DISTINCT s.step_name) as total_steps,
               COUNT(DISTINCT ua.step_name) as completed_steps
        FROM scenario s
        LEFT JOIN user_answers ua ON s.step_name = ua.step_name AND ua.user_id = ?
        GROUP BY s.category
    """, (user_id,))

    progress = {}
    for row in cursor.fetchall():
        progress[row[0]] = {"completed": row[2], "total": row[1]}
    conn.close()
    return progress

def get_leaderboard(limit=10):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT username, score, level, total_mistakes 
        FROM users 
        WHERE score > 0 
        ORDER BY score DESC, total_mistakes ASC 
        LIMIT ?
    """, (limit,))

    leaderboard = []
    for row in cursor.fetchall():
        leaderboard.append({
            'username': row[0] or 'Аноним',
            'score': row[1],
            'level': row[2],
            'mistakes': row[3]
        })
    conn.close()
    return leaderboard

def get_user_rank(user_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM users WHERE score > 0")
    total_users = cursor.fetchone()[0]

    cursor.execute("""
        SELECT COUNT(*) + 1 FROM users 
        WHERE score > (SELECT score FROM users WHERE user_id = ?)
    """, (user_id,))
    rank = cursor.fetchone()[0]

    conn.close()
    return rank, total_users

def get_random_scenario_category():
    categories = get_scenario_categories()
    return random.choice(categories) if categories else None
