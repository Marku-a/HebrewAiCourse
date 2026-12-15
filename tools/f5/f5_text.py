"""Build the vocalized text that F5-TTS reads, from tools/narration_he.json.

The `piper` field is the reviewed Dicta niqqud. Two things F5 misreads are fixed here:
- kamatz katan (U+05C7, as in כׇּל) is read as "a": it becomes holam, so כׇּל is read "kol".
- after the prefix וּ ("and"), everyday speech keeps the word's own p: וּפָשׁוּט is said "u-pashut",
  not "u-fashut". Words whose own sound is f (וּפוֹרְמָט) are left alone.
- a בּ/כּ/פּ that the reviewed phonemes (`ph`) say is hard (b/k/p) but has no dagesh in the text,
  usually after a prefix (וּפְלָאגִין -> u-plagin), gets its dagesh, so it is not read v/ch/f.
"""
import json, re, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
NARR = json.loads((ROOT / "tools/narration_he.json").read_text("utf-8"))
DAGESH, HOLAM, KK = "ּ", "ֹ", "ׇ"
HARD = {"פ": ("p", "f"), "כ": ("k", "χ"), "ב": ("b", "v")}

KEEP_F = ("וּפוֹרְמָט",)

def fix_word(w, ph):
    w = w.replace(KK, HOLAM)
    if w.startswith("וּפ") and not w.startswith("וּפּ") and not any(w.startswith(k) for k in KEEP_F):
        w = "וּפּ" + w[3:]
    # split into letter + its marks (marks may come in any order, dagesh often after the vowel)
    cl = re.findall(r"[\u05D0-\u05EA][\u0591-\u05C7]*|.", w)
    for letter, (hard, soft) in HARD.items():
        if hard in ph and soft not in ph:
            cl = [c + DAGESH if c[0] == letter and DAGESH not in c else c for c in cl]
    return "".join(cl)

def f5_text(key, text):
    n = NARR.get(key, {})
    if n.get("text") != text or not n.get("piper"):
        return None
    words, phs = n["piper"].split(), n.get("ph", "").split()
    if len(words) != len(phs):
        return " ".join(w.replace(KK, HOLAM) for w in words)
    return " ".join(fix_word(w, p) for w, p in zip(words, phs))

if __name__ == "__main__":
    lines = json.load(open(sys.argv[1], encoding="utf-8"))
    for l in lines:
        t = f5_text(l["key"], l["text"])
        src = NARR.get(l["key"], {}).get("piper", "")
        if t and t != src:
            for a, b in zip(src.split(), t.split()):
                if a != b: print(a, "->", b)
