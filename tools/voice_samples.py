"""Record tools/sample.txt in candidate voices, into audio-samples/, for Asaf to compare.

Runs only the engines whose key is set (repository secrets):
  GEMINI_API_KEY      Google AI Studio key from a project WITHOUT billing (free tier only, cannot be charged)
  ELEVENLABS_API_KEY  ElevenLabs free-plan key (10,000 credits a month, no card, cannot be charged)
Neither key is ever printed. Each engine records a handful of voices, about 2,000 characters in all.
"""
import base64, json, os, pathlib, re, subprocess, time, urllib.request, urllib.error

TEXT = pathlib.Path("tools/sample.txt").read_text(encoding="utf-8").strip()
OUT = pathlib.Path("audio-samples"); OUT.mkdir(exist_ok=True)
STYLE = ("Read the following Hebrew text aloud, in Hebrew, as a warm, patient and encouraging teacher "
         "talking to one curious student. Natural, unhurried pace, real pauses at commas and full stops, "
         "a friendly smile in the voice, like a person, not an announcer. Text:\n")

def call(url, body, headers, raw=False):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **headers})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read() if raw else json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            if e.code in (429, 500, 503) and attempt < 3:
                time.sleep(5 * 2 ** attempt); continue
            print(f"  error {e.code}: {msg}"); return None

def to_mp3(pcm_or_file, dst, rate=24000):
    args = ["ffmpeg", "-y", "-loglevel", "error"]
    args += ["-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0"] if isinstance(pcm_or_file, bytes) else ["-i", pcm_or_file]
    subprocess.run(args + ["-b:a", "64k", str(dst)], input=pcm_or_file if isinstance(pcm_or_file, bytes) else None, check=True)

# ---- Gemini TTS (AI Studio free tier) ----
gk = os.environ.get("GEMINI_API_KEY", "").strip()
if gk:
    base = "https://generativelanguage.googleapis.com/v1beta/"
    H = {"x-goog-api-key": gk}
    models = call(base + "models?pageSize=200", None, H) or {}
    tts = sorted(m["name"] for m in models.get("models", []) if "tts" in m["name"])
    print("Gemini TTS models for this key:", ", ".join(tts) or "none", flush=True)
    pick = [m for m in tts if "flash" in m and "lite" not in m][-1:] or tts[-1:]
    for model in pick:
        for voice in ("Sulafat", "Achird", "Sadaltager", "Gacrux"):
            body = {"contents": [{"parts": [{"text": STYLE + TEXT}]}],
                    "generationConfig": {"responseModalities": ["AUDIO"],
                                         "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
            print(f"gemini {model} {voice}", flush=True)
            r = call(f"{base}{model}:generateContent", body, H)
            if not r: continue
            part = r["candidates"][0]["content"]["parts"][0]["inlineData"]
            rate = int(re.search(r"rate=(\d+)", part.get("mimeType", "")) .group(1)) if "rate=" in part.get("mimeType", "") else 24000
            to_mp3(base64.b64decode(part["data"]), OUT / f"Gemini-{voice}.mp3", rate)
            time.sleep(8)   # stay well inside free-tier per-minute limits
else:
    print("GEMINI_API_KEY not set, skipping Gemini")

# ---- ElevenLabs v3 (free plan) ----
ek = os.environ.get("ELEVENLABS_API_KEY", "").strip()
if ek:
    H = {"xi-api-key": ek}
    sub = call("https://api.elevenlabs.io/v1/user/subscription", None, H) or {}
    left = sub.get("character_limit", 0) - sub.get("character_count", 0)
    print(f"ElevenLabs plan {sub.get('tier')}: {left:,} credits left", flush=True)
    voices = (call("https://api.elevenlabs.io/v1/voices", None, H) or {}).get("voices", [])
    want = ["Jessica", "Brian", "Sarah", "Daniel"]   # premade voices; v3 speaks Hebrew with any of them
    chosen = [v for n in want for v in voices if v["name"].split(" ")[0] == n][:4]
    for v in chosen:
        if left < len(TEXT) + 500:
            print("stopping: not enough free credits left"); break
        name = v["name"].split(" ")[0]
        print(f"elevenlabs eleven_v3 {name}", flush=True)
        audio = call(f"https://api.elevenlabs.io/v1/text-to-speech/{v['voice_id']}?output_format=mp3_44100_128",
                     {"text": "[warmly] " + TEXT, "model_id": "eleven_v3", "language_code": "he"}, H, raw=True)
        if audio:
            (OUT / f"ElevenLabs-{name}.mp3").write_bytes(audio); left -= len(TEXT)
else:
    print("ELEVENLABS_API_KEY not set, skipping ElevenLabs")
