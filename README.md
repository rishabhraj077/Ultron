# ULTRON - Voice AI Desktop Assistant (Windows) - v4

## Kya hai
- **Naya HUD**: kaala background, ghoomta orange particle-sphere (JARVIS theme = cyan). Menu mein PANELS dabao to stats + transcript bhi dikhte hain.
- **Kisi bhi AI ka API**: Gemini, OpenAI, Claude, OpenRouter, Groq, DeepSeek, Mistral, xAI, Ollama (local) ya koi bhi OpenAI-compatible URL.
- **Ek se zyada AI ek saath (chain)**: upar wala AI quota/key/net se fail ho to agla khud chalta hai. Ek provider ki kai keys comma se daal sakte ho.
- **Teen lines wala menu (top-left)**: API KEY, PROFILE, VOICE, STARTUP, MEMORY, ABOUT.
- **Laptop on hote hi** khud start -> greeting -> tray mein background. Hamesha "Ultron ..." sunta hai.
- **PC control**: web search, apps, mouse, keyboard, screen, volume/brightness, media keys, files, PowerShell.
- **Messaging**: WhatsApp / Instagram, kisi bhi language mein (AI translate karke bhejta hai). Pehle contact save karo.
- **Memory**: "ye important hai ..." bolo -> star ke saath save.

## Chalana (Python 3.11)
    pip install -r requirements.txt
    python main.py

## EXE
GitHub Actions -> "Build ULTRON EXE" -> artifact `ULTRON-windows` (ULTRON.exe). Ise `C:\ULTRON\` jaise permanent folder mein rakho.
Purana JARVIS.exe chal raha ho to pehle tray se Exit karo.

## Safety
Esc = menu band / background, F11 = fullscreen, Ctrl+Q = exit. Mouse top-left corner = automation stop.
Shutdown/restart 30 sec delay. Delete = Recycle Bin. Destructive PowerShell commands blocked.
Data: `%APPDATA%\UltronAI\` (config.json mein keys, memory.json mein memory). Purane JarvisUltronAI se settings khud aa jaati hain.
