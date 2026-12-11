"""Kisi bhi AI ka API: Gemini (SDK), OpenAI-compatible (OpenAI, OpenRouter, Groq, DeepSeek, Mistral, xAI, Ollama,
LM Studio, custom URL...) aur Anthropic (Claude). Sab ek jaisa interface dete hain:

    chat(system, history, text, image, decls, executor, on_text, max_steps) -> final text
    complete(prompt, image=None, json_mode=False) -> text
    test() -> (ok, message)        list_models() -> [ids]
"""
import base64
import io
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36 JARVIS"

# label, kind, base url, default model, needs key, key-link
PRESETS = {
    "gemini":     dict(label="Google Gemini", kind="gemini", base="", model="gemini-3.8-flash", key=True,
                       link="https://aistudio.google.com/apikey"),
    "openai":     dict(label="OpenAI (ChatGPT)", kind="openai", base="https://api.openai.com/v1",
                       model="gpt-4o-mini", key=True, link="https://platform.openai.com/api-keys"),
    "anthropic":  dict(label="Anthropic (Claude)", kind="anthropic", base="https://api.anthropic.com/v1",
                       model="claude-sonnet-5-5", key=True, link="https://console.anthropic.com/settings/keys"),
    "openrouter": dict(label="OpenRouter (saare models)", kind="openai", base="https://openrouter.ai/api/v1",
                       model="openai/gpt-4o-mini", key=True, link="https://openrouter.ai/keys"),
    "groq":       dict(label="Groq (tez, free tier)", kind="openai", base="https://api.groq.com/openai/v1",
                       model="llama-3.3-70b-versatile", key=True, link="https://console.groq.com/keys"),
    "deepseek":   dict(label="DeepSeek", kind="openai", base="https://api.deepseek.com/v1",
                       model="deepseek-chat", key=True, link="https://platform.deepseek.com/api_keys"),
    "mistral":    dict(label="Mistral", kind="openai", base="https://api.mistral.ai/v1",
                       model="mistral-small-latest", key=True, link="https://console.mistral.ai/api-keys"),
    "xai":        dict(label="xAI (Grok)", kind="openai", base="https://api.x.ai/v1",
                       model="grok-3-mini", key=True, link="https://console.x.ai"),
    "ollama":     dict(label="Ollama (local, bina key)", kind="openai", base="http://localhost:11434/v1",
                       model="llama3.1", key=False, link="https://ollama.com"),
    "custom":     dict(label="Custom (OpenAI-compatible URL)", kind="openai", base="http://localhost:1234/v1",
                       model="", key=False, link=""),
}
GEMINI_FALLBACKS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.5-flash"]
GONE = ("not found", "404", "no longer available", "not supported", "deprecated", "not exist", "unsupported model")


class ProviderError(Exception):
    pass


def png_bytes(img, max_w=1600):
    if img.width > max_w:
        img = img.resize((max_w, int(img.height * max_w / img.width)))
    b = io.BytesIO()
    img.save(b, format="PNG")
    return b.getvalue()


def to_schema(s):
    """Gemini-style (UPPERCASE types) -> standard JSON schema."""
    if not s:
        return {"type": "object", "properties": {}}
    props = {}
    for k, v in (s.get("properties") or {}).items():
        t = str(v.get("type", "STRING")).lower()
        if t == "array":
            props[k] = {"type": "array", "items": {"type": "string"}, "description": v.get("description", "")}
        else:
            props[k] = {"type": t, "description": v.get("description", "")}
    return {"type": "object", "properties": props, "required": list(s.get("required") or [])}


def http_json(method, url, headers=None, body=None, timeout=90):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    h = {"Content-Type": "application/json", "User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore")
        msg = raw
        try:
            j = json.loads(raw)
            err = j.get("error", j)
            msg = err.get("message") if isinstance(err, dict) else str(err)
        except Exception:
            pass
        raise ProviderError(f"HTTP {e.code}: {str(msg)[:300]}")
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
        raise ProviderError("connection: " + str(getattr(e, "reason", e))[:200])


def pretty(e):
    m = str(e)
    low = m.lower()
    if any(x in low for x in ("401", "403", "invalid api key", "incorrect api key", "api key not valid",
                              "permission_denied", "unauthorized", "authentication")):
        return "API key galat hai ya is model ki permission nahi. Key check karo. (" + m[:90] + ")"
    if "429" in m or "quota" in low or "rate limit" in low or "resource_exhausted" in low or "insufficient" in low:
        return "Quota / credit khatam ya rate limit. Thodi der baad try karo ya account mein credit dekho."
    if any(g in low for g in GONE):
        return "Ye model nahi mila. Menu mein FETCH MODELS dabao aur list se model chuno. (" + m[:90] + ")"
    if "connection" in low or "timed out" in low or "getaddrinfo" in low:
        return "Connection nahi ho paya (internet ya base URL check karo). " + m[:90]
    return m[:200]


class Base:
    kind = ""
    grounded = False          # kya provider ka apna web-search hai

    def __init__(self, cfg, preset, key=None, idx=0):
        self.preset = preset
        self.p = PRESETS[preset]
        self.idx = idx
        self.key = (key if key is not None else (split_keys((cfg.get("api_keys") or {}).get(preset, "")) or [""])[0]).strip()
        self.model = ((cfg.get("models") or {}).get(preset) or self.p["model"]).strip()
        self.base = ((cfg.get("base_urls") or {}).get(preset) or self.p["base"]).strip().rstrip("/")
        self.cfg = cfg
        self.no_tools = False

    @property
    def ready(self):
        return (not self.p["key"]) or bool(self.key)

    @property
    def name(self):
        return self.p["label"].split(" (")[0] + (f" #{self.idx + 1}" if self.idx else "")

    def test(self):
        if not self.ready:
            return False, "API key khali hai."
        if not self.model:
            return False, "Model ka naam likho (ya FETCH MODELS dabao)."
        try:
            r = self.complete("Reply with the single word: OK")
            return True, f"Connected ({self.model}). AI ne jawab diya: {(r or 'OK').strip()[:40]}"
        except Exception as e:
            return False, pretty(e)


# ====================================================================== OpenAI-compatible
class OpenAICompat(Base):
    kind = "openai"

    def _hdr(self):
        h = {"Authorization": "Bearer " + self.key} if self.key else {}
        if self.preset == "openrouter":
            h["X-Title"] = "JARVIS"
        return h

    def _post(self, body):
        return http_json("POST", self.base + "/chat/completions", self._hdr(), body)

    @staticmethod
    def _user(text, image):
        if image is None:
            return {"role": "user", "content": text}
        b64 = base64.b64encode(png_bytes(image)).decode()
        return {"role": "user", "content": [{"type": "text", "text": text},
                                            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}

    def chat(self, system, history, text, image, decls, executor, on_text, max_steps=10):
        msgs = [{"role": "system", "content": system}]
        msgs += [{"role": h["role"], "content": h["text"]} for h in history]
        msgs.append(self._user(text, image))
        tools = [{"type": "function", "function": {"name": d["name"], "description": d["description"],
                                                   "parameters": to_schema(d["parameters"])}} for d in decls]
        final = ""
        for _ in range(max_steps):
            body = {"model": self.model, "messages": msgs}
            if tools and not self.no_tools:
                body["tools"] = tools
            try:
                resp = self._post(body)
            except ProviderError as e:
                if "tool" in str(e).lower() and not self.no_tools:     # model tools support nahi karta
                    self.no_tools = True
                    on_text("Is model mein tool-calling nahi hai, sirf baat-cheet chalegi.")
                    continue
                raise
            msg = (resp.get("choices") or [{}])[0].get("message") or {}
            calls = msg.get("tool_calls") or []
            content = (msg.get("content") or "").strip()
            if not calls:
                final = content
                break
            if content:
                on_text(content)
            msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for c in calls:
                fn = c.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    args = {}
                out = executor(fn.get("name", ""), args if isinstance(args, dict) else {})
                msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": str(out)})
        return final

    def complete(self, prompt, image=None, json_mode=False):
        body = {"model": self.model, "messages": [self._user(prompt, image)]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            r = self._post(body)
        except ProviderError:
            if not json_mode:
                raise
            body.pop("response_format")
            r = self._post(body)
        return ((r.get("choices") or [{}])[0].get("message") or {}).get("content") or ""

    def list_models(self):
        r = http_json("GET", self.base + "/models", self._hdr())
        ids = [m.get("id") for m in (r.get("data") or r.get("models") or []) if m.get("id")]
        return sorted(ids)


# ====================================================================== Anthropic (Claude)
class Anthropic(Base):
    kind = "anthropic"

    def _hdr(self):
        return {"x-api-key": self.key, "anthropic-version": "2023-06-01"}

    def _post(self, body):
        return http_json("POST", self.base + "/messages", self._hdr(), body)

    @staticmethod
    def _user(text, image):
        if image is None:
            return {"role": "user", "content": text}
        b64 = base64.b64encode(png_bytes(image)).decode()
        return {"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}},
            {"type": "text", "text": text}]}

    def chat(self, system, history, text, image, decls, executor, on_text, max_steps=10):
        msgs = [{"role": h["role"], "content": h["text"]} for h in history] + [self._user(text, image)]
        tools = [{"name": d["name"], "description": d["description"], "input_schema": to_schema(d["parameters"])}
                 for d in decls]
        final = ""
        for _ in range(max_steps):
            resp = self._post({"model": self.model, "max_tokens": 1024, "system": system,
                               "messages": msgs, "tools": tools})
            blocks = resp.get("content") or []
            texts = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            uses = [b for b in blocks if b.get("type") == "tool_use"]
            if not uses:
                final = texts
                break
            if texts:
                on_text(texts)
            msgs.append({"role": "assistant", "content": blocks})
            results = []
            for u in uses:
                out = executor(u.get("name", ""), u.get("input") or {})
                results.append({"type": "tool_result", "tool_use_id": u.get("id", ""), "content": str(out)})
            msgs.append({"role": "user", "content": results})
        return final

    def complete(self, prompt, image=None, json_mode=False):
        r = self._post({"model": self.model, "max_tokens": 1024, "messages": [self._user(prompt, image)]})
        return " ".join(b.get("text", "") for b in (r.get("content") or []) if b.get("type") == "text")

    def list_models(self):
        r = http_json("GET", self.base + "/models?limit=100", self._hdr())
        return [m["id"] for m in (r.get("data") or []) if m.get("id")]


# ====================================================================== Gemini (google-genai SDK)
class Gemini(Base):
    kind = "gemini"
    grounded = True

    def __init__(self, cfg, preset, key=None, idx=0):
        super().__init__(cfg, preset, key, idx)
        self.client = None
        if self.key:
            from google import genai
            self.client = genai.Client(api_key=self.key)

    def _gen(self, client=None, **kw):
        client = client or self.client
        first = kw.pop("model", None) or self.model
        order = [first] + [m for m in GEMINI_FALLBACKS if m != first]
        last = None
        for m in order:
            try:
                r = client.models.generate_content(model=m, **kw)
                if m != first:
                    self.model = m
                    self.cfg.setdefault("models", {})["gemini"] = m   # chalne wala model yaad rakho
                return r
            except Exception as e:
                last = e
                if not any(g in str(e).lower() for g in GONE):
                    raise
        raise last

    def chat(self, system, history, text, image, decls, executor, on_text, max_steps=10):
        from google.genai import types
        tools = [types.Tool(function_declarations=[types.FunctionDeclaration(**d) for d in decls])]
        parts = [types.Part.from_text(text=text)]
        if image is not None:
            parts.insert(0, types.Part.from_bytes(data=png_bytes(image), mime_type="image/png"))
        contents = [types.Content(role="user" if h["role"] == "user" else "model",
                                  parts=[types.Part.from_text(text=h["text"])]) for h in history]
        contents.append(types.Content(role="user", parts=parts))
        cfg = types.GenerateContentConfig(
            system_instruction=system, tools=tools, temperature=0.5,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        final = ""
        for _ in range(max_steps):
            resp = self._gen(contents=contents, config=cfg)
            if not resp.candidates or not resp.candidates[0].content:
                break
            content = resp.candidates[0].content
            contents.append(content)
            ps = content.parts or []
            says = " ".join(p.text for p in ps if getattr(p, "text", None)).strip()
            calls = [p.function_call for p in ps if getattr(p, "function_call", None)]
            if not calls:
                final = says
                break
            if says:
                on_text(says)
            results = []
            for fc in calls:
                out = executor(fc.name, dict(fc.args or {}))
                results.append(types.Part.from_function_response(name=fc.name, response={"result": out}))
            contents.append(types.Content(role="user", parts=results))
        return final

    def complete(self, prompt, image=None, json_mode=False, client=None):
        from google.genai import types
        contents = [types.Part.from_bytes(data=png_bytes(image), mime_type="image/png"), prompt] if image is not None \
            else prompt
        kw = {}
        if json_mode:
            kw["config"] = types.GenerateContentConfig(response_mime_type="application/json", temperature=0)
        return self._gen(client=client, contents=contents, **kw).text or ""

    def search(self, query):
        from google.genai import types
        r = self._gen(contents=f"Answer accurately and concisely using the latest web information: {query}",
                      config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]))
        out = r.text or "No result."
        try:
            chunks = r.candidates[0].grounding_metadata.grounding_chunks or []
            src = ", ".join(c.web.title for c in chunks[:3] if c.web and c.web.title)
            if src:
                out += f"\n(Sources: {src})"
        except Exception:
            pass
        return out

    def test(self):
        if not self.key:
            return False, "API key khali hai."
        try:
            r = self.complete("Reply with the single word: OK")
            return True, f"Connected ({self.model}). AI ne jawab diya: {(r or 'OK').strip()[:40]}"
        except Exception as e:
            return False, pretty(e)

    def list_models(self):
        out = []
        for m in self.client.models.list():
            acts = getattr(m, "supported_actions", None) or []
            if not acts or "generateContent" in acts:
                out.append((m.name or "").replace("models/", ""))
        return sorted(x for x in out if x.startswith("gemini"))


def split_keys(text):
    """'k1, k2\nk3' -> ['k1','k2','k3']"""
    return [k for k in re.split(r"[,\s;]+", text or "") if k]


_CLASSES = {"gemini": Gemini, "openai": OpenAICompat, "anthropic": Anthropic}


def make_one(cfg, preset, key=None, idx=0):
    return _CLASSES[PRESETS[preset]["kind"]](cfg, preset, key, idx)


def make_chain(cfg):
    """Enabled providers (priority order) x unki saari keys -> instances. Ek provider ki kai keys = auto-rotation."""
    out = []
    for preset in cfg.get("chain", []):
        if preset not in PRESETS:
            continue
        keys = split_keys((cfg.get("api_keys") or {}).get(preset, ""))
        if not keys and not PRESETS[preset]["key"]:
            keys = [""]
        for i, k in enumerate(keys):
            try:
                out.append(make_one(cfg, preset, k, i))
            except Exception:          # jaise google-genai install na ho
                pass
    return out


# ====================================================================== free web search (non-Gemini ke liye)
def _strip(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


def parse_ddg(html, n=6):
    out = []
    for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=class="result__a"|$)', html, re.S):
        href, title, rest = m.group(1), _strip(m.group(2)), m.group(3)
        q = re.search(r"uddg=([^&\"]+)", href)
        url = urllib.parse.unquote(q.group(1)) if q else href
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', rest, re.S)
        out.append((title, url, _strip(sn.group(1)) if sn else ""))
        if len(out) >= n:
            break
    return out


def web_results(query, n=6):
    """DuckDuckGo (bina key); fail ho to Wikipedia. [(title,url,snippet)]"""
    try:
        req = urllib.request.Request("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query),
                                     headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
        html = urllib.request.urlopen(req, timeout=12).read().decode("utf-8", "ignore")
        res = parse_ddg(html, n)
        if res:
            return res
    except Exception:
        pass
    try:
        j = http_json("GET", "https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=5&srsearch="
                      + urllib.parse.quote(query), timeout=12)
        return [(r["title"], "https://en.wikipedia.org/wiki/" + urllib.parse.quote(r["title"].replace(" ", "_")),
                 _strip(r.get("snippet", ""))) for r in j.get("query", {}).get("search", [])]
    except Exception:
        return []
