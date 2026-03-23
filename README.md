# Telegram Bot Setup (Windows)

## 1. Install dependencies
Open PowerShell in this folder:

```powershell
pip install -r requirements.txt
```

If `pip` is not found, install Python from python.org and ensure it is added to PATH.

## 2. Set the bot token
Create a new token in BotFather (recommended) and set it as an environment variable.

For the current PowerShell session:

```powershell
$env:BOT_TOKEN="YOUR_NEW_TOKEN_HERE"
```

To make it persistent:

```powershell
setx BOT_TOKEN "YOUR_NEW_TOKEN_HERE"
```

After `setx`, close and reopen the terminal.

## 2.1 Admin access (optional)
If you want admin access, set `ADMIN_IDS` as a comma-separated list of Telegram user IDs.

```powershell
$env:ADMIN_IDS="123456789,987654321"
```

To persist:

```powershell
setx ADMIN_IDS "123456789,987654321"
```

## 2.2 AI scenario generator (admin only, optional)
If you want the admin-only AI scenario generator, create a Google AI Studio API key
and set it as `GEMINI_API_KEY`.

For the current PowerShell session:

```powershell
$env:GEMINI_API_KEY="YOUR_API_KEY_HERE"
```

To make it persistent:

```powershell
setx GEMINI_API_KEY "YOUR_API_KEY_HERE"
```

## 3. Run the bot
```powershell
python main.py
```

If `python` is not available, try:

```powershell
py -3 main.py
```

## Notes
- `.venv` and `__pycache__` should not be committed.
- The bot will fail fast if `BOT_TOKEN` is missing.
- Admin panel supports broadcast, block/unblock by user_id, and AI scenario generation (if `GEMINI_API_KEY` is set).
