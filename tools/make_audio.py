"""Generate Hebrew narration MP3s for the course.

Reads the JSON from tools/extract-lines.mjs, creates audio/<key>.mp3 for every
sentence that has no file yet, deletes files no sentence uses any more, and
writes audio/manifest.json, which the page reads to know which sentences have audio.

TTS: Phonikud (Hebrew diacritics + phonemes) and a Piper voice, both run locally
on CPU. Models: https://huggingface.co/thewh1teagle (CC BY-NC 4.0, educational use).
"""
import argparse, json, pathlib, subprocess, sys, tempfile

ap = argparse.ArgumentParser()
ap.add_argument("lines")
ap.add_argument("--models", default="models")
ap.add_argument("--voice", default="shaul")
ap.add_argument("--out", default="audio")
ap.add_argument("--force", action="store_true", help="regenerate every file")
a = ap.parse_args()

out = pathlib.Path(a.out); out.mkdir(exist_ok=True)
lines = json.load(open(a.lines, encoding="utf-8"))
man_path = out / "manifest.json"
old = json.loads(man_path.read_text("utf-8")) if man_path.exists() else {}
if old.get("voice") != a.voice:
    a.force = True  # voice changed: redo everything

todo = [l for l in lines if a.force or not (out / f"{l['key']}.mp3").exists()]
print(f"{len(lines)} sentences, {len(todo)} to generate", flush=True)

if todo:
    from phonikud_onnx import Phonikud
    from phonikud import phonemize
    from piper_onnx import Piper
    import soundfile as sf
    m = pathlib.Path(a.models)
    nak = Phonikud(str(m / "phonikud-1.0.int8.onnx"))
    tts = Piper(str(m / f"{a.voice}.onnx"), str(m / "model.config.json"))
    with tempfile.TemporaryDirectory() as tmp:
        for i, l in enumerate(todo, 1):
            ph = phonemize(nak.add_diacritics(l["text"]))
            samples, sr = tts.create(ph, is_phonemes=True)
            wav = pathlib.Path(tmp) / "x.wav"
            sf.write(wav, samples, sr)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav),
                            "-af", "silenceremove=start_periods=1:start_threshold=-50dB,apad=pad_dur=0.15",
                            "-ac", "1", "-codec:a", "libmp3lame", "-b:a", "48k",
                            str(out / f"{l['key']}.mp3")], check=True)
            if i % 25 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)}", flush=True)

keep = {l["key"] for l in lines}
for f in out.glob("*.mp3"):
    if f.stem not in keep:
        f.unlink(); print("removed", f.name)

man = {"voice": a.voice, "engine": "phonikud+piper",
       "items": {l["key"]: l["text"] for l in sorted(lines, key=lambda l: l["key"])}}
man_path.write_text(json.dumps(man, ensure_ascii=False, indent=0) + "\n", "utf-8")
print("manifest:", len(man["items"]), "items")
