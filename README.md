# מעבדת AI בעברית

קורס אינטראקטיבי ומקורי בעברית על בינה מלאכותית: 12 שיעורים בשני מסלולים (יסודות ומתקדמים), עם אנימציות, כתוביות וקריינות.

## איך זה בנוי
- `index.html` – כל הקורס בקובץ אחד. תוכן השיעורים במערך `LESSONS`, והקריינות בשדה `s` של כל סצנה.
- `audio/` – קובץ MP3 לכל משפט קריינות, ו־`manifest.json` שאומר לדף אילו משפטים מוקלטים. שם הקובץ הוא גיבוב (FNV-1a) של המשפט, כך שמשפט ששונה מקבל קובץ חדש.
- `tools/extract-lines.mjs` – שולף את משפטי הקריינות מהדף, באותה חלוקה למשפטים שהדף משתמש בה.
- `tools/make_audio.py` – מייצר רק את הקבצים החסרים ומוחק קבצים שכבר לא בשימוש.
- `.github/workflows/narration-and-pages.yml` – בכל דחיפה: מייצר קריינות למשפטים חדשים, מוסיף אותה לריפו ומפרסם ל־GitHub Pages.

משפט בלי קובץ שמע מוקרא בקול של הדפדפן, ואם אין קול עברי, הכתוביות רצות לבד.

## הקול
הקריינות נוצרת ב־[Phonikud](https://github.com/thewh1teagle/phonikud) (ניקוד ופונמות בעברית) עם קול Piper, הכול רץ מקומית בלי מפתח API. המודלים ([phonikud-tts-checkpoints](https://huggingface.co/thewh1teagle/phonikud-tts-checkpoints)) ברישיון CC BY-NC 4.0, לשימוש לא מסחרי וחינוכי. להחלפת קול: לשנות את `VOICE` ב־workflow (`shaul` או `michael`) ולהריץ אותו ידנית.

## קול Google (מומלץ)
אם בריפו מוגדר secret בשם `GOOGLE_TTS_API_KEY`, ה־Action מקליט בקול Google Chirp 3 HD בעברית (`GOOGLE_VOICE` ב־workflow). מונחים באנגלית מוחלפים לפני השליחה לפי `tools/google_say.tsv`. בלי המפתח נשאר הקול הפתוח, עם מילון ההגייה `tools/lexicon.tsv`.

## הרצה מקומית
```bash
node tools/extract-lines.mjs index.html > lines.json
pip install -r tools/requirements.txt   # Python 3.12
python tools/make_audio.py lines.json --models models
python -m http.server   # ואז http://localhost:8000
```
