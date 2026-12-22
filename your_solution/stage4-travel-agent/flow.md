# תרשים זרימה

כל חץ הוא הודעה שעוברת דרך סוכן הנסיעות ונרשמת ב-`trace`. הסוכנים המתמחים לא מדברים זה עם זה. `code_check` היא בדיקה בקוד, לא סוכן.

```mermaid
flowchart TD
    S[/"תרחיש sX.json"/] --> TA0["travel_agent: פותח משימה<br/>round = 1"]
    TA0 --> DOC["documents:<br/>דרכונים, abroad_only, מסמכים"]
    DOC --> E0{"נשאר יעד כשיר?"}
    E0 -->|"לא"| ESC
    E0 -->|"כן"| FR["itinerary: צירופי תחבורה x לינה<br/>budget מתמחר, accessibility בודק מלון"]
    FR --> E1{"יש צירוף בתקציב<br/>ביעד כשיר כלשהו?"}
    E1 -->|"לא"| ESC
    E1 -->|"כן"| ITI1["itinerary: ימים<br/>לכל יעד כשיר"]

    ITI1 --> CC
    REV["itinerary: הצעה מתוקנת<br/>עם addressed_vetoes"] --> CC

    CC["code_check:<br/>סכמה, מזהים, ימים, שעות,<br/>שבת, hours_override, חפיפות"] --> ACC["accessibility:<br/>מדרגות, צמחונות"]
    ACC --> BUD["budget:<br/>עלות כוללת ואישית"]
    BUD --> SEL["travel_agent: בוחר יעד<br/>(בסבב 1 בלבד)"]
    SEL --> V{"יש וטו פתוח?"}

    V -->|"כן"| R{"round קטן מ-3?"}
    R -->|"כן: round + 1,<br/>כל הפסילות יחד"| REV
    R -->|"לא"| ESC

    V -->|"לא"| TR["travel_agent:<br/>טיוטת tradeoffs"]
    TR --> BT["budget:<br/>אימות נימוקים מספריים"]
    BT --> TV{"נימוקים נתמכים?"}
    TV -->|"לא: מתקנים את הנימוק,<br/>לא את התוכנית"| TR
    TV -->|"כן"| OK[/"trip_plan: feasible<br/>+ trace"/]

    ESC["travel_agent: escalate<br/>violated_constraints"] --> ALT["itinerary: חלופה לכל אילוץ משוחרר<br/>budget / passport / abroad_only / everyone_travels"]
    ALT --> ALTC["code_check, accessibility, budget<br/>(ו-documents אם צריך)<br/>עד 2 תיקונים, בסבב הנוכחי"]
    ALTC --> A2{"לפחות 2 חלופות<br/>עברו?"}
    A2 -->|"כן"| INF[/"trip_plan: infeasible<br/>alternatives + question_for_human<br/>+ trace"/]
    A2 -->|"לא: ניסיון עם אילוץ אחר"| ALT
    INF --> HUM(["נועה מחליטה"])
```

## הערות
- **סבב 1:** itinerary מציע לכל יעד כשיר, וכל הצעה עוברת את כל הבדיקות. אחרי זה סוכן הנסיעות בוחר יעד אחד, והתיקונים בסבבים 2 ו-3 נעשים רק עליו.
- **הכנת החלופות:** היא לא סבב תיקון נוסף. היא נרשמת ב-`trace` בסבב 3, כי `round` לא עולה על 3.
- **תיקון נימוק:** כש-budget פוסל נימוק מספרי ב-`tradeoffs`, מתקנים רק את הטקסט לפי המספרים של budget. התוכנית לא משתנה, ולכן זה לא פותח סבב חדש.
