"""JSON-based storage for users, subscriptions, plans, bans, stats, settings."""
import json
import time
import logging
from pathlib import Path
from copy import deepcopy

from config import DEFAULT_PLANS, DEFAULT_TRIAL_HOURS, ADMIN_IDS

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)

USERS_FILE = DATA_DIR / "users.json"
STATS_FILE = DATA_DIR / "stats.json"
PLANS_FILE = DATA_DIR / "plans.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
BANS_FILE = DATA_DIR / "bans.json"


def _load(path: Path) -> dict | list:
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    if "plans" in path.name:
        return []
    return {}


def _save(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


# ═══════════════════════════════════════════════════════════════════
#  Settings
# ═══════════════════════════════════════════════════════════════════

def get_settings() -> dict:
    s = _load(SETTINGS_FILE)
    if not s:
        s = {"trial_hours": DEFAULT_TRIAL_HOURS}
        _save(SETTINGS_FILE, s)
    return s


def set_trial_hours(hours: int):
    s = get_settings()
    s["trial_hours"] = hours
    _save(SETTINGS_FILE, s)


def get_trial_hours() -> int:
    return get_settings().get("trial_hours", DEFAULT_TRIAL_HOURS)


# ═══════════════════════════════════════════════════════════════════
#  Plans
# ═══════════════════════════════════════════════════════════════════

def get_plans() -> list[dict]:
    plans = _load(PLANS_FILE)
    if not plans:
        plans = deepcopy(DEFAULT_PLANS)
        _save(PLANS_FILE, plans)
    return plans


def save_plans(plans: list[dict]):
    _save(PLANS_FILE, plans)


def get_plan_by_id(plan_id: str) -> dict | None:
    for p in get_plans():
        if p["id"] == plan_id:
            return p
    return None


def add_plan(plan_id: str, name: str, duration_hours: int, price_stars: int):
    plans = get_plans()
    plans.append({"id": plan_id, "name": name, "duration_hours": duration_hours, "price_stars": price_stars})
    save_plans(plans)


def remove_plan(plan_id: str) -> bool:
    plans = get_plans()
    new_plans = [p for p in plans if p["id"] != plan_id]
    if len(new_plans) == len(plans):
        return False
    save_plans(new_plans)
    return True


def update_plan(plan_id: str, **kwargs) -> bool:
    plans = get_plans()
    for p in plans:
        if p["id"] == plan_id:
            p.update(kwargs)
            save_plans(plans)
            return True
    return False


# ═══════════════════════════════════════════════════════════════════
#  Users
# ═══════════════════════════════════════════════════════════════════

def get_users() -> dict:
    return _load(USERS_FILE)


def _save_users(users: dict):
    _save(USERS_FILE, users)


def get_user(user_id: int) -> dict | None:
    return get_users().get(str(user_id))


def save_user(user_id: int, username: str | None, first_name: str):
    users = get_users()
    uid = str(user_id)
    now = int(time.time())
    if uid not in users:
        users[uid] = {
            "username": username,
            "first_name": first_name,
            "joined": now,
            "requests": 0,
            "sub_end": 0,
            "sub_plan": None,
            "trial_used": False,
        }
    users[uid]["last_active"] = now
    users[uid]["username"] = username
    users[uid]["first_name"] = first_name
    _save_users(users)


def activate_trial(user_id: int) -> bool:
    """Manually activate free trial. Returns False if already used."""
    users = get_users()
    uid = str(user_id)
    if uid not in users:
        return False
    if users[uid].get("trial_used"):
        return False
    trial_h = get_trial_hours()
    if trial_h <= 0:
        return False
    now = int(time.time())
    users[uid]["trial_used"] = True
    users[uid]["sub_end"] = now + trial_h * 3600
    users[uid]["sub_plan"] = "trial"
    _save_users(users)
    return True


def has_trial_available(user_id: int) -> bool:
    user = get_user(user_id)
    if not user:
        return False
    if user.get("trial_used"):
        return False
    if user.get("sub_plan") is not None:
        return False
    if user.get("sub_end", 0) > 0:
        return False
    return get_trial_hours() > 0


def increment_requests(user_id: int):
    users = get_users()
    uid = str(user_id)
    if uid in users:
        users[uid]["requests"] = users[uid].get("requests", 0) + 1
        _save_users(users)


def grant_subscription(user_id: int, plan_id: str, duration_hours: int):
    users = get_users()
    uid = str(user_id)
    if uid not in users:
        return False
    now = int(time.time())
    current_end = users[uid].get("sub_end", 0)
    base = max(current_end, now)
    if duration_hours == 0:
        users[uid]["sub_end"] = 0
        users[uid]["sub_plan"] = "forever"
    else:
        users[uid]["sub_end"] = base + duration_hours * 3600
        users[uid]["sub_plan"] = plan_id
    users[uid]["trial_used"] = True
    _save_users(users)
    return True


def has_active_subscription(user_id: int) -> bool:
    if user_id in ADMIN_IDS:
        return True
    user = get_user(user_id)
    if not user:
        return False
    if user.get("sub_plan") == "forever":
        return True
    sub_end = user.get("sub_end", 0)
    if sub_end == 0:
        return False
    return sub_end > int(time.time())


def get_sub_status_text(user_id: int) -> str:
    if user_id in ADMIN_IDS:
        return "Безлимит (Админ)"
    user = get_user(user_id)
    if not user:
        return "Нет подписки"
    if user.get("sub_plan") == "forever":
        return "Навсегда"
    sub_end = user.get("sub_end", 0)
    if sub_end == 0:
        return "Нет подписки"
    now = int(time.time())
    if sub_end <= now:
        return "Истекла"
    remaining = sub_end - now
    days = remaining // 86400
    hours = (remaining % 86400) // 3600
    mins = (remaining % 3600) // 60
    if days > 0:
        return f"{days}д {hours}ч осталось"
    if hours > 0:
        return f"{hours}ч {mins}мин осталось"
    return f"{mins}мин осталось"


def set_user_sub_end(user_id: int, sub_end: int, plan: str = "manual") -> bool:
    """Set subscription end timestamp directly."""
    users = get_users()
    uid = str(user_id)
    if uid not in users:
        return False
    users[uid]["sub_end"] = sub_end
    if plan:
        users[uid]["sub_plan"] = plan
    users[uid]["trial_used"] = True
    _save_users(users)
    return True


def add_sub_days(user_id: int, days: float) -> bool:
    """Add (or remove if negative) days to user subscription."""
    users = get_users()
    uid = str(user_id)
    if uid not in users:
        return False
    if users[uid].get("sub_plan") == "forever":
        return True
    now = int(time.time())
    current_end = users[uid].get("sub_end", 0)
    base = max(current_end, now)
    new_end = base + int(days * 86400)
    if new_end < now:
        new_end = 0
    users[uid]["sub_end"] = new_end
    if not users[uid].get("sub_plan"):
        users[uid]["sub_plan"] = "manual"
    users[uid]["trial_used"] = True
    _save_users(users)
    return True


def get_user_count() -> int:
    return len(get_users())


def get_all_user_ids() -> list[int]:
    return [int(uid) for uid in get_users().keys()]


# ═══════════════════════════════════════════════════════════════════
#  Bans
# ═══════════════════════════════════════════════════════════════════

def get_bans() -> dict:
    return _load(BANS_FILE)


def is_banned(user_id: int) -> bool:
    bans = get_bans()
    uid = str(user_id)
    if uid not in bans:
        return False
    info = bans[uid]
    ban_until = info.get("ban_until", 0)
    if ban_until > 0 and ban_until <= int(time.time()):
        del bans[uid]
        _save(BANS_FILE, bans)
        return False
    return True


def ban_user(user_id: int, reason: str = "", duration_seconds: int = 0):
    """Ban user. duration_seconds=0 means permanent."""
    bans = get_bans()
    now = int(time.time())
    ban_until = now + duration_seconds if duration_seconds > 0 else 0
    bans[str(user_id)] = {
        "banned_at": now,
        "reason": reason,
        "ban_until": ban_until,
        "duration_seconds": duration_seconds,
    }
    _save(BANS_FILE, bans)


def get_ban_info(user_id: int) -> dict | None:
    bans = get_bans()
    return bans.get(str(user_id))


def format_ban_duration(seconds: int) -> str:
    if seconds <= 0:
        return "навсегда"
    parts = []
    d = seconds // 86400
    h = (seconds % 86400) // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if d: parts.append(f"{d}д")
    if h: parts.append(f"{h}ч")
    if m: parts.append(f"{m}мин")
    if s and not d: parts.append(f"{s}сек")
    return " ".join(parts) if parts else "<1сек"


def format_ban_remaining(user_id: int) -> str:
    info = get_ban_info(user_id)
    if not info:
        return "не забанен"
    ban_until = info.get("ban_until", 0)
    if ban_until == 0:
        return "навсегда"
    remaining = ban_until - int(time.time())
    if remaining <= 0:
        return "истёк"
    return format_ban_duration(remaining)


def unban_user(user_id: int) -> bool:
    bans = get_bans()
    if str(user_id) in bans:
        del bans[str(user_id)]
        _save(BANS_FILE, bans)
        return True
    return False


def get_banned_list() -> list[dict]:
    bans = get_bans()
    users = get_users()
    now = int(time.time())
    result = []
    for uid_str, info in bans.items():
        ban_until = info.get("ban_until", 0)
        if ban_until > 0 and ban_until <= now:
            continue
        u = users.get(uid_str, {})
        result.append({
            "user_id": int(uid_str),
            "first_name": u.get("first_name", "?"),
            "username": u.get("username"),
            "reason": info.get("reason", ""),
            "ban_until": ban_until,
            "duration_seconds": info.get("duration_seconds", 0),
        })
    return result


# ═══════════════════════════════════════════════════════════════════
#  Stats
# ═══════════════════════════════════════════════════════════════════

def get_stats() -> dict:
    return _load(STATS_FILE)


def increment_stat(category: str):
    stats = get_stats()
    if not isinstance(stats, dict):
        stats = {}
    stats.setdefault("categories", {})
    stats["categories"][category] = stats["categories"].get(category, 0) + 1
    stats["total"] = stats.get("total", 0) + 1
    _save(STATS_FILE, stats)
