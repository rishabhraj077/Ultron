"""Persistent memory: facts, contacts, preferences. 'important' wale hamesha AI ke prompt mein jaate hain."""
import json
import os
import threading
import time

from core.config import APP_DIR

MEM_FILE = os.path.join(APP_DIR, "memory.json")
KINDS = ("fact", "contact", "preference", "task")
MAX_PROMPT_CHARS = 5000


class Memory:
    def __init__(self, path=MEM_FILE):
        self.path = path
        self.lock = threading.RLock()
        self.items = []
        self._next = 1
        self._load()

    # ------------------------------------------------------------ io
    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.items = json.load(f)
            self._next = max([i.get("id", 0) for i in self.items] + [0]) + 1
        except Exception:
            self.items = []

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.items, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)
        except Exception:
            pass

    # ------------------------------------------------------------ api
    def add(self, text, important=False, kind="fact", name="", phone="", handles=""):
        text = (text or "").strip()
        if not text and not name:
            return None
        kind = kind if kind in KINDS else "fact"
        with self.lock:
            # duplicate / update: same contact name ya same text
            for it in self.items:
                same_contact = kind == "contact" and it["kind"] == "contact" and name and \
                    it.get("name", "").lower() == name.lower()
                if same_contact or it["text"].lower() == text.lower():
                    it["text"] = text or it["text"]
                    it["important"] = bool(important or it.get("important"))
                    if phone:
                        it["phone"] = phone
                    if handles:
                        it["handles"] = handles
                    self._save()
                    return it
            it = dict(id=self._next, text=text, kind=kind, important=bool(important),
                      name=name, phone=phone, handles=handles, created=int(time.time()))
            self._next += 1
            self.items.append(it)
            self._save()
            return it

    def set_important(self, item_id, value=True):
        with self.lock:
            for it in self.items:
                if it["id"] == item_id:
                    it["important"] = bool(value)
                    self._save()
                    return True
        return False

    def remove(self, item_id):
        with self.lock:
            n = len(self.items)
            self.items = [i for i in self.items if i["id"] != item_id]
            self._save()
            return len(self.items) < n

    def forget(self, query):
        """Text/naam match karke delete. Returns count."""
        q = (query or "").strip().lower()
        if not q:
            return 0
        with self.lock:
            keep = [i for i in self.items if q not in i["text"].lower() and q not in i.get("name", "").lower()]
            n = len(self.items) - len(keep)
            self.items = keep
            if n:
                self._save()
            return n

    def search(self, query="", limit=15):
        q = (query or "").strip().lower()
        with self.lock:
            if not q:
                res = sorted(self.items, key=lambda i: (not i["important"], -i["created"]))
            else:
                words = [w for w in q.split() if len(w) > 1] or [q]
                res = [i for i in self.items
                       if any(w in (i["text"] + " " + i.get("name", "") + " " + i.get("handles", "")).lower()
                              for w in words)]
            return res[:limit]

    def find_contact(self, name):
        n = (name or "").strip().lower()
        with self.lock:
            for it in self.items:
                if it["kind"] == "contact" and n and (n == it.get("name", "").lower() or
                                                     n in it.get("name", "").lower()):
                    return it
        return None

    def all(self):
        with self.lock:
            return sorted(self.items, key=lambda i: (not i["important"], -i["created"]))

    # ------------------------------------------------------------ prompt
    @staticmethod
    def fmt(it):
        star = "[IMPORTANT] " if it["important"] else ""
        extra = ""
        if it["kind"] == "contact":
            extra = f" (contact: {it.get('name', '')}" + (f", phone {it['phone']}" if it.get("phone") else "") + \
                    (f", {it['handles']}" if it.get("handles") else "") + ")"
        return f"#{it['id']} {star}{it['text']}{extra}"

    def prompt_block(self):
        items = self.all()
        if not items:
            return "(no saved memories yet)"
        lines, used = [], 0
        for it in items:
            line = "- " + self.fmt(it)
            if used + len(line) > MAX_PROMPT_CHARS:
                lines.append("- ... more memories exist; use the recall tool to search them.")
                break
            lines.append(line)
            used += len(line)
        return "\n".join(lines)
