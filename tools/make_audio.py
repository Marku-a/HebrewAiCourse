"""Generate Hebrew narration MP3s for the course.

Reads the JSON from tools/extract-lines.mjs, records audio/<key>.mp3 for every
sentence whose recording is missing or out of date, deletes files no sentence
uses any more, and writes audio/manifest.json, which the page reads.

TTS: Phonikud (Hebrew diacritics + phonemes) and a Piper voice, both run locally
on CPU. Models: https://huggingface.co/thewh1teagle (CC BY-NC 4.0, educational use).
Pronunciation fixes live in tools/lexicon.tsv. A sentence is re-recorded when its
text, the voice, the settings below, or a lexicon entry it uses changes.
"""
import argparse, base64, hashlib, json, os, pathlib, re, subprocess, tempfile, time, urllib.request, urllib.error
import numpy as np

# Pacing. LENGTH > 1 is slower. Pauses in seconds.
# Delivery. SPLIT: "clause" records every clause separately (clear but choppy), "long" splits only after
# a phrase of MIN_PHRASE+ words, "none" lets the voice carry the whole sentence (most flowing).
LENGTH = float(os.environ.get("PIPER_LENGTH", "1.18"))
NOISE = float(os.environ.get("PIPER_NOISE", "0.667"))      # voice variation (model default 0.667)
NOISE_W = float(os.environ.get("PIPER_NOISE_W", "0.8"))    # timing variation (model default 0.8)
SPLIT = os.environ.get("PIPER_SPLIT", "clause")
MIN_PHRASE = 6
PSCALE = float(os.environ.get("PIPER_PAUSE_SCALE", "1"))
PAUSE = {k: round(v * PSCALE, 3) for k, v in {",": 0.32, ":": 0.42, ";": 0.42, "—": 0.38, "-": 0.3}.items()}
END_PAD = 0.5
# POLISH=1: short sentences a touch slower and long ones a touch quicker, like a speaker,
# and every file brought to the same loudness so sentences don't jump in volume.
POLISH = os.environ.get("PIPER_POLISH", "0") == "1"
# RATE>0: every phrase is re-timed to this many phonemes per second, so no sentence rushes and swallows sounds
RATE = float(os.environ.get("PIPER_RATE", "0"))
# CONT=1: a sentence that does not end its scene is read with a "continuing" tune instead of a final drop,
# so the narration flows on like a person talking instead of closing every sentence the same way
CONT = os.environ.get("PIPER_CONT", "0") == "1"
SETTINGS = f"v2|{LENGTH}|{sorted(PAUSE.items())}|{END_PAD}" + ("" if (SPLIT, NOISE, NOISE_W) == ("clause", 0.667, 0.8) else f"|{SPLIT}|{NOISE}|{NOISE_W}") + ("|polish1" if POLISH else "") + (f"|rate{RATE}" if RATE else "") + ("|cont1" if CONT else "")

ap = argparse.ArgumentParser()
ap.add_argument("lines")
ap.add_argument("--models", default="models")
ap.add_argument("--voice", default="shaul", help="Piper voice (shaul / michael)")
ap.add_argument("--google-voice", default=os.environ.get("GOOGLE_VOICE", "he-IL-Chirp3-HD-Charon"),
                help="Google voice; used when GOOGLE_TTS_API_KEY is set")
ap.add_argument("--max-run-chars", type=int, default=int(os.environ.get("MAX_RUN_CHARS", "40000")),
                help="refuse a Google run that would send more characters than this")
ap.add_argument("--max-month-chars", type=int, default=int(os.environ.get("MAX_MONTH_CHARS", "150000")),
                help="refuse a Google run that would take this month's total above this (free tier: 1,000,000)")
ap.add_argument("--samples", default="", help="comma-separated Google voices: record tools/sample.txt in each, into audio-samples/, then stop")
ap.add_argument("--google-rate", type=float, default=float(os.environ.get("GOOGLE_RATE", "0.95")))
ap.add_argument("--out", default="audio")
ap.add_argument("--lexicon", default=str(pathlib.Path(__file__).with_name("lexicon.tsv")))
ap.add_argument("--force", action="store_true", help="re-record every sentence")
ap.add_argument("--show", action="store_true", help="print phonemes only, record nothing")
a = ap.parse_args()

NIQQUD = re.compile(r"[֑-ׇ]")
PUNCT = '.,!?:;"״׳\'()…'
plain = lambda w: NIQQUD.sub("", w)
LEX = {}
for line in open(a.lexicon, encoding="utf-8"):
    if line.strip() and not line.startswith("#"):
        w, p = line.rstrip("\n").split("\t")[:2]
        LEX[w.strip()] = p.strip()

def lex_for(word):
    """Lexicon phonemes for one written word, or None.
    An entry with niqqud matches only that exact spelling; one without matches the word with or without niqqud."""
    core = word.strip(PUNCT).replace("־", "")
    return LEX.get(core) or LEX.get(plain(core))

out = pathlib.Path(a.out); out.mkdir(exist_ok=True)
lines = json.load(open(a.lines, encoding="utf-8"))

# ---- Google Cloud TTS (Chirp 3 HD), used when the key is present ----
GKEY = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
SAY = []
say_path = pathlib.Path(__file__).with_name("google_say.tsv")
if say_path.exists():
    for line in open(say_path, encoding="utf-8"):
        if line.strip() and not line.startswith("#"):
            k, v = line.rstrip("\n").split("\t")[:2]
            SAY.append((k.strip(), v.strip()))
    SAY.sort(key=lambda kv: -len(kv[0]))

def google_text(text):
    for k, v in SAY:
        text = text.replace(k, v)
    return text

def gcall(path, body=None):
    req = urllib.request.Request("https://texttospeech.googleapis.com/v1/" + path,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"x-goog-api-key": GKEY, "Content-Type": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:400]
            if e.code in (429, 500, 503) and attempt < 4:
                time.sleep(2 ** attempt); continue
            raise SystemExit(f"Google TTS error {e.code}: {msg}")

# TTS_ENGINE=piper (the default) records with the open-source voice even when a Google key is set;
# TTS_ENGINE=google uses Google Chirp 3 HD. Voice samples (--samples) always use Google.
ENGINE = os.environ.get("TTS_ENGINE", "piper").strip().lower()
PROVIDER = "google" if GKEY and (ENGINE == "google" or a.samples) else "piper"
if PROVIDER == "google":
    names = [v["name"] for v in gcall("voices?languageCode=he-IL").get("voices", [])]
    chirp = sorted(n for n in names if "Chirp3-HD" in n)
    print("Google he-IL Chirp 3 HD voices:", ", ".join(chirp) or "none", flush=True)
    if a.google_voice not in names:
        if not chirp:
            raise SystemExit("No he-IL Chirp 3 HD voice is available for this key")
        print(f"voice {a.google_voice} not found, using {chirp[0]}")
        a.google_voice = chirp[0]
    VOICE_ID = f"google|{a.google_voice}|{a.google_rate}"
else:
    VOICE_ID = f"piper|{a.voice}|{SETTINGS}"
print("engine:", VOICE_ID, flush=True)

NARR_PATH = pathlib.Path(__file__).with_name("narration_he.json")
NARR = json.loads(NARR_PATH.read_text("utf-8")) if NARR_PATH.exists() else {}
KEY_OF = {l["text"]: l["key"] for l in lines}
fnv_key = lambda text: KEY_OF.get(text, "")
MID = {l["text"] for l in lines if l.get("last") is False}   # sentences that do not end their scene

def recipe(text):
    if PROVIDER == "google":
        return hashlib.sha1(f"{VOICE_ID}|{google_text(text)}".encode()).hexdigest()[:12]
    used = sorted({f"{w}={lex_for(w)}" for w in text.split() if lex_for(w)})
    pre = NARR.get(fnv_key(text), {})
    ph = pre.get("ph", "") if pre.get("text") == text else ""
    return hashlib.sha1(f"{a.voice}|{SETTINGS}|{text}|{used}|{ph}".encode() + (b"|mid" if CONT and text in MID else b"")).hexdigest()[:12]

man_path = out / "manifest.json"
old = json.loads(man_path.read_text("utf-8")) if man_path.exists() else {}
old_rec = old.get("recipes", {})
todo = [l for l in lines if a.force or a.show or old_rec.get(l["key"]) != recipe(l["text"])
        or not (out / f"{l['key']}.mp3").exists()]
print(f"{len(lines)} sentences, {len(todo)} to record", flush=True)

def to_phonemes(nak, phonemize, text):
    """Whole-sentence phonemes, with lexicon words swapped in and small fixes.
    Uses the reviewed script in tools/narration_he.json (Dicta niqqud + Phonikud stress) when it has this sentence,
    otherwise Phonikud on the plain text."""
    words = text.split()
    pre = NARR.get(fnv_key(text), {})
    ph = pre["ph"].split() if pre.get("text") == text and pre.get("ph") else phonemize(nak.add_diacritics(text)).split()
    if len(ph) != len(words):  # alignment lost: fall back to word by word
        ph = [phonemize(nak.add_diacritics(w)) for w in words]
    res = []
    for w, p in zip(words, ph):
        fix = lex_for(w)
        if fix:
            lead = re.match(r"^[^\wˈ]*", p).group(0)
            tail = re.search(r"[^\wˈʔʁχʃʒʤʧɡ]*$", p).group(0)
            p = lead + fix + tail
        p = re.sub(r"^(\W*)bae(?=[^ʔˈ])", r"\1ba", p)            # 'bae-' artefact: bae-kod -> ba-kod
        if p.count("ˈ") > 1:                                        # keep only the last stress mark
            i = p.rfind("ˈ"); p = p[:i].replace("ˈ", "") + p[i:]
        tp = re.search(r"[,:;.!?]+$", w)                               # keep the text's own punctuation
        if tp and not p.endswith(tp.group(0)[-1]):
            p = p.rstrip(",:;.!?") + tp.group(0)
        res.append(p)
    return " ".join(res)

def to_mp3(src, dst):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src),
                    "-af", "silenceremove=start_periods=1:start_threshold=-50dB,apad=pad_dur=0.35",
                    "-ac", "1", "-codec:a", "libmp3lame", "-b:a", "64k", str(dst)], check=True)

# ---- spending guard: Google bills past 1M characters a month, so we never get near it ----
usage_path = out / "google-usage.json"
usage = json.loads(usage_path.read_text("utf-8")) if usage_path.exists() else {}
month = time.strftime("%Y-%m", time.gmtime())
if todo and PROVIDER == "google" and not a.show:
    need = sum(len(google_text(l["text"])) for l in todo)
    used = usage.get(month, 0)
    print(f"Google characters: this run {need:,}, used this month {used:,}, "
          f"limits {a.max_run_chars:,} a run and {a.max_month_chars:,} a month (free tier 1,000,000)", flush=True)
    if need > a.max_run_chars or used + need > a.max_month_chars:
        raise SystemExit("STOPPED before calling Google: this run would pass the character limit. Nothing was sent.")

def add_usage(n):
    usage[month] = usage.get(month, 0) + n
    usage_path.write_text(json.dumps(usage, indent=1) + "\n", "utf-8")

if a.samples:
    if PROVIDER != "google":
        raise SystemExit("samples need GOOGLE_TTS_API_KEY")
    text = pathlib.Path(__file__).with_name("sample.txt").read_text("utf-8").strip()
    # he-IL does not take pause tags, so each sentence is recorded on its own and joined with real silence.
    chunks = [c.strip() for c in re.split(r"(?<=[.!?])\s+", text) if c.strip()]
    GAP = 0.6
    voices = [v.strip() for v in a.samples.split(",") if v.strip()]
    need = len(text) * len(voices)
    print(f"samples: {len(voices)} voices x {len(text)} chars = {need:,}; used this month {usage.get(month, 0):,}")
    if need > a.max_run_chars or usage.get(month, 0) + need > a.max_month_chars:
        raise SystemExit("STOPPED before calling Google: over the character limit. Nothing was sent.")
    sdir = pathlib.Path("audio-samples"); sdir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for v in voices:
            name = v if v.startswith("he-IL-") else f"he-IL-Chirp3-HD-{v}"
            import wave
            pcm, sr = b"", 24000
            for c in chunks:
                add_usage(len(c))
                r = gcall("text:synthesize", {"input": {"text": c},
                          "voice": {"languageCode": "he-IL", "name": name},
                          "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": a.google_rate}})
                wav = pathlib.Path(tmp) / "s.wav"; wav.write_bytes(base64.b64decode(r["audioContent"]))
                with wave.open(str(wav)) as w:
                    sr = w.getframerate(); pcm += w.readframes(w.getnframes()) + b"\0\0" * int(sr * GAP)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0",
                            "-codec:a", "libmp3lame", "-b:a", "64k", str(sdir / f"{name.split('-')[-1]}.mp3")], input=pcm, check=True)
            print("recorded", name)
    raise SystemExit

if todo and PROVIDER == "google":
    with tempfile.TemporaryDirectory() as tmp:
        for i, l in enumerate(todo, 1):
            if a.show:
                print(l["text"], "\n  ", google_text(l["text"])); continue
            gt = google_text(l["text"])
            add_usage(len(gt))  # counted before the call, so a failed call is still counted
            r = gcall("text:synthesize", {
                "input": {"text": gt},
                "voice": {"languageCode": "he-IL", "name": a.google_voice},
                "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": a.google_rate}})
            wav = pathlib.Path(tmp) / "g.wav"
            wav.write_bytes(base64.b64decode(r["audioContent"]))
            to_mp3(wav, out / f"{l['key']}.mp3")
            if i % 25 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)}", flush=True)
    if a.show:
        raise SystemExit
elif todo:
    from phonikud_onnx import Phonikud
    from phonikud import phonemize
    m = pathlib.Path(a.models)
    nak = Phonikud(str(m / "phonikud-1.0.int8.onnx"))
    if a.show:
        for l in todo:
            print(l["text"], "\n  ", to_phonemes(nak, phonemize, l["text"]))
        raise SystemExit
    from piper_onnx import Piper
    import soundfile as sf
    tts = Piper(str(m / f"{a.voice}.onnx"), str(m / "model.config.json"))
    with tempfile.TemporaryDirectory() as tmp:
        for i, l in enumerate(todo, 1):
            ph = to_phonemes(nak, phonemize, l["text"])
            nw = len(l["text"].split())
            ls = LENGTH * ((1.05 if nw <= 5 else 0.97 if nw >= 18 else 1.0) if POLISH else 1.0)
            # split at clause punctuation and record each clause, with a real pause between them
            parts = [p for p in re.split(r"\s*([,:;—]|\s-\s)\s*", ph) if p is not None]
            if SPLIT != "clause":   # merge clauses back, keeping the comma inside so the voice still marks it
                merged = [parts[0]]
                for j in range(1, len(parts), 2):
                    if SPLIT == "none" or len(merged[-1].split()) < MIN_PHRASE:
                        merged[-1] = merged[-1] + parts[j] + " " + parts[j + 1]
                    else:
                        merged += [parts[j], parts[j + 1]]
                parts = merged
            if CONT and l["text"] in MID:
                parts[-1] = re.sub(r"\.\s*$", ",", parts[-1].rstrip())
            audio, sr = [], 22050
            for j in range(0, len(parts), 2):
                chunk = parts[j].strip()
                if re.search(r"\w", chunk):
                    s, sr = tts.create(chunk, is_phonemes=True, length_scale=ls, noise_scale=NOISE, noise_w=NOISE_W)
                    if RATE:
                        e = np.abs(s.astype(np.float32)); thr = 0.03 * e.max(); idx = np.where(e > thr)[0]
                        dur = (idx[-1] - idx[0]) / sr if len(idx) else 0
                        nph = sum(ch.isalpha() for ch in chunk)
                        if dur > 0.2 and nph:
                            ls2 = min(max(ls * (nph / dur) / RATE, ls * 0.85), ls * 1.5)
                            s, sr = tts.create(chunk, is_phonemes=True, length_scale=ls2, noise_scale=NOISE, noise_w=NOISE_W)
                    audio.append(s.astype(np.float32))
                if j + 1 < len(parts):
                    audio.append(np.zeros(int(sr * PAUSE.get(parts[j + 1].strip(), 0.3)), np.float32))
            audio.append(np.zeros(int(sr * END_PAD), np.float32))
            wav = pathlib.Path(tmp) / "x.wav"
            sf.write(wav, np.concatenate(audio), sr)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav),
                            "-af", "silenceremove=start_periods=1:start_threshold=-50dB"
                                   + (",highpass=f=60,loudnorm=I=-18:TP=-2:LRA=9,aresample=22050" if POLISH else ""),
                            "-ac", "1", "-codec:a", "libmp3lame", "-b:a", "48k",
                            str(out / f"{l['key']}.mp3")], check=True)
            if i % 25 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)}", flush=True)

keep = {l["key"] for l in lines}
for f in out.glob("*.mp3"):
    if f.stem not in keep:
        f.unlink(); print("removed", f.name)

srt = sorted(lines, key=lambda l: l["key"])
man = {"voice": a.google_voice if PROVIDER == "google" else a.voice,
       "engine": "google-chirp3-hd" if PROVIDER == "google" else "phonikud+piper",
       "items": {l["key"]: l["text"] for l in srt},
       "recipes": {l["key"]: recipe(l["text"]) for l in srt}}
man_path.write_text(json.dumps(man, ensure_ascii=False, indent=0) + "\n", "utf-8")
print("manifest:", len(man["items"]), "items")
