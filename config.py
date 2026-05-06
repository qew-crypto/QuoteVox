"""Bot configuration."""
import os

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "YOUR_TOKEN")
ADMIN_IDS = [int(x) for x in os.environ.get("ADMIN_IDS", "1842295433").split(",") if x.strip()]

# Quote categories
CATEGORIES = {
    "motivation": {"emoji": "\U0001f4aa", "name_ru": "Мотивация", "prompt": "мотивационную цитату, вдохновляющую на действие"},
    "humor": {"emoji": "\U0001f602", "name_ru": "Юмор", "prompt": "смешную и остроумную цитату или афоризм"},
    "dark_humor": {"emoji": "\U0001f5a4", "name_ru": "Тёмный юмор", "prompt": "цитату с чёрным юмором, саркастичную и дерзкую"},
    "romance": {"emoji": "\u2764\ufe0f", "name_ru": "Романтика", "prompt": "романтическую цитату о любви и чувствах"},
    "philosophy": {"emoji": "\U0001f9e0", "name_ru": "Философия", "prompt": "глубокую философскую цитату, заставляющую задуматься"},
    "savage": {"emoji": "\U0001f525", "name_ru": "Дерзкие", "prompt": "дерзкую, острую цитату с вайбом уверенности и наглости"},
    "life": {"emoji": "\U0001f30d", "name_ru": "Жизненные", "prompt": "жизненную цитату, которая попадает в самое сердце"},
    "business": {"emoji": "\U0001f4bc", "name_ru": "Бизнес", "prompt": "цитату о бизнесе, деньгах и успехе"},
    "toxic": {"emoji": "\u2620\ufe0f", "name_ru": "Токсичные", "prompt": "токсичную, провокационную цитату с долей правды"},
    "random": {"emoji": "\U0001f3b2", "name_ru": "Рандом", "prompt": "любую интересную цитату на случайную тему"},
}

# Default subscription plans (can be edited by admin)
DEFAULT_PLANS = [
    {"id": "1day", "name": "1 день", "duration_hours": 24, "price_stars": 15},
    {"id": "7days", "name": "7 дней", "duration_hours": 168, "price_stars": 50},
    {"id": "30days", "name": "30 дней", "duration_hours": 720, "price_stars": 100},
    {"id": "forever", "name": "Навсегда", "duration_hours": 0, "price_stars": 300},
]

# Default free trial (hours), 0 = disabled
DEFAULT_TRIAL_HOURS = 1