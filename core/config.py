import copy
import json
import os
import shutil

BASE = os.environ.get("APPDATA", os.path.expanduser("~"))
APP_DIR = os.path.join(BASE, "UltronAI")
OLD_DIR = os.path.join(BASE, "JarvisUltronAI")          # purane version ka folder (settings/memory le aate hain)
CFG_FILE = os.path.join(APP_DIR, "config.json")
UI_VERSION = 4

DEFAULTS = {
    "theme": "ULTRON",              # ULTRON (amber) ya JARVIS (cyan)
    "user_name": "Boss",
    "honorific": "Sir",
    "greeting": "Good {time}, {name}.",
    "opening": "All systems online. Kaise help kar sakta hoon?",
    "opening_boot": "Laptop start ho gaya hai. Main background mein active rahunga. Jab bhi kaam ho, bas Ultron bolna.",
    # --- AI providers (ek se zyada ek saath: chain mein upar se neeche, fail hone par agla) ---
    "chain": [],                    # enabled providers, priority order, e.g. ["gemini", "openai"]
    "api_keys": {},                 # {"gemini": "key1, key2", ...}  (ek provider ki kai keys comma se)
    "models": {},                   # {"gemini": "gemini-3.8-flash"}
    "base_urls": {},                # {"ollama": "http://localhost:11434/v1"}
    "language": "hi-IN",            # hi-IN = Hindi + Hinglish + English words, en-IN = English
    "voice_JARVIS": "en-GB-RyanNeural",
    "voice_ULTRON": "en-US-ChristopherNeural",
    "wake_JARVIS": "jarvis, hey jarvis, जार्विस, जारविस, जार्वीस, जरविस, ज़ार्विस",
    "wake_ULTRON": "ultron, hey ultron, altron, ultran, अल्ट्रॉन, अल्ट्रान, अल्ट्रोन, jarvis, जार्विस",
    "fullscreen": True,
    "show_panels": False,           # stats + transcript panels (default: sirf sphere, reference jaisa)
    "city": "",
    # --- always-on / background ---
    "autostart": True,              # Windows login par khud start (HKCU Run)
    "hide_after_greet": True,       # greeting ke baad HUD tray mein chala jaye, mic chalta rahe
    "hide_delay": 8,                # seconds
    "mic_muted": False,
    "show_mini_orb": True,          # HUD hidden ho tab bhi chhota orb dikhe jab sun/bol raha ho
    "allow_shell": True,            # run_command tool (PowerShell) allow
    "ui_v": UI_VERSION,
}


def _migrate_dir():
    """Purane 'JarvisUltronAI' folder se config + memory ek baar copy."""
    try:
        if not os.path.isdir(APP_DIR) and os.path.isdir(OLD_DIR):
            os.makedirs(APP_DIR, exist_ok=True)
            for f in ("config.json", "memory.json"):
                if os.path.exists(os.path.join(OLD_DIR, f)):
                    shutil.copy2(os.path.join(OLD_DIR, f), os.path.join(APP_DIR, f))
    except Exception:
        pass


def migrate(cfg):
    """Purani settings ko naye format mein badalta hai."""
    for k in ("chain", "api_keys", "models", "base_urls"):
        if not isinstance(cfg.get(k), type(DEFAULTS[k])):
            cfg[k] = copy.deepcopy(DEFAULTS[k])
    legacy = (cfg.pop("api_key", "") or "").strip()                 # v1-v3: ek hi Gemini key
    if legacy and not cfg["api_keys"].get("gemini"):
        cfg["api_keys"]["gemini"] = legacy
        if "gemini" not in cfg["chain"]:
            cfg["chain"].append("gemini")
    legacy_model = (cfg.pop("model", "") or "").strip()
    if legacy_model and legacy_model not in ("gemini-2.5-flash", "gemini-2.5-pro"):
        cfg["models"].setdefault("gemini", legacy_model)
    if cfg.get("ui_v", 0) < UI_VERSION:                              # v4: naya ULTRON look + naam
        cfg["theme"] = "ULTRON"
        for k in ("wake_ULTRON", "voice_ULTRON", "opening_boot"):
            cfg[k] = DEFAULTS[k]
        cfg["ui_v"] = UI_VERSION
    if cfg.get("theme") not in ("ULTRON", "JARVIS"):
        cfg["theme"] = "ULTRON"
    return cfg


def load():
    _migrate_dir()
    cfg = copy.deepcopy(DEFAULTS)
    try:
        with open(CFG_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        saved.setdefault("ui_v", 0)          # purani file = purana UI
        cfg.update(saved)
    except Exception:
        pass
    migrate(cfg)
    env = os.environ.get("GEMINI_API_KEY", "")
    if env and not cfg["api_keys"].get("gemini"):
        cfg["api_keys"]["gemini"] = env
        if "gemini" not in cfg["chain"]:
            cfg["chain"].append("gemini")
    return cfg


def save(cfg):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = CFG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CFG_FILE)


def has_key(cfg):
    """Chain mein kam se kam ek chalne layak AI hai?"""
    from core import providers
    for preset in cfg.get("chain", []):
        p = providers.PRESETS.get(preset)
        if p and ((not p["key"]) or providers.split_keys((cfg.get("api_keys") or {}).get(preset, ""))):
            return True
    return False
