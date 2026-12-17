"""Listen to every narration clip with a Hebrew speech recognizer and flag the ones it hears wrong.

ivrit-ai/whisper-large-v3-turbo-ct2 (Apache-2.0) transcribes each mp3. The transcript is compared
with the sentence word by word. A word the recognizer heard differently is a hint of a swallowed or
mispronounced word. It cannot judge vowels or stress that still give the same word, so a clean
report is not a guarantee; it finds the clips worth a human listen.

    python tools/f5/asr_check.py --model models/asr --audio audio --report tools/f5/asr_report.json

Only clips whose recipe changed since the last report are transcribed again.
"""
import argparse, difflib, json, pathlib, re

ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True)
ap.add_argument("--audio", default="audio")
ap.add_argument("--report", default="tools/f5/asr_report.json")
a = ap.parse_args()

man = json.loads(pathlib.Path(a.audio, "manifest.json").read_text("utf-8"))
rep_path = pathlib.Path(a.report)
rep = json.loads(rep_path.read_text("utf-8")) if rep_path.exists() else {}

def words(s):
    s = re.sub(r"[\u0591-\u05C7]", "", s)            # niqqud
    s = re.sub(r"[^\u05D0-\u05EAa-zA-Z0-9 ]", " ", s.replace("־", " "))
    return [w.lower() for w in s.split()]

def plain(w):
    # spelling variants that sound the same: matres lectionis, doubled vav/yod
    return re.sub(r"[וי]", "", w)

def load(path):
    """16 kHz mono float32 via ffmpeg (PyAV's API changed under faster-whisper)"""
    import subprocess, numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)

todo = [k for k in man["items"] if rep.get(k, {}).get("recipe") != man["recipes"].get(k)]
print(f"{len(todo)} clips to check")
if todo:
    from faster_whisper import WhisperModel
    m = WhisperModel(a.model, device="cpu", compute_type="int8")
    for n, k in enumerate(todo):
        segs, _ = m.transcribe(load(pathlib.Path(a.audio, k + ".mp3")), language="he", beam_size=5,
                               condition_on_previous_text=False, vad_filter=False)
        heard = " ".join(s.text.strip() for s in segs)
        want, got = words(man["items"][k]), words(heard)
        sm = difflib.SequenceMatcher(a=[plain(w) for w in want], b=[plain(w) for w in got], autojunk=False)
        diff = [{"said": " ".join(got[j1:j2]), "text": " ".join(want[i1:i2])}
                for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal"]
        rep[k] = {"recipe": man["recipes"].get(k), "text": man["items"][k], "heard": heard,
                  "errors": len(diff), "diff": diff}
        print(n + 1, k, len(diff), diff[:3], flush=True)

rep = {k: v for k, v in sorted(rep.items()) if k in man["items"]}
rep_path.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", "utf-8")
bad = sorted((v for v in rep.values() if v["errors"]), key=lambda v: -v["errors"])
lines = [f"# Narration check\n\n{len(bad)} of {len(rep)} clips have words the recognizer heard differently.\n"]
for v in bad:
    lines.append(f"- {v['text']}\n  - " + "; ".join(f"text «{d['text']}» heard «{d['said']}»" for d in v["diff"]))
rep_path.with_suffix(".md").write_text("\n".join(lines) + "\n", "utf-8")
print(f"{len(bad)} of {len(rep)} clips flagged")
