# Building tools/narration_he.json (run locally, not in the Action)

Needs Python 3.12 with `dicta-onnx`, `phonikud==0.4.1`, `phonikud-onnx`, and the models
`dicta-1.0.onnx` (github.com/thewh1teagle/dicta-onnx releases) and `phonikud-1.0.int8.onnx`.
Model and lines paths are set at the top of `piper_nikud.py`; lines.json comes from `tools/extract-lines.mjs`.

1. `fixniq.py` holds the niqqud corrections (rules + a FIX list of reviewed words).
2. `piper_nikud.py` vocalizes every sentence with Dicta, applies the fixes, copies Phonikud's stress,
   stresses plural endings on the last syllable, voices be-/le-/ke- prefixes, and writes `piper` and `ph`.

Add a word to FIX in fixniq.py, re-run piper_nikud.py from the repo root, commit; the Action re-records only changed sentences.
