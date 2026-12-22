"""Build the vocalized text that F5-TTS reads, from tools/narration_he.json.

The `piper` field is the reviewed Dicta niqqud. Two things F5 misreads are fixed here:
- kamatz katan (U+05C7, as in כׇּל) is read as "a": it becomes holam, so כׇּל is read "kol".
- after the prefix וּ ("and"), everyday speech keeps the word's own p: וּפָשׁוּט is said "u-pashut",
  not "u-fashut". Words whose own sound is f (וּפוֹרְמָט) are left alone.
- a בּ/כּ/פּ that the reviewed phonemes (`ph`) say is hard (b/k/p) but has no dagesh in the text,
  usually after a prefix (וּפְלָאגִין -> u-plagin), gets its dagesh, so it is not read v/ch/f.
- stress: F5 reads the Phonikud stress mark (U+05AB, placed on a stressed syllable that is not
  the last one). Dicta left stale marks that disagree with the reviewed phonemes (טוֹקֶ֫נִים read
  TOkenim). The marks are rebuilt from the stress in `ph`, and STRESS fixes words whose `ph` is
  itself wrong (loanwords like טוֹקֶן, מוֹדֶל, אִינְטֶרְנֶט are stressed early in Israeli speech).
- vocal shva: the meteg (U+05BD) tells F5 to say "e" for a shva. Dicta put it on word-initial
  clusters that everyday Hebrew says without a vowel (סְֽפָרִים read se-farim, not sfarim). It is
  dropped at the start of a stem when the letter is not י/ל/מ/נ/ר and the next one is not guttural.
"""
import json, re, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
NARR = json.loads((ROOT / "tools/narration_he.json").read_text("utf-8"))
DAGESH, HOLAM, KK = "ּ", "ֹ", "ׇ"
HARD = {"פ": ("p", "f"), "כ": ("k", "χ"), "ב": ("b", "v")}

KEEP_F = ("וּפוֹרְמָט",)

OLE = "\u05ab"
VOWELS = set(chr(c) for c in range(0x05B1, 0x05BC)) | {KK}
# bare word (no niqqud) -> stressed syllable counted from the end (1 = last). Prefixes are added below.
STRESS = {
    "טוקן": 2, "טוקנייזר": 3, "פלט": 2, "אחרת": 2, "חושפת": 2, "אינטרנט": 3,
    "רובריק": 2, "ג׳יילברייק": 2, "ג׳ייסון": 2, "סיסטם": 2, "איייג׳נט": 2, "אייג׳נט": 2,
    "אסיסטנט": 2, "אינישיאלייז": 4, "טריינינג": 2, "גראונדינג": 3, "גארדריילס": 2,
    "מאמת": 1, "וקטור": 2, "מסתימת": 2, "פלאגין": 2, "שניים": 2, "אילו": 2, "איפה": 2,
    "שרת": 0, "שרתי": 0,   # server: sha-RAT, was read SHA-rat
}
# words F5 still stresses wrongly with correct marks (heard by Asaf): respelled as a nudge
RESPELL = {
    "בַּטֵּ֫לֵפוֹן": "בַּטֶּ֫לֶפוֹן",            # TE-le-fon, segol as in everyday spelling
    "וּמַאֲמָרִים": "וּמַאֲמָרִ֫ים",          # ma-a-ma-RIM: mark the final syllable too
    "בְּֽפ֫וֹעַל": "בְּֽפֹ֫ועַל",              # be-PO-al, not be-PU-al: holam on the פ, as Phonikud writes it
    "סְבִיב": "סָבִיב",                      # sa-VIV (Dicta gave a shva)
    "גֵ֫׳יְיסוֹן": "ג׳ֵ֫ייסוֹן",               # JEY-son: F5 read the tsere before the geresh as kamatz
    "אַנְגִ׳ינִ֫ירִינְג": "אֶנְגִ׳ינִ֫ירִינְג",     # EN-ji-NI-ring
}
# milra words F5 still reads milel when they are unmarked (heard by Asaf): 0 = mark the last syllable
STRESS.update({w: 0 for w in ("מודל", "חיים", "קטנים", "הזיה", "הזיות", "סיבה", "שיחה", "שיחות", "לפספס")})
PREFIXES = ("", "ה", "ו", "ל", "ב", "כ", "מ", "ש", "וה", "שה", "כש", "כשה", "מה", "לה", "בה", "וב", "ול", "שב", "שבה", "שמ", "וכ")
STRESS = {p + w: n for w, n in STRESS.items() for p in PREFIXES}

def bare(w):
    return re.sub(r"[^\u05D0-\u05EA\u05F3']", "", w).replace("'", "׳")

def ph_stress(ph):
    """stressed syllable counted from the end, from the phonemes; None if unmarked"""
    p = re.sub(r"[^\w\u02c8]", "", ph)
    if "\u02c8" not in p:
        return None
    return len(re.findall(r"[aeiou]+", p.split("\u02c8", 1)[1]))

def nuclei(cl):
    """cluster index that carries the stress mark, one per syllable"""
    out = []
    for i, c in enumerate(cl):
        if not ("\u05D0" <= c[0] <= "\u05EA"):
            continue
        marks = set(c[1:])
        if c[0] == "ו" and marks & {HOLAM, DAGESH} and not marks & (VOWELS - {HOLAM}):
            # holam male / shuruk: the vowel of the previous letter when it has none of its own
            prev = cl[i - 1] if i else ""
            out.append(i - 1 if prev and "\u05D0" <= prev[0] <= "\u05EA" and not set(prev[1:]) & VOWELS else i)
        elif marks & VOWELS:
            out.append(i)
    return out

SHVA, VSHVA, GUTTURAL = "\u05b0", "\u05bd", "אהחע"

def fix_vocal_shva(cl):
    """drop the vocal-shva mark where Israeli speech has a plain cluster (sfarim, gvul, ha-pkudot)"""
    L = [i for i, c in enumerate(cl) if "\u05D0" <= c[0] <= "\u05EA"]
    for n, i in enumerate(L[:2]):
        c = cl[i]
        if VSHVA not in c or SHVA not in c or n + 1 >= len(L):
            continue
        nxt = cl[L[n + 1]][0]
        if nxt in GUTTURAL or nxt == c[0]:
            continue
        first = cl[L[0]]
        if n == 0 and c[0] in "גדזסצקתפט":
            cl[i] = c.replace(VSHVA, "")
        elif n == 1 and set(first[1:]) & (VOWELS - {SHVA}) and (
                (c[0] in "גדזסצקתפט" and first[0] in "הובלכמש") or (c[0] == "ב" and first[0] in "הב" and "\u05b7" in first)):
            cl[i] = c.replace(VSHVA, "")
    return cl

def fix_stress(cl, ph):
    letters = [c for c in cl if "\u05D0" <= c[0] <= "\u05EA"]
    gnuva = bool(letters) and letters[-1][0] in "חעה" and "\u05b7" in letters[-1]
    n = STRESS.get(bare("".join(cl)))
    if n is None:
        n = ph_stress(ph)
        if n is None:
            return cl
        if n > 1 and not any(OLE in c for c in cl):
            return cl  # Phonikud leaves these unmarked (וּמָה): keep as is
        if gnuva:
            n += 1  # יוֹדֵ֫עַ: the mark goes before the furtive patah
        elif n == 1 and re.search("(ים|ות|ה)$", bare("".join(cl))) and len(nuclei(cl)) > 1:
            n = 0   # unmarked milra plurals/feminines were read milel (קטנים, הזיה, סיבה): mark the end
    nu = nuclei(cl)
    if n == 0:                            # explicit mark on the last syllable
        cl = [c.replace(OLE, "") for c in cl]
        if nu:
            cl[nu[-1]] += OLE
        return cl
    if n == 1:
        return [c.replace(OLE, "") for c in cl] if not gnuva else cl
    if len(nu) < n:
        return cl
    cl = [c.replace(OLE, "") for c in cl]
    cl[nu[-n]] += OLE
    return cl

HOOK = {"הוק", "ההוק", "הוקס", "הוקים", "וההוק", "בהוק"}   # English "hook": huk, not hok

def _fix_word(w, ph):
    w = w.replace(KK, HOLAM)
    b = bare(w)
    if b in HOOK:
        w = w.replace("וֹק", "וּק")
    if "פרומפט" in b:                    # prompt: no vowel on the final פ
        w = w.replace("פְּט", "פּט").replace("פֵּט", "פּט")
    if w.startswith("וּפ") and not w.startswith("וּפּ") and not any(w.startswith(k) for k in KEEP_F):
        w = "וּפּ" + w[3:]
    # split into letter + its marks (marks may come in any order, dagesh often after the vowel)
    cl = re.findall(r"[\u05D0-\u05EA][\u0591-\u05C7]*|.", w)
    for letter, (hard, soft) in HARD.items():
        if hard in ph and soft not in ph:
            cl = [c + DAGESH if c[0] == letter and DAGESH not in c else c for c in cl]
    cl = fix_stress(fix_vocal_shva(cl), ph)
    if "שיח" in b:                       # שִׂיחָה: F5 read the sin as shin; samekh sounds the same
        cl = ["ס" + c[1:].replace("\u05c2", "") if c[0] == "ש" and "\u05c2" in c else c for c in cl]
    w = "".join(cl)
    # geresh: F5 says ג'/צ'/ז' (j, ch, zh) with an ASCII apostrophe; with ׳ it dropped the sound
    # (tested: אֶנְגִ'ינִירִינְג was heard as "engineering", אֶנְגִ׳ינִירִינְג as "engnirring")
    core = w.rstrip(".,:;?!\"")
    return (RESPELL.get(core, core) + w[len(core):]).replace("\u05f3", "'")

# English terms: the course text already spells them (with niqqud); Dicta's niqqud mangled many
# (tool -> tol, system -> sistam). Key: the bare course-text word. Value: the F5 spelling, with the
# stress mark on the English stressed syllable (on the last one too, where F5 needs it).
TERMS = {
    "אין": "אִין", "אינישיאלייז": "אִינִ֫ישַׁלַייז", "אייג׳נט": "אֵ֫ייגֶ׳נְט", "אייצ׳": "אֵייצ׳",
    "אם": "אֶם", "באם": "בְּֽאֶם", "אמבדינגס": "אֶמְבֶּ֫דִינְגְס", "אנג׳ינירינג": "אֶנְגִ׳ינִ֫ירִינְג",
    "אסיסטנט": "אַסִ֫יסְטֶנְט", "גראונדינג": "גְּרָ֫אוּנְדִּינְג", "ג׳יילברייק": "גֵ֫׳יילְבְּרֵייק",
    "גארדריילס": "גַ֫ארְדְרֵיילְס", "דיסטריביושן": "דִּיסְטְרִיבְּי֫וּשֶׁן", "היומן": "הְי֫וּמֶן",
    "הרנס": "הַ֫רְנֶס", "האקינג": "הָ֫אקִינְג", "הלוסיניישן": "הָלוּסִינֵ֫יישֶׁן", "הוקס": "הוּקְס",
    "וינדואו": "וִ֫ינְדוֹ", "ואיוולס": "וְֽאִיוָ֫לְס", "זירו": "זִ֫ירוֹ", "טיונינג": "טְי֫וּנִינְג",
    "טריינינג": "טְרֵ֫יינִינְג", "טרייסינג": "טְרֵ֫ייסִינְג", "טימינג": "טַ֫יימִינְג",
    "טוקנים": "טוֹקֶנִ֫ים", "טוקנייזר": "ט֫וֹקֶנַייזֶר", "טול": "טוּל", "לופ": "לוּפּ",
    "סטייטלס": "סְטֵ֫ייטְלֶס", "סקילז": "סְקִילְז", "סיסטם": "סִ֫יסְטֶם", "סמפלינג": "סֶ֫מְפְּלִינְג",
    "סנדבוקס": "סַ֫נְדְבּוֹקְס", "פרומפט": "פְּרוֹמְט", "פיו": "פְיוּ", "פיין": "פַיין",
    "קשינג": "קֶ֫שִׁינְג", "קולינג": "ק֫וֹלִינְג", "קונטקסט": "ק֫וֹנְטֶקְסְט", "ריוויו": "רִיוְי֫וּ",
    "ריוורד": "רִיווֹ֫רְד", "רובריק": "ר֫וּבְּרִיק",
}
# "prompt": F5 sometimes said prom-pet; without the second פ it is the everyday "promt".
# After a prefix the פ stays hard, as Israelis say it (be-promt, not bi-fromt).
PROMPT = {"פְּרוֹמְפּט": "פְּרוֹמְט", "הַפְּרוֹמְפּט": "הַפְּרוֹמְט", "בִּפְרוֹמְפּט": "בְּֽפְּרוֹמְט",
          "לִפְרוֹמְפּט": "לְֽפְּרוֹמְט", "פְּרוֹמְפּטִים": "פְּרוֹמְטִ֫ים"}

def fix_word(w, ph, tw=""):
    core = tw.rstrip(".,:;?!\"")
    # unvocalized text is Hebrew (אם, אין) unless the word is one of these loanwords
    if bare(core) in TERMS and (re.search("[\u05b0-\u05bc]", core) or bare(core) in ("טוקנים", "פרומפט")):
        return (TERMS[bare(core)] + tw[len(core):]).replace("\u05f3", "'")
    w = _fix_word(w, ph)
    core = w.rstrip(".,:;?!\"")
    return PROMPT.get(core, core) + w[len(core):]

# Phonikud (the model's training text) writes a letter's marks in this order: shin/sin dot, dagesh,
# vowel, vocal-shva mark, stress mark. Dicta often puts the dagesh after the vowel, and F5 then
# softened ב/כ/פ (harve, madvik). Sort every letter's marks into the training order.
ORDER = {"\u05c1": 0, "\u05c2": 0, DAGESH: 1, "\u05bd": 3, OLE: 4}

def canon(t):
    return re.sub(r"[\u0591-\u05C7]{2,}", lambda m: "".join(sorted(m.group(0), key=lambda c: ORDER.get(c, 2))), t)

def f5_text(key, text):
    n = NARR.get(key, {})
    if n.get("text") != text or not n.get("piper"):
        return None
    words, phs = n["piper"].split(), n.get("ph", "").split()
    if len(words) != len(phs):
        return canon(" ".join(w.replace(KK, HOLAM) for w in words))
    tws = text.split()
    if len(tws) != len(words):
        tws = [""] * len(words)
    out = " ".join(fix_word(w, p, t) for w, p, t in zip(words, phs, tws))
    # MCP as one word, stressed at the end: as three words F5 said "em si fi" (tested 2026-12-22)
    out = re.sub("אֶם סִי פ[\u05b4\u05bc]+י", "אֶמְסִיפ\u05bc\u05b4\u05abי", out)
    return canon(out)

if __name__ == "__main__":
    lines = json.load(open(sys.argv[1], encoding="utf-8"))
    for l in lines:
        t = f5_text(l["key"], l["text"])
        src = NARR.get(l["key"], {}).get("piper", "")
        if t and t != src:
            for a, b in zip(src.split(), t.split()):
                if a != b: print(a, "->", b)
