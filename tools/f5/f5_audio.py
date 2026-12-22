"""Record narration with F5-TTS Hebrew in Shaul Amsterdamski's voice (cloned from tools/f5/ref.wav).

Model: F5-TTS Hebrew v2 (huggingface.co/Yzamari/f5tts-hebrew-v2, Apache-2.0), trained on SASPEECH and
other Hebrew speech with vocalized text. Text: the reviewed niqqud from tools/narration_he.json (see f5_text.py).

  python tools/f5/f5_audio.py lines.json --models models --out audio --shard 0 --shards 20
  python tools/f5/f5_audio.py lines.json --manifest-only --out audio

Each shard records only its sentences whose recipe changed, into --out.
--manifest-only then rebuilds audio/manifest.json from the files and removes stale ones.
"""
import argparse, hashlib, json, pathlib, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from f5_text import f5_text  # noqa: E402

ENGINE = "f5-hebrew-v2|ref1|nfe32|v1"
REF = json.loads((HERE / "ref.json").read_text("utf-8"))

ap = argparse.ArgumentParser()
ap.add_argument("lines")
ap.add_argument("--models", default="models")
ap.add_argument("--out", default="audio")
ap.add_argument("--shard", type=int, default=0)
ap.add_argument("--shards", type=int, default=1)
ap.add_argument("--force", action="store_true")
ap.add_argument("--manifest-only", action="store_true")
ap.add_argument("--new", default="", help="with --manifest-only: folder of freshly recorded mp3s to move into --out")
a = ap.parse_args()

lines = sorted(json.load(open(a.lines, encoding="utf-8")), key=lambda l: l["key"])
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)

def text_for(l):
    return f5_text(l["key"], l["text"]) or l["text"]

# another take of a sentence whose default take came out badly (a different random seed)
TAKE = {"14be1a86": 1, "96b39154": 1,
        # 2026-12-21: "promet" (4d3c6086, e8297455); soft ב read hard: bebitachon, bebakasha, ubasof
        "4d3c6086": 2, "e8297455": 2, "49e5b28a": 1, "3ea092fc": 1, "fa9a91ad": 1}

def recipe(l):
    t = TAKE.get(l["key"], 0)
    return hashlib.sha1(f"{ENGINE}|{REF['vocalized']}|{text_for(l)}{'|take%d' % t if t else ''}".encode()).hexdigest()[:12]

man_path = out / "manifest.json"
old = json.loads(man_path.read_text("utf-8")) if man_path.exists() else {}
old_rec = old.get("recipes", {})

if a.manifest_only:
    fresh = set()
    if a.new and pathlib.Path(a.new).is_dir():
        for f in pathlib.Path(a.new).glob("*.mp3"):
            f.replace(out / f.name); fresh.add(f.stem)
    keep = {l["key"] for l in lines}
    for f in out.glob("*.mp3"):
        if f.stem not in keep:
            f.unlink(); print("removed", f.name)
    have = [l for l in lines if (out / f"{l['key']}.mp3").exists()]
    # a file recorded now gets its F5 recipe; any other keeps its old recipe, so a stale take is redone next run
    rec = {l["key"]: recipe(l) if l["key"] in fresh else old_rec.get(l["key"], "") for l in have}
    stale = [k for k, r in rec.items() if r != recipe(next(l for l in lines if l["key"] == k))]
    if stale:
        print("::warning::", len(stale), "sentences still have older audio; the next run records them")
    man = {"voice": "shaul", "engine": "f5-tts-hebrew",
           "items": {l["key"]: l["text"] for l in have}, "recipes": rec}
    man_path.write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print("manifest:", len(have), "sentences,", len(fresh), "new")
    raise SystemExit

mine = lines[a.shard::a.shards]
todo = [l for l in mine if a.force or old_rec.get(l["key"]) != recipe(l) or not (out / f"{l['key']}.mp3").exists()]
print(f"shard {a.shard}/{a.shards}: {len(mine)} sentences, {len(todo)} to record", flush=True)

if todo:
    import numpy as np, soundfile as sf, torch
    from importlib.resources import files
    from omegaconf import OmegaConf
    from f5_tts.infer.utils_infer import load_model, load_vocoder, infer_process
    from f5_tts.model import DiT
    import torchaudio
    # torchaudio.load needs torchcodec, whose wheels expect CUDA; on a CPU-only runner read the clip with soundfile
    def _load(path, *args, **kw):
        d, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return torch.from_numpy(d.T.copy()), sr
    torchaudio.load = _load
    m = pathlib.Path(a.models)
    cfg = OmegaConf.load(str(files("f5_tts").joinpath("configs/F5TTS_v1_Base.yaml")))
    model = load_model(DiT, OmegaConf.to_container(cfg.model.arch), str(m / "f5/model.safetensors"),
                       mel_spec_type="vocos", vocab_file=str(m / "f5/vocab.txt"), device="cpu")
    voc = load_vocoder("vocos", is_local=True, local_path=str(m / "vocos"), device="cpu")
    with tempfile.TemporaryDirectory() as tmp:
        for i, l in enumerate(todo, 1):
            torch.manual_seed(int(l["key"], 16) + 7919 * TAKE.get(l["key"], 0))   # same sentence, same take
            wav, sr, _ = infer_process(str(HERE / "ref.wav"), REF["vocalized"], text_for(l), model, voc,
                                       mel_spec_type="vocos", nfe_step=32, speed=1.0, device="cpu",
                                       show_info=lambda *x: None)
            w = pathlib.Path(tmp) / "x.wav"
            sf.write(w, np.concatenate([wav, np.zeros(int(sr * 0.45))]).astype(np.float32), sr)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(w), "-ac", "1",
                            "-codec:a", "libmp3lame", "-b:a", "48k", str(out / f"{l['key']}.mp3")], check=True)
            print(f"  {i}/{len(todo)} {l['key']}", flush=True)
