"""Saare tools (Gemini function-calling) yahan registered hain."""
import ctypes
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime

import psutil
import pyautogui
import pyperclip

pyautogui.FAILSAFE = True      # mouse ko top-left corner mein le jao = emergency stop
pyautogui.PAUSE = 0.3

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
NOWIN = 0x08000000

DECLS = []     # Gemini function declarations
REG = {}       # name -> function(args, ctx) -> str
DESKTOP = set()  # tools jo dusre apps par kaam karte hain -> HUD pehle minimize hota hai


def tool(name, desc, props=None, required=None, desktop=False):
    schema = None
    if props:
        sp = {}
        for k, (t, d) in props.items():
            sp[k] = ({"type": "ARRAY", "items": {"type": "STRING"}, "description": d}
                     if t == "ARRAY" else {"type": t, "description": d})
        schema = {"type": "OBJECT", "properties": sp, "required": required or list(props.keys())}

    def deco(fn):
        REG[name] = fn
        DECLS.append(dict(name=name, description=desc, parameters=schema))
        if desktop:
            DESKTOP.add(name)
        return fn
    return deco


def run_tool(name, args, ctx):
    fn = REG.get(name)
    if not fn:
        return f"Unknown tool: {name}"
    try:
        out = fn(args or {}, ctx)
        return str(out if out is not None else "done")[:6000]
    except Exception as e:
        return f"ERROR in {name}: {e}"


# ------------------------------------------------------------------ helpers
def paste_text(text):
    pyperclip.copy(text)
    time.sleep(0.15)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.25)


def _start(target):
    subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=NOWIN)


def open_in_browser(url, browser="default"):
    b = (browser or "default").lower()
    if b in ("edge", "msedge", "microsoft edge"):
        subprocess.Popen(["cmd", "/c", "start", "", "msedge", url], creationflags=NOWIN)
    elif b == "chrome":
        subprocess.Popen(["cmd", "/c", "start", "", "chrome", url], creationflags=NOWIN)
    elif b == "firefox":
        subprocess.Popen(["cmd", "/c", "start", "", "firefox", url], creationflags=NOWIN)
    else:
        webbrowser.open(url)


def _http(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")


def screenshot_image():
    return pyautogui.screenshot()


def _locate_click(ctx, desc, tries=2):
    sw, sh = pyautogui.size()
    for _ in range(tries):
        pos = ctx["brain"].locate(screenshot_image(), desc)
        if pos:
            pyautogui.click(int(pos[0] * sw), int(pos[1] * sh), duration=0.4)
            return True
        time.sleep(1.5)
    return False


def _known_folder(name):
    home = os.path.expanduser("~")
    p = os.path.join(home, name)
    if not os.path.exists(p):
        alt = os.path.join(home, "OneDrive", name)
        if os.path.exists(alt):
            return alt
    return p


def resolve_path(path):
    path = os.path.expandvars(os.path.expanduser(str(path).strip().strip('"')))
    names = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
             "pictures": "Pictures", "music": "Music", "videos": "Videos"}
    parts = re.split(r"[\\/]+", path)
    if parts and parts[0].lower() in names:
        return os.path.join(_known_folder(names[parts[0].lower()]), *parts[1:])
    if not os.path.isabs(path):
        return os.path.join(_known_folder("Desktop"), path)
    return path


def weather_short(city=""):
    try:
        d = json.loads(_http("https://wttr.in/" + urllib.parse.quote(city) + "?format=j1"))
        c = d["current_condition"][0]
        area = d["nearest_area"][0]["areaName"][0]["value"]
        return f"{area}: {c['temp_C']}°C, {c['weatherDesc'][0]['value']}"
    except Exception:
        return ""


# ------------------------------------------------------------------ web & info
@tool("web_search", "Search the live web (Google) for ANY information: news, facts, prices, sports scores, "
      "people, how-tos, latest updates. Returns a summarized answer with sources. Use this whenever the answer "
      "may need current/online information.", {"query": ("STRING", "What to search for")})
def t_web_search(a, ctx):
    return ctx["brain"].grounded_search(a["query"])


@tool("get_weather", "Get current weather for a city (blank = user's location).",
      {"city": ("STRING", "City name or empty string")}, required=[])
def t_weather(a, ctx):
    try:
        d = json.loads(_http("https://wttr.in/" + urllib.parse.quote(a.get("city", "")) + "?format=j1"))
        c = d["current_condition"][0]
        area = d["nearest_area"][0]["areaName"][0]["value"]
        return (f"{area}: {c['temp_C']}C (feels {c['FeelsLikeC']}C), {c['weatherDesc'][0]['value']}, "
                f"humidity {c['humidity']}%, wind {c['windspeedKmph']} km/h")
    except Exception as e:
        return "Weather fetch failed: " + str(e)


@tool("get_datetime", "Get current date and time.")
def t_time(a, ctx):
    return datetime.now().strftime("%A, %d %B %Y, %I:%M %p")


@tool("system_info", "CPU, RAM, battery and disk usage of this PC.")
def t_sysinfo(a, ctx):
    b = psutil.sensors_battery()
    d = psutil.disk_usage(os.path.abspath(os.sep))
    return (f"CPU {psutil.cpu_percent(interval=0.5)}%, RAM {psutil.virtual_memory().percent}%, "
            f"Disk {d.percent}% used ({d.free // 2**30} GB free), "
            + (f"Battery {int(b.percent)}% {'charging' if b.power_plugged else 'on battery'}" if b else "no battery"))


# ------------------------------------------------------------------ browser / sites
SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "chatgpt": "https://chatgpt.com",
    "github": "https://github.com", "instagram": "https://www.instagram.com", "whatsapp": "https://web.whatsapp.com",
    "gmail": "https://mail.google.com", "maps": "https://maps.google.com", "netflix": "https://www.netflix.com",
    "twitter": "https://x.com", "x": "https://x.com", "linkedin": "https://www.linkedin.com",
    "facebook": "https://www.facebook.com", "reddit": "https://www.reddit.com", "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com", "wikipedia": "https://www.wikipedia.org", "gemini": "https://gemini.google.com",
    "claude": "https://claude.ai", "spotify": "https://open.spotify.com", "drive": "https://drive.google.com",
    "telegram": "https://web.telegram.org", "stackoverflow": "https://stackoverflow.com",
}


@tool("open_website", "Open any website by name (youtube, chatgpt, github, instagram...) or URL, in the default "
      "browser or Edge/Chrome.", {"site": ("STRING", "Site name or URL"),
                                 "browser": ("STRING", "default, edge, chrome or firefox")}, ["site"], desktop=True)
def t_open_site(a, ctx):
    s = a["site"].strip()
    url = SITES.get(s.lower())
    if not url:
        url = s if re.match(r"^https?://", s) else ("https://" + s if "." in s and " " not in s else
                                                    "https://www.google.com/search?q=" + urllib.parse.quote(s))
    open_in_browser(url, a.get("browser", "default"))
    return "opened " + url


@tool("google_search_browser", "Open Google search results page in the browser for a query (visual search).",
      {"query": ("STRING", "query"), "browser": ("STRING", "default, edge or chrome")}, ["query"], desktop=True)
def t_gsearch(a, ctx):
    open_in_browser("https://www.google.com/search?q=" + urllib.parse.quote(a["query"]), a.get("browser", "default"))
    return "opened google results"


@tool("youtube_play", "Search YouTube and PLAY the best matching video/song directly.",
      {"query": ("STRING", "Song / video name"), "browser": ("STRING", "default, edge or chrome")}, ["query"],
      desktop=True)
def t_yt(a, ctx):
    q = a["query"]
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)
    try:
        ids = re.findall(r'"videoId":"([\w-]{11})"', _http(url))
        if ids:
            url = "https://www.youtube.com/watch?v=" + ids[0]
    except Exception:
        pass
    open_in_browser(url, a.get("browser", "default"))
    return "playing/opened " + url


def _ig_handle(saved, contact):
    """Saved contact ya bole hue naam se Instagram username nikalo (bina @)."""
    h = ((saved or {}).get("handles") or "").replace("instagram", "").replace("insta", "")
    m = re.search(r"@([\w.]{2,30})", h) or re.search(r"\b([A-Za-z0-9._]{2,30})\b", h)
    if m:
        return m.group(1)
    c = (contact or "").strip().lstrip("@")
    return c if re.fullmatch(r"[A-Za-z0-9._]{2,30}", c) and (contact or "").startswith("@") else ""


def _wa_number(phone):
    d = re.sub(r"\D", "", phone or "")
    if len(d) == 10:          # bina country code ka Indian number
        d = "91" + d
    return d


@tool("send_message", "Send a message to a contact on WhatsApp (default) or Instagram Direct using Microsoft Edge. "
      "The message must already be in the final language the receiver should read (translate first if the user "
      "asked for another language). Saved contacts with phone numbers are used automatically. User must already "
      "be logged in on the web version.", {"platform": ("STRING", "whatsapp or instagram"),
                                           "contact": ("STRING", "Contact name / username"),
                                           "message": ("STRING", "Final message text, in the target language")},
      desktop=True)
def t_send_message(a, ctx):
    plat, contact, msg = a["platform"].lower(), a["contact"], a["message"]
    mem = ctx.get("memory")
    saved = mem.find_contact(contact) if mem else None
    if "insta" in plat:
        handle = _ig_handle(saved, contact)
        sent = False
        if handle:       # seedha DM thread kholo (ig.me link) - search se zyada reliable
            open_in_browser(f"https://ig.me/m/{handle}", "edge")
            time.sleep(10)
            if _locate_click(ctx, "the message text input box at the bottom of the open chat (placeholder 'Message...')"):
                time.sleep(0.5)
                paste_text(msg)
                time.sleep(0.5)
                pyautogui.press("enter")
                sent = True
        if not sent:     # fallback: inbox > new message > search
            open_in_browser("https://www.instagram.com/direct/inbox/", "edge")
            time.sleep(9)
            if not _locate_click(ctx, "the 'New message' / compose (pencil-on-square) icon or the 'Send message' button"):
                return "FAILED: could not find New message button (is the user logged in to Instagram?)"
            time.sleep(2)
            paste_text(handle or contact)
            time.sleep(3)
            if not _locate_click(ctx, f"the first user result named or similar to '{contact}' in the new message dialog"):
                return f"FAILED: contact {contact} not found"
            time.sleep(1)
            _locate_click(ctx, "the 'Chat' or 'Next' button in the new message dialog")
            time.sleep(3)
            paste_text(msg)
            time.sleep(0.5)
            pyautogui.press("enter")
    else:
        num = _wa_number((saved or {}).get("phone", ""))
        if num:     # sabse reliable: direct chat link, message pehle se bhara hua
            open_in_browser(f"https://web.whatsapp.com/send?phone={num}&text=" + urllib.parse.quote(msg), "edge")
            time.sleep(15)
            pyautogui.press("enter")
        else:
            open_in_browser("https://web.whatsapp.com/", "edge")
            time.sleep(12)
            if not _locate_click(ctx, "the 'Search or start a new chat' search input box"):
                return "FAILED: WhatsApp search box not found (QR login needed?)"
            paste_text(contact)
            time.sleep(2.5)
            if not _locate_click(ctx, f"the first chat in the list named or similar to '{contact}'"):
                return f"FAILED: contact {contact} not found"
            time.sleep(1.5)
            paste_text(msg)
            time.sleep(0.5)
            pyautogui.press("enter")
    time.sleep(2)
    check = ctx["brain"].vision(screenshot_image(),
                                f"Was the message '{msg[:60]}' just sent to {contact}? Answer SENT or NOT SENT and "
                                "give the reason in one short line (e.g. login/QR needed, wrong number).")
    return f"to {contact} on {plat}: {check}"


# ------------------------------------------------------------------ apps
APPS = {
    "notepad": "notepad", "calculator": "calc", "calc": "calc", "paint": "mspaint", "cmd": "cmd",
    "command prompt": "cmd", "terminal": "wt", "powershell": "powershell", "explorer": "explorer",
    "file explorer": "explorer", "task manager": "taskmgr", "settings": "ms-settings:", "chrome": "chrome",
    "edge": "msedge", "microsoft edge": "msedge", "firefox": "firefox", "word": "winword", "excel": "excel",
    "powerpoint": "powerpnt", "vscode": "code", "vs code": "code", "visual studio code": "code",
    "spotify": "spotify", "whatsapp": "whatsapp:", "camera": "microsoft.windows.camera:",
    "control panel": "control", "snipping tool": "snippingtool", "clock": "ms-clock:", "store": "ms-windows-store:",
}
EXES = {"chrome": "chrome.exe", "edge": "msedge.exe", "microsoft edge": "msedge.exe", "firefox": "firefox.exe",
        "notepad": "notepad.exe", "calculator": "CalculatorApp.exe", "calc": "CalculatorApp.exe",
        "vscode": "Code.exe", "vs code": "Code.exe", "word": "WINWORD.EXE", "excel": "EXCEL.EXE",
        "powerpoint": "POWERPNT.EXE", "spotify": "Spotify.exe", "paint": "mspaint.exe", "whatsapp": "WhatsApp.exe",
        "task manager": "Taskmgr.exe", "cmd": "cmd.exe", "terminal": "WindowsTerminal.exe"}


@tool("open_app", "Open any installed Windows application by name.", {"name": ("STRING", "App name")},
      desktop=True)
def t_open_app(a, ctx):
    key = a["name"].lower().strip()
    if key in APPS:
        _start(APPS[key])
        return "opened " + key
    pyautogui.press("win")
    time.sleep(1.0)
    paste_text(a["name"])
    time.sleep(1.2)
    pyautogui.press("enter")
    return "launched via Windows search: " + a["name"]


@tool("close_app", "Close / kill a running application by name.", {"name": ("STRING", "App name")}, desktop=True)
def t_close_app(a, ctx):
    n = a["name"].lower().strip()
    exe = EXES.get(n) or (n if n.endswith(".exe") else n.replace(" ", "") + ".exe")
    r = subprocess.run(["taskkill", "/IM", exe, "/F"], capture_output=True, text=True, creationflags=NOWIN)
    return (r.stdout or r.stderr).strip()[:200]


@tool("open_explorer", "Open Windows File Explorer (optionally at a folder).",
      {"path": ("STRING", "Folder path/alias like downloads, or empty")}, required=[], desktop=True)
def t_explorer(a, ctx):
    p = a.get("path")
    subprocess.Popen(["explorer.exe", resolve_path(p)] if p else ["explorer.exe"], creationflags=NOWIN)
    return "explorer opened"


# ------------------------------------------------------------------ keyboard / mouse / screen
@tool("type_text", "Type text into the currently focused window (supports Hindi/Unicode).",
      {"text": ("STRING", "Text to type"), "press_enter": ("BOOLEAN", "Press Enter afterwards")}, ["text"],
      desktop=True)
def t_type(a, ctx):
    paste_text(a["text"])
    if a.get("press_enter"):
        pyautogui.press("enter")
    return "typed"


@tool("press_keys", "Press a keyboard shortcut or key, e.g. ['ctrl','c'], ['alt','tab'], ['win','d'], ['enter'].",
      {"keys": ("ARRAY", "Key names in order")}, desktop=True)
def t_keys(a, ctx):
    ks = [str(k).lower() for k in a["keys"]]
    pyautogui.hotkey(*ks) if len(ks) > 1 else pyautogui.press(ks[0])
    return "pressed " + "+".join(ks)


@tool("scroll", "Scroll the active window. Negative = down, positive = up (e.g. -600).",
      {"amount": ("NUMBER", "scroll amount")}, desktop=True)
def t_scroll(a, ctx):
    pyautogui.scroll(int(a["amount"]))
    return "scrolled"


@tool("click_at", "Click at a relative screen position (x,y each 0..1). Prefer click_on_screen.",
      {"x": ("NUMBER", "0..1"), "y": ("NUMBER", "0..1"), "double": ("BOOLEAN", "double click")}, ["x", "y"],
      desktop=True)
def t_click(a, ctx):
    sw, sh = pyautogui.size()
    f = pyautogui.doubleClick if a.get("double") else pyautogui.click
    f(int(float(a["x"]) * sw), int(float(a["y"]) * sh), duration=0.4)
    return "clicked"


@tool("click_on_screen", "Find a UI element on screen by description using vision and click it.",
      {"description": ("STRING", "e.g. 'blue Sign in button'"), "double": ("BOOLEAN", "double click")},
      ["description"], desktop=True)
def t_click_desc(a, ctx):
    sw, sh = pyautogui.size()
    pos = ctx["brain"].locate(screenshot_image(), a["description"])
    if not pos:
        return "element not found on screen"
    f = pyautogui.doubleClick if a.get("double") else pyautogui.click
    f(int(pos[0] * sw), int(pos[1] * sh), duration=0.4)
    return "clicked " + a["description"]


@tool("look_at_screen", "Capture the screen and analyse it with vision: describe, read text/errors, answer "
      "questions about what is visible.", {"question": ("STRING", "What to find out from the screen")},
      desktop=True)
def t_look(a, ctx):
    time.sleep(0.4)
    return ctx["brain"].vision(screenshot_image(), a.get("question", "Describe the screen."))


@tool("take_screenshot", "Save a screenshot to Pictures/ULTRON.", desktop=True)
def t_shot(a, ctx):
    folder = os.path.join(_known_folder("Pictures"), "ULTRON")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, datetime.now().strftime("shot_%Y%m%d_%H%M%S.png"))
    time.sleep(0.4)
    pyautogui.screenshot().save(path)
    return "saved " + path


@tool("clipboard", "Read or set the clipboard text.", {"action": ("STRING", "get or set"),
                                                       "text": ("STRING", "text for set")}, ["action"])
def t_clip(a, ctx):
    if a["action"] == "set":
        pyperclip.copy(a.get("text", ""))
        return "clipboard set"
    return pyperclip.paste()[:3000]


@tool("wait", "Pause for some seconds (max 10).", {"seconds": ("NUMBER", "seconds")})
def t_wait(a, ctx):
    time.sleep(min(float(a["seconds"]), 10))
    return "waited"


# ------------------------------------------------------------------ system
@tool("volume", "Control system volume.", {"mode": ("STRING", "up, down, mute, or set"),
                                          "value": ("NUMBER", "0-100 for set")}, ["mode"])
def t_volume(a, ctx):
    m = a["mode"]
    if m == "mute":
        pyautogui.press("volumemute")
    elif m in ("up", "down"):
        for _ in range(5):
            pyautogui.press("volume" + m, _pause=False)
    elif m == "set":
        for _ in range(50):
            pyautogui.press("volumedown", _pause=False)
        for _ in range(int(max(0, min(100, float(a.get("value", 50)))) / 2)):
            pyautogui.press("volumeup", _pause=False)
    return "volume " + m


@tool("brightness", "Set screen brightness 0-100.", {"value": ("NUMBER", "0-100")})
def t_bright(a, ctx):
    import screen_brightness_control as sbc
    sbc.set_brightness(int(max(0, min(100, float(a["value"])))))
    return "brightness set"


@tool("toggle_radio", "Turn Wi-Fi on/off, or open Bluetooth settings.",
      {"kind": ("STRING", "wifi or bluetooth"), "state": ("STRING", "on or off")}, desktop=True)
def t_radio(a, ctx):
    if a["kind"].lower() == "wifi":
        st = "enabled" if a["state"].lower() == "on" else "disabled"
        r = subprocess.run(["netsh", "interface", "set", "interface", "name=Wi-Fi", f"admin={st}"],
                           capture_output=True, text=True, creationflags=NOWIN)
        if r.returncode == 0:
            return "wifi " + st
        _start("ms-settings:network-wifi")
        return "Needs admin rights; opened Wi-Fi settings instead. Use click_on_screen on the toggle if asked."
    _start("ms-settings:bluetooth")
    return "Opened Bluetooth settings. Use click_on_screen on the toggle to flip it."


@tool("power", "Power actions: lock, sleep, restart, shutdown, logoff, cancel. Restart/shutdown have a 30 sec "
      "delay and can be cancelled.", {"action": ("STRING", "lock|sleep|restart|shutdown|logoff|cancel")})
def t_power(a, ctx):
    act = a["action"].lower()
    if act == "lock":
        ctypes.windll.user32.LockWorkStation()
    elif act == "sleep":
        subprocess.Popen("rundll32.exe powrprof.dll,SetSuspendState 0,1,0", creationflags=NOWIN)
    elif act == "restart":
        subprocess.run(["shutdown", "/r", "/t", "30"], creationflags=NOWIN)
        return "restart in 30 seconds; tell user they can say cancel"
    elif act == "shutdown":
        subprocess.run(["shutdown", "/s", "/t", "30"], creationflags=NOWIN)
        return "shutdown in 30 seconds; tell user they can say cancel"
    elif act == "logoff":
        subprocess.run(["shutdown", "/l"], creationflags=NOWIN)
    elif act == "cancel":
        subprocess.run(["shutdown", "/a"], creationflags=NOWIN)
        return "pending shutdown cancelled"
    return "done " + act


# ------------------------------------------------------------------ files
@tool("create_folder", "Create a folder (path or alias like desktop/new).", {"path": ("STRING", "path")})
def t_mkdir(a, ctx):
    p = resolve_path(a["path"])
    os.makedirs(p, exist_ok=True)
    return "created " + p


@tool("create_file", "Create/overwrite a text file with content.", {"path": ("STRING", "path"),
                                                                    "content": ("STRING", "file content")})
def t_mkfile(a, ctx):
    p = resolve_path(a["path"])
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(a["content"])
    return "written " + p


@tool("read_file", "Read a text file.", {"path": ("STRING", "path")})
def t_read(a, ctx):
    with open(resolve_path(a["path"]), "r", encoding="utf-8", errors="ignore") as f:
        return f.read(5000)


@tool("list_folder", "List files in a folder.", {"path": ("STRING", "path or alias")})
def t_ls(a, ctx):
    p = resolve_path(a["path"])
    return p + ": " + ", ".join(sorted(os.listdir(p))[:80])


@tool("move_file", "Move or rename a file/folder.", {"source": ("STRING", "from"), "destination": ("STRING", "to")})
def t_mv(a, ctx):
    s, d = resolve_path(a["source"]), resolve_path(a["destination"])
    os.makedirs(os.path.dirname(d), exist_ok=True)
    shutil.move(s, d)
    return f"moved to {d}"


@tool("delete_file", "Delete a file/folder (goes to Recycle Bin).", {"path": ("STRING", "path")})
def t_rm(a, ctx):
    from send2trash import send2trash
    p = resolve_path(a["path"])
    send2trash(p)
    return "moved to recycle bin: " + p


CATS = {"Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"},
        "Videos": {".mp4", ".mkv", ".avi", ".mov"}, "Music": {".mp3", ".wav", ".flac", ".m4a"},
        "Documents": {".pdf", ".doc", ".docx", ".txt", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"}, "Installers": {".exe", ".msi"},
        "Code": {".py", ".js", ".html", ".css", ".java", ".cpp", ".json"}}


@tool("organize_folder", "Organize files in a folder into subfolders by type (Images, Documents, ...).",
      {"path": ("STRING", "folder path or alias like downloads")})
def t_org(a, ctx):
    root = resolve_path(a["path"])
    n = 0
    for f in os.listdir(root):
        src = os.path.join(root, f)
        if not os.path.isfile(src):
            continue
        ext = os.path.splitext(f)[1].lower()
        cat = next((c for c, e in CATS.items() if ext in e), "Others")
        dst_dir = os.path.join(root, cat)
        os.makedirs(dst_dir, exist_ok=True)
        dst = os.path.join(dst_dir, f)
        if os.path.exists(dst):
            dst = os.path.join(dst_dir, f"{int(time.time())}_{f}")
        shutil.move(src, dst)
        n += 1
    return f"organized {n} files in {root}"


# ------------------------------------------------------------------ memory
@tool("remember", "Save something in the user's long-term memory. Use important=true when the user says it is "
      "important / yaad rakhna / remember this.", {"text": ("STRING", "The fact, in one clear sentence"),
                                                   "important": ("BOOLEAN", "mark as important"),
                                                   "kind": ("STRING", "fact, preference or task")}, ["text"])
def t_remember(a, ctx):
    it = ctx["memory"].add(a["text"], bool(a.get("important")), a.get("kind") or "fact")
    return "saved" + (" (marked IMPORTANT)" if it and it["important"] else "") if it else "nothing to save"


@tool("save_contact", "Save or update a person (friend/family) with optional phone number and social handle.",
      {"name": ("STRING", "Person's name"), "phone": ("STRING", "Phone number with country code if known"),
       "handles": ("STRING", "Instagram username, e.g. @pallav.m (no spaces)"), "note": ("STRING", "relation or note"),
       "important": ("BOOLEAN", "mark important")}, ["name"])
def t_contact(a, ctx):
    old = ctx["memory"].find_contact(a["name"])
    note = a.get("note")
    text = f"{a['name']}: {note}" if note else (old["text"] if old else f"{a['name']}: contact")
    ctx["memory"].add(text, bool(a.get("important")), "contact", name=a["name"],
                      phone=a.get("phone", ""), handles=a.get("handles", ""))
    return "contact saved: " + a["name"]


@tool("recall", "Search saved memories (blank query = list the most important ones).",
      {"query": ("STRING", "keywords")}, required=[])
def t_recall(a, ctx):
    res = ctx["memory"].search(a.get("query", ""))
    return "\n".join(ctx["memory"].fmt(i) for i in res) or "nothing found"


@tool("forget", "Delete memories matching some text or a contact name.", {"query": ("STRING", "text or name")})
def t_forget(a, ctx):
    return f"forgot {ctx['memory'].forget(a['query'])} item(s)"


# ------------------------------------------------------------------ more control
@tool("mouse", "Low-level mouse control at relative screen coordinates (0..1): move, click, right_click, "
      "double_click, middle_click, drag (needs to_x/to_y).",
      {"action": ("STRING", "move|click|right_click|double_click|middle_click|drag"),
       "x": ("NUMBER", "0..1"), "y": ("NUMBER", "0..1"),
       "to_x": ("NUMBER", "0..1, drag only"), "to_y": ("NUMBER", "0..1, drag only")}, ["action", "x", "y"],
      desktop=True)
def t_mouse(a, ctx):
    sw, sh = pyautogui.size()
    x, y = int(float(a["x"]) * sw), int(float(a["y"]) * sh)
    act = a["action"].lower()
    if act == "move":
        pyautogui.moveTo(x, y, duration=0.4)
    elif act == "right_click":
        pyautogui.rightClick(x, y)
    elif act == "double_click":
        pyautogui.doubleClick(x, y)
    elif act == "middle_click":
        pyautogui.middleClick(x, y)
    elif act == "drag":
        pyautogui.moveTo(x, y, duration=0.3)
        pyautogui.dragTo(int(float(a["to_x"]) * sw), int(float(a["to_y"]) * sh), duration=0.6, button="left")
    else:
        pyautogui.click(x, y, duration=0.3)
    return f"mouse {act} done"


@tool("media_control", "Control media playback: playpause, next, previous, stop.",
      {"action": ("STRING", "playpause|next|previous|stop")})
def t_media(a, ctx):
    k = {"playpause": "playpause", "next": "nexttrack", "previous": "prevtrack", "stop": "stop"}.get(
        a["action"].lower(), "playpause")
    pyautogui.press(k)
    return "media " + k


SHELL_BLOCK = re.compile(
    r"(format[\s-]+[a-z]:|format-volume|diskpart|bcdedit|cipher\s+/w|vssadmin|reg\s+delete|net\s+user|"
    r"set-mppreference|stop-computer|restart-computer|shutdown|"
    r"(remove-item|\brm\b|\bdel\b|\brd\b|rmdir|takeown|icacls)[^\n]*(c:\\windows|system32|c:\\\*|c:\\?\s*$|"
    r"c:\\users\\?\s*$|c:\\program))", re.I)


@tool("run_command", "Run a PowerShell command on this PC and return its output (for things other tools cannot do: "
      "ipconfig, installed apps, ping, file searches, git...). Not for shutdown or destructive commands.",
      {"command": ("STRING", "PowerShell command")})
def t_shell(a, ctx):
    if not ctx["cfg"].get("allow_shell", True):
        return "Shell access is disabled in settings."
    cmd = a["command"]
    if SHELL_BLOCK.search(cmd):
        return "Blocked: this command looks destructive. Refuse politely and offer a safer alternative."
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                       capture_output=True, text=True, timeout=25, creationflags=NOWIN,
                       encoding="utf-8", errors="ignore")
    return ((r.stdout or "") + (r.stderr or "")).strip()[:3000] or "done (no output)"


# ------------------------------------------------------------------ HUD control
@tool("hud_control", "Control the ULTRON HUD window / assistant: minimize (go to background), restore, show_desktop, "
      "switch_theme_ultron, switch_theme_jarvis, exit.", {"command": ("STRING", "one of the listed commands")})
def t_hud(a, ctx):
    c = a["command"].lower()
    if c == "show_desktop":
        ctx["ui"]("minimize")
        time.sleep(0.7)
        pyautogui.hotkey("win", "d")
    elif c in ("minimize", "restore", "exit"):
        ctx["ui"](c)
    elif c.startswith("switch_theme_"):
        ctx["ui"]("theme:" + c.split("_")[-1].upper())
    return "ok " + c
