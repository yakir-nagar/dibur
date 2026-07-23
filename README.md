<div dir="rtl">

# דיבור (Dibur) 🎙️

**הכתבה קולית בעברית ובאנגלית למק — מקומית לגמרי, בחינם, בקוד פתוח.**

מקישים על ⌥ (Option) הימני בכל מקום במק, מדברים, מקישים שוב — והטקסט מודבק לשדה שבו עמדתם. התמלול רץ על ה-GPU של המק (Whisper מכוון-עברית של [ivrit.ai](https://huggingface.co/ivrit-ai)). שום הקלטה ושום טקסט לא עוזבים את המחשב. בלי מנוי, בלי חשבון, בלי אינטרנט.

## מה זה יודע לעשות

- **הכתבה בכל אפליקציה** — הטקסט מודבק ישר לשדה הממוקד
- **עברית + אנגלית מעורבבות** באותו משפט
- **שני מצבי הקלטה** — הקשה-הקשה, או החזקת המקש ודיבור (Push-to-Talk)
- **פיסוק בדיבור** — אומרים "נקודה", "פסיק", "סימן שאלה", "שורה חדשה" ומקבלים ". , ? ⏎"
- **למידה אישית** — תיקנתם מילה פעם אחת? היא תתוקן אוטומטית בכל תמלול הבא, כולל עם תחיליות (ו/ה/ב/כ/ל/מ/ש)
- **היסטוריה עם חיפוש** מלא (SQLite FTS)
- **Esc מבטל** — באמצע הקלטה או באמצע עיבוד
- אינדיקטור צף בזמן הקלטה, צלילי משוב עדינים, ערכה כהה/בהירה

## דרישות

- מק עם Apple Silicon (M1 ומעלה), macOS 14+
- ‏[Homebrew](https://brew.sh) עם Python‏ 3.12–3.14: `brew install python@3.13`
- Xcode Command Line Tools: ‏`xcode-select --install`
- ‏~4GB דיסק פנוי (מודל התמלול 1.6GB)

## התקנה

```bash
git clone https://github.com/yakirnagar/dibur.git
cd dibur
bash scripts/setup.sh          # venv + תלויות + קומפילציית whisper.cpp עם Metal (~5 דק')
bash scripts/download_model.sh # מודל התמלול (1.6GB, חד-פעמי)
bash scripts/make_app_bundle.sh
cp -R dist/Dibur.app /Applications/
open /Applications/Dibur.app
```

### הרשאות (חד-פעמי)

1. **מיקרופון** — יקפוץ אישור בהקלטה הראשונה, אשרו
2. **Accessibility** — הגדרות המערכת ← פרטיות ואבטחה ← Accessibility ← + ← Dibur
   (בלעדיה המקש הגלובלי וההדבקה לא עובדים)
3. אחרי מתן הרשאה — צאו מהאפליקציה והפעילו שוב

### הפעלה אוטומטית (רשות)

הגדרות המערכת ← General ← Login Items ← + ← Dibur

## שימוש

| פעולה | איך |
|---|---|
| הכתבה | ⌥ ימני ← מדברים ← ⌥ ימני |
| Push-to-Talk | מחזיקים ⌥ ימני, מדברים, משחררים (במצב המתאים) |
| ביטול | Esc בזמן הקלטה או עיבוד |
| פתיחת החלון | לחיצה ארוכה על ⌥ ימני |
| תיקון מילה | בחלון ← תמלולים ← לחיצה על מילה |

## שאלות

**למה ⌥ ימני?** ‏Ctrl+Space תפוס אצל רוב דוברי העברית להחלפת שפה. ⌥ ימני פנוי, נוח, ולא מתנגש בכלום.

**זה באמת פרטי?** כן. אין שום קריאת רשת בקוד חוץ מהורדת המודל החד-פעמית. בדקו בעצמכם — זה כל הרעיון של קוד פתוח.

**איך זה מהיר?** ‏whisper.cpp מקומפל עם Metal ורץ על ה-GPU. משפט טיפוסי מתומלל בפחות משנייה על M-series.

</div>

---

## English

**Dibur** ("speech" in Hebrew) is a free, open-source, fully-local dictation app for macOS, tuned for Hebrew + English. Tap right-Option anywhere, speak, tap again — the text lands in the focused field. Transcription runs on the Apple GPU via whisper.cpp with [ivrit.ai](https://huggingface.co/ivrit-ai)'s Hebrew-tuned Whisper model. Nothing ever leaves your machine.

**Install:** clone, then `bash scripts/setup.sh && bash scripts/download_model.sh && bash scripts/make_app_bundle.sh`, copy `dist/Dibur.app` to Applications, grant Microphone + Accessibility. Requires Apple Silicon, Homebrew Python 3.12–3.14, Xcode CLT.

Features: toggle & push-to-talk modes, spoken punctuation (Hebrew), a self-improving personal vocabulary (fix a word once — it's fixed forever, Hebrew prefixes included), FTS-searchable history, Esc to cancel even mid-transcription.

## Credits

- Transcription: [whisper.cpp](https://github.com/ggml-org/whisper.cpp) via [pywhispercpp](https://github.com/absadiki/pywhispercpp), model by [ivrit.ai](https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ggml)
- The record→transcribe→paste workflow was inspired by the [MyWhisper](https://github.com/MatanCH2020/MyWhisper) Windows project — thanks! Dibur is an independent implementation.

## License

[MIT](LICENSE) — do whatever you want with it.
