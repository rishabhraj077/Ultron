import asyncio
import os
import queue
import re
import tempfile
import time
import uuid
from datetime import datetime

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import speech_recognition as sr
from PyQt5.QtCore import QThread, pyqtSignal

from core import actions
from core.brain import Brain
from core.memory import Memory
from ui.themes import THEMES

DEVANAGARI = re.compile(r"[ऀ-ॿ]")

# text ki script dekh ke sahi bhasha ki awaaz (Japanese reply -> Japanese voice, etc.)
SCRIPT_VOICES = [
    (re.compile(r"[぀-ヿ]"), "ja-JP-KeitaNeural"),
    (re.compile(r"[가-힯]"), "ko-KR-InJoonNeural"),
    (re.compile(r"[一-鿿]"), "zh-CN-YunxiNeural"),
    (re.compile(r"[؀-ۿ]"), "ar-SA-HamedNeural"),
    (re.compile(r"[Ѐ-ӿ]"), "ru-RU-DmitryNeural"),
    (DEVANAGARI, "hi-IN-MadhurNeural"),
]


class Assistant(QThread):
    state = pyqtSignal(str)            # idle / listening / thinking / speaking / muted
    log = pyqtSignal(str, str)         # role, text
    ui_cmd = pyqtSignal(str)           # minimize / restore / theme:X / exit
    greeted = pyqtSignal()             # boot greeting poori ho gayi

    def __init__(self, cfg, boot=False):
        super().__init__()
        self.cfg = cfg
        self.boot = boot
        self.memory = Memory()
        self.brain = Brain(cfg, self.memory)
        self.brain.event = lambda m: self.log.emit("system", m)     # failover notice HUD mein
        self.q = queue.Queue()
        self.running = True
        self.rec = sr.Recognizer()
        self.rec.pause_threshold = 0.8
        self.rec.dynamic_energy_threshold = True
        self._mixer_ok = False
        self.hud_on = True

    # ------------------------------------------------------------------ public
    def update_config(self, cfg):
        self.cfg = cfg
        self.brain.reload(cfg)

    @property
    def muted(self):
        return bool(self.cfg.get("mic_muted"))

    def submit_text(self, text):
        self.q.put(text)

    def stop(self):
        self.running = False

    # ------------------------------------------------------------------ TTS
    def say(self, text, speak=True):
        if not text:
            return
        self.log.emit("assistant", text)
        if speak:
            self.state.emit("speaking")
            self._tts(text)
        self.state.emit("idle")

    def _voice_for(self, text):
        for rx, v in SCRIPT_VOICES:
            if rx.search(text):
                return v
        return self.cfg.get("voice_" + self.cfg["theme"], "en-GB-RyanNeural")

    def _tts(self, text):
        theme = THEMES[self.cfg["theme"]]
        voice = self._voice_for(text)
        path = os.path.join(tempfile.gettempdir(), f"jv_{uuid.uuid4().hex}.mp3")
        try:
            import edge_tts

            async def go():
                await edge_tts.Communicate(text, voice, rate=theme["tts_rate"],
                                           pitch=theme["tts_pitch"]).save(path)
            asyncio.run(go())
            import pygame
            if not self._mixer_ok:
                pygame.mixer.init()
                self._mixer_ok = True
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.05)
            pygame.mixer.music.unload()
        except Exception:
            self._tts_offline(text)
        finally:
            try:
                os.remove(path)
            except Exception:
                pass
        time.sleep(0.25)

    def _tts_offline(self, text):
        try:
            import pyttsx3
            e = pyttsx3.init()
            e.say(text)
            e.runAndWait()
        except Exception:
            pass

    # ------------------------------------------------------------------ STT
    def _wake_words(self):
        raw = self.cfg.get("wake_" + self.cfg["theme"], "ultron")
        return [w.strip().lower() for w in raw.split(",") if w.strip()]

    def _recognize(self, audio):
        try:
            return self.rec.recognize_google(audio, language=self.cfg.get("language", "hi-IN")).strip()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError:
            self.log.emit("system", "Speech service offline hai (internet check karo).")
            time.sleep(2)
            return ""
        except Exception:
            return ""

    def _hear(self, src, timeout=2, limit=8):
        """Already-khule mic se ek phrase sunta hai (mic baar-baar reopen nahi hota -> koi shabd miss nahi)."""
        try:
            audio = self.rec.listen(src, timeout=timeout, phrase_time_limit=limit)
        except sr.WaitTimeoutError:
            return ""
        return self._recognize(audio)

    @staticmethod
    def _flush(src):
        """Bolne ke dauraan jama hui apni hi awaaz mic buffer se hata do."""
        try:
            st = src.stream.pyaudio_stream
            n = st.get_read_available()
            if n:
                st.read(n, exception_on_overflow=False)
        except Exception:
            pass

    # ------------------------------------------------------------------ flow
    def greet(self):
        c = self.cfg
        h = datetime.now().hour
        tod = "morning" if h < 12 else "afternoon" if h < 17 else "evening"
        g = c["greeting"].replace("{name}", c["user_name"]).replace("{time}", tod)
        self.say(f"{g} {c['opening_boot'] if self.boot else c['opening']}")

    def _drain(self):
        """Text box se aaye commands chalao. True agar kuch chala."""
        did = False
        while True:
            try:
                txt = self.q.get_nowait()
            except queue.Empty:
                return did
            self._safe_handle(txt)
            did = True

    def _safe_handle(self, text):
        try:
            self.handle(text)
        except Exception as e:
            self.log.emit("system", f"Error: {str(e)[:150]}")
            self.state.emit("idle")

    def run(self):
        time.sleep(6.0 if self.boot else 1.0)   # boot par audio/internet ready hone ka time
        self.greet()
        self.greeted.emit()
        warned = False
        while self.running:
            if self._drain():
                continue
            if self.muted:
                self.state.emit("muted")
                time.sleep(0.3)
                continue
            try:
                with sr.Microphone() as src:
                    self.rec.adjust_for_ambient_noise(src, duration=0.8)
                    warned = False
                    self.state.emit("idle")
                    self._mic_loop(src)
            except (OSError, AttributeError):
                if not warned:
                    self.log.emit("system", "Microphone nahi mila ya busy hai. Text box se command do; "
                                            "mic milte hi apne aap chalu ho jayega.")
                    warned = True
                time.sleep(4)
            except Exception as e:
                self.log.emit("system", f"Mic error: {str(e)[:120]}")
                time.sleep(2)

    def _mic_loop(self, src):
        while self.running and not self.muted:
            if self._drain():
                self._flush(src)
                continue
            heard = self._hear(src, timeout=2, limit=8)
            if not heard:
                continue
            low = heard.lower()
            wake = next((w for w in self._wake_words() if w in low), None)
            if not wake:
                continue
            cmd = re.sub(r"^(hey|hi|ok|okay|हे)\s+", "", low.split(wake, 1)[1]).strip(" ,.!?")
            if not cmd:
                self.say(f"Yes {self.cfg['honorific']}?")
                self._flush(src)
                self.state.emit("listening")
                cmd = self._hear(src, timeout=7, limit=12)
            if cmd:
                self._safe_handle(cmd)
                self._flush(src)
                # follow-up: 5 sec tak bina wake word ke agla command
                for _ in range(4):
                    if self.muted or not self.running:
                        break
                    self.state.emit("listening")
                    more = self._hear(src, timeout=5, limit=10)
                    if not more:
                        break
                    self._safe_handle(more)
                    self._flush(src)
            self.state.emit("idle")

    # sirf offline safety-net: ye 4 commands bina internet/API ke bhi chalte hain
    LOCAL = {
        "minimize": ("minimize", "minimise", "chhota kar", "छोटा", "background mein jao", "hide hud"),
        "restore": ("open hud", "show hud", "hud kholo", "wapas aao", "screen par aao"),
        "desktop": ("show desktop", "desktop dikhao", "desktop dikha"),
        "exit": ("shutdown jarvis", "exit jarvis", "band ho jao", "quit assistant", "shutdown ultron", "exit ultron"),
    }

    def _ui(self, cmd):
        if cmd in ("minimize", "hide"):
            self.hud_on = False
        elif cmd == "restore":
            self.hud_on = True
        self.ui_cmd.emit(cmd)

    def _exec(self, name, args):
        # dusre apps par kaam karne se pehle HUD background mein (warna fullscreen HUD upar rahega)
        if name in actions.DESKTOP and self.hud_on:
            self._ui("minimize")
            time.sleep(0.9)
        self.state.emit("thinking")
        self.log.emit("system", f"> {name} {args}"[:160])
        ctx = dict(brain=self.brain, say=self.say, ui=self._ui, memory=self.memory, cfg=self.cfg)
        return actions.run_tool(name, args, ctx)

    def handle(self, text):
        self.log.emit("user", text)
        low = text.lower()
        if any(k in low for k in self.LOCAL["exit"]):
            self.say("Shutting down. Goodbye.")
            self._ui("exit")
            return
        if any(k in low for k in self.LOCAL["desktop"]):
            self.say("Desktop dikha raha hoon.")
            self._ui("minimize")
            time.sleep(0.7)
            actions.pyautogui.hotkey("win", "d")
            return
        if any(k in low for k in self.LOCAL["restore"]):
            self._ui("restore")
            self.say("HUD active.")
            return
        if any(k in low for k in self.LOCAL["minimize"]):
            self.say("Background mein ja raha hoon. Bulane ke liye bas Ultron bolna.")
            self._ui("minimize")
            return
        self.state.emit("thinking")
        persona = THEMES[self.cfg["theme"]]["persona"]
        reply = self.brain.chat(text, persona, self._exec, lambda t: self.say(t))
        if reply:
            self.say(reply)
        else:
            self.state.emit("idle")
