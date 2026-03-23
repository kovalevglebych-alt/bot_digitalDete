import os

DB_NAME = "detective.db"

def get_bot_token() -> str:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "BOT_TOKEN is not set. Create a new token in BotFather and set "
            "the BOT_TOKEN environment variable before запуск."
        )
    return token

def get_admin_ids() -> set[int]:
    raw = os.getenv("ADMIN_IDS", "")
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError:
            continue
    return ids

def get_gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()
