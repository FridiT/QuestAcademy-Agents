# הקוד של הפרויקט

צוות של חמישה סוכנים ב-Python, ב-`solver.py`, לפי התכנון בשלבים 2 עד 4. כל סוכן הוא מחלקה: `DocumentsAgent`, `ItineraryAgent`, `AccessibilityAgent`, `BudgetAgent`, ו-`TravelAgent` שמנהל אותם. הסוכנים דטרמיניסטיים: הם מבצעים את הכללים שכתובים בפרומפטים בקוד, בלי מודל שפה. לכן אין קריאות לרשת ואין צורך במפתחות API.

## איך מריצים

מתיקיית השורש של הריפו, עם Python 3.8 ומעלה, בלי התקנות:

```bash
python3 your_solution/yourProjectCode/solver.py --all
python3 instructions_and_data/selfValidationTool/validate.py
```

הפקודה הראשונה כותבת ל-`your_solution/outputs/` את `trip_plan_sX.json` ואת `trace_sX.json` לכל אחד מ-s1 עד s4. הפקודה השנייה בודקת אותם. אפשר גם להריץ תרחיש אחד: `--scenario s2`. ב-Windows, אם `python3` לא מוכר, מריצים עם `python`. אם הבודק העצמי נופל ב-`UnicodeEncodeError` (קורה כשהפלט מופנה לקובץ או לצינור), מריצים אותו עם `python3 -X utf8 instructions_and_data/selfValidationTool/validate.py`.

## מה יש כאן

| קובץ | מה זה |
|---|---|
| `solver.py` | הצוות: חמשת הסוכנים, בדיקת הקוד (`code_check`) וההרצה |
| `tools/make_test_inputs.py` | בונה את קבצי `test_input.json` של שלב 3 מתוך חבילת הנתונים |
| `.env.example` | ריק בכוונה: הפתרון לא משתמש במפתחות |

## איך הצוות עובד, בקצרה

1. **documents:** בודק כל יעד מול `rules.json`: חו"ל, תוקף דרכון ומסמכים. יעד שנפסל נרשם ב-trace עם הסיבה.
2. **מסגרות:** `ItineraryAgent` מייצר את כל צירופי התחבורה והלינה ליעד, רק ממזהים בחבילה. `BudgetAgent` מתמחר כל צירוף, ו-`AccessibilityAgent` בודק את המלון. `TravelAgent` בוחר את הצירוף הטוב ביותר.
3. **ימים:** `ItineraryAgent` בונה ימים לפי הרצונות. הפעילויות נמצאות בתוך שעות הפתיחה, כולל `hours_override` ושבת, ובלי חפיפות.
4. **בדיקות:** `code_check`, ‏accessibility ו-budget. כל פסילה חוזרת ל-itinerary לתיקון, עד 3 סבבים.
5. **סיום:** `feasible` עם `tradeoffs` שהנימוקים המספריים בהם אומתו אצל budget. או `infeasible` עם `violated_constraints`, חלופות עם `relaxes` (passport, budget, abroad_only, ובמידת הצורך everyone_travels), ושאלה אחת לנועה.

כל הודעה נרשמת ב-trace עם `step`, `agent`, `action`, `summary`, `round`.
