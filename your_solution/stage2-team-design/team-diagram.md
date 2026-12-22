# דיאגרמת הצוות

הסוכנים לא מדברים זה עם זה: כל הודעה עוברת דרך סוכן הנסיעות ונרשמת ב-`trace`. סוכן עם וטו מסומן בגבול אדום.

## מבנה הצוות

```mermaid
flowchart TD
    IN[/"תרחיש sX.json"/]
    TA["travel_agent<br/>סוכן הנסיעות (מנהל)<br/>בדיקת סכמה, שעות ושבת בקוד"]
    DOC["documents<br/>דרכונים ומסמכי כניסה"]
    ITI["itinerary<br/>תחבורה, מלון ולוח זמנים"]
    ACC["accessibility<br/>מדרגות וצמחונות"]
    BUD["budget<br/>תקציב קבוצתי ואישי"]
    OUT[/"trip_plan_sX.json<br/>trace_sX.json"/]
    HUM(["נועה: החלטה אנושית"])

    IN --> TA
    TA <-->|"מטיילים ויעדים / יעדים כשרים ומסמכים"| DOC
    TA <-->|"יעד ותיקונים / הצעה"| ITI
    TA <-->|"הצעה / אישור או וטו"| ACC
    TA <-->|"הצעה ו-tradeoffs / עלות, אישור או וטו"| BUD
    TA -->|"feasible"| OUT
    TA -->|"infeasible: שאלה ו-2 חלופות"| HUM
    HUM -.-> OUT

    classDef veto stroke:#c0392b,stroke-width:3px
    class DOC,ACC,BUD veto
```

## סדר ההודעות בריצה אחת

```mermaid
sequenceDiagram
    participant TA as travel_agent
    participant DOC as documents
    participant ITI as itinerary
    participant ACC as accessibility
    participant BUD as budget

    TA->>DOC: מטיילים, תאריכים, יעדים מותרים
    DOC-->>TA: יעדים כשרים ומסמכים נדרשים (או וטו על יעד)
    Note over TA: בוחר יעד מתוך הכשרים
    loop עד 3 סבבי תיקון
        TA->>ITI: יעד, תרחיש, וסיבות פסילה מהסבב הקודם
        ITI-->>TA: הצעה: transport, lodging, days
        Note over TA: בדיקה בקוד: סכמה, מזהים, ימים, שעות, שבת, חפיפות
        TA->>ACC: הצעה ופרופיל המטיילים
        ACC-->>TA: אישור או וטו (מדרגות, צמחונות)
        TA->>BUD: הצעה, מסמכים ותקציבים
        BUD-->>TA: עלות ואישור או וטו
    end
    TA->>BUD: טיוטת tradeoffs
    BUD-->>TA: אישור הנימוקים המספריים או וטו
    alt כל הבודקים אישרו
        Note over TA: trip_plan עם status feasible
    else וטו פתוח אחרי 3 סבבים, או שאין יעד כשר
        Note over TA: status infeasible, שאלה לנועה ולפחות 2 חלופות
    end
```
