"""Generate Hebrew narration MP3s for the course.

Reads the JSON from tools/extract-lines.mjs, records audio/<key>.mp3 for every
sentence whose recording is missing or out of date, deletes files no sentence
uses any more, and writes audio/manifest.json, which the page reads.

TTS: Phonikud (Hebrew diacritics + phonemes) and a Piper voice, both run locally
on CPU. Models: https://huggingface.co/thewh1teagle (CC BY-NC 4.0, educational use).
Pronunciation fixes live in tools/lexicon.tsv. A sentence is re-recorded when its
text, the voice, the settings below, or a lexicon entry it uses changes.
"""
import argparse, hashlib, json, pathlib, re, subprocess, tempfile
import numpy as np

# Pacing. LENGTH > 1 is slower. Pauses in seconds.
LENGTH = 1.18
PAUSE = {",": 0.32, ":": 0.42, ";": 0.42, "—": 0.38, "-": 0.3}
END_PAD = 0.5
SETTINGS = f"v2|{LENGTH}|{sorted(PAUSE.items())}|{END_PAD}"

ap = argparse.ArgumentParser()
ap.add_argument("lines")
ap.add_argument("--models", default="models")
ap.add_argument("--voice", default="shaul")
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

def recipe(text):
    used = sorted({f"{w}={lex_for(w)}" for w in text.split() if lex_for(w)})
    return hashlib.sha1(f"{a.voice}|{SETTINGS}|{text}|{used}".encode()).hexdigest()[:12]

man_path = out / "manifest.json"
old = json.loads(man_path.read_text("utf-8")) if man_path.exists() else {}
old_rec = old.get("recipes", {})
todo = [l for l in lines if a.force or a.show or old_rec.get(l["key"]) != recipe(l["text"])
        or not (out / f"{l['key']}.mp3").exists()]
print(f"{len(lines)} sentences, {len(todo)} to record", flush=True)

def to_phonemes(nak, phonemize, text):
    """Whole-sentence phonemes from Phonikud, with lexicon words swapped in and small fixes."""
    words = text.split()
    ph = phonemize(nak.add_diacritics(text)).split()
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

if todo:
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
            # split at clause punctuation and record each clause, with a real pause between them
            parts = [p for p in re.split(r"\s*([,:;—]|\s-\s)\s*", ph) if p is not None]
            audio, sr = [], 22050
            for j in range(0, len(parts), 2):
                chunk = parts[j].strip()
                if re.search(r"\w", chunk):
                    s, sr = tts.create(chunk, is_phonemes=True, length_scale=LENGTH)
                    audio.append(s.astype(np.float32))
                if j + 1 < len(parts):
                    audio.append(np.zeros(int(sr * PAUSE.get(parts[j + 1].strip(), 0.3)), np.float32))
            audio.append(np.zeros(int(sr * END_PAD), np.float32))
            wav = pathlib.Path(tmp) / "x.wav"
            sf.write(wav, np.concatenate(audio), sr)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav),
                            "-af", "silenceremove=start_periods=1:start_threshold=-50dB",
                            "-ac", "1", "-codec:a", "libmp3lame", "-b:a", "48k",
                            str(out / f"{l['key']}.mp3")], check=True)
            if i % 25 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)}", flush=True)

keep = {l["key"] for l in lines}
for f in out.glob("*.mp3"):
    if f.stem not in keep:
        f.unlink(); print("removed", f.name)

srt = sorted(lines, key=lambda l: l["key"])
man = {"voice": a.voice, "engine": "phonikud+piper",
       "items": {l["key"]: l["text"] for l in srt},
       "recipes": {l["key"]: recipe(l["text"]) for l in srt}}
man_path.write_text(json.dumps(man, ensure_ascii=False, indent=0) + "\n", "utf-8")
print("manifest:", len(man["items"]), "items")
