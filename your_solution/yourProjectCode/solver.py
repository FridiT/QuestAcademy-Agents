#!/usr/bin/env python3
"""
The Trip Quest: צוות סוכנים דטרמיניסטי ב-Python, בלי ספריות חיצוניות ובלי מפתחות API.

חמישה סוכנים, כל אחד מחלקה, לפי התכנון בשלב 2:
  DocumentsAgent      דרכונים, abroad_only ומסמכי כניסה (rules.json). פוסל יעדים.
  ItineraryAgent      מציע מסגרות (תחבורה x לינה) ובונה ימים לפי רצונות. מתקן לפי פסילות.
  AccessibilityAgent  מדרגות וצמחונות של כל מטייל ששובץ לפריט. פוסל.
  BudgetAgent         עלות כוללת ואישית לפי החבילה, תקציב, תקרות, ואימות נימוקים. פוסל.
  TravelAgent         המנהל: מסמכים, חיפוש יעד x תחבורה x לינה, מסלול, code_check, עד 3 סבבים,
                      ואז אישור או infeasible עם חלופות ושאלה לנועה.

הסוכנים לא קוראים זה לזה: רק TravelAgent מפעיל אותם, וכל הודעה נרשמת ב-trace.

הרצה מתיקיית השורש של הריפו:
    python3 your_solution/yourProjectCode/solver.py --all
    python3 your_solution/yourProjectCode/solver.py --scenario s2
"""
import argparse
import calendar
import datetime as dt
import itertools
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
DATA_DIR = os.path.join(REPO, 'instructions_and_data', 'data')
SCEN_DIR = os.path.join(REPO, 'instructions_and_data', 'scenarios')
OUT_DIR = os.path.join(REPO, 'your_solution', 'outputs')

DOW = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
MAX_ROUNDS = 3
DAY_START = 8 * 60          # בימי האמצע לא מתחילים לפני 08:00
DAY_END = 24 * 60
STEP_MIN = 15               # רזולוציית השיבוץ
WISH_QUIET, WISH_NATURE, WISH_NIGHT = 'שקט', 'טבע', 'חיי לילה'
RELAX_ORDER = ['passport', 'budget', 'abroad_only', 'everyone_travels']
RELAX_HE = {'passport': 'כלל הדרכון', 'budget': 'התקציב', 'abroad_only': 'הדרישה לחו"ל',
            'everyone_travels': 'הדרישה שכולם נוסעים'}


# ---------------------------------------------------------------- helpers

def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def tmin(t):
    h, m = t.split(':')
    return int(h) * 60 + int(m)


def hhmm(m):
    return '%02d:%02d' % (m // 60, m % 60)


def d_of(s):
    return dt.date.fromisoformat(s)


def dow(date):
    return DOW[date.weekday()]


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def num(x):
    """מספר שלם כשאפשר, כדי שה-JSON ייראה נקי."""
    r = round(x, 2)
    return int(r) if r == int(r) else r


def ils(x):
    return '{:,}'.format(num(x))


def partitions(ids):
    """כל החלוקות של המטיילים לחדרים של 1 או 2."""
    if not ids:
        yield []
        return
    first, rest = ids[0], ids[1:]
    for p in partitions(rest):
        yield [[first]] + p
    for j, other in enumerate(rest):
        for p in partitions(rest[:j] + rest[j + 1:]):
            yield [[first, other]] + p


class World:
    """חבילת הנתונים. זה המקור היחיד לעובדות."""

    def __init__(self, data_dir=DATA_DIR):
        self.rules = load(os.path.join(data_dir, 'rules.json'))
        self.transport = {t['id']: t for t in load(os.path.join(data_dir, 'transport.json'))}
        self.hotels = {h['id']: h for h in load(os.path.join(data_dir, 'hotels.json'))}
        self.acts = {a['id']: a for a in load(os.path.join(data_dir, 'activities.json'))}

    def dest(self, city):
        return self.rules['destinations'][city]

    def hours(self, act, date):
        o = act.get('hours_override', {}).get(dow(date))
        return (tmin(o[0]), tmin(o[1])) if o else (tmin(act['open']), tmin(act['close']))


class Trace:
    def __init__(self):
        self.events = []

    def log(self, agent, action, summary, rnd):
        assert action in ('propose', 'veto', 'revise', 'approve', 'escalate')
        self.events.append({'step': len(self.events) + 1, 'agent': agent, 'action': action,
                            'summary': summary, 'round': min(rnd, MAX_ROUNDS)})


class Scenario:
    def __init__(self, raw):
        self.raw = raw
        self.id = raw['scenario_id']
        self.start = d_of(raw['trip']['start_date'])
        self.end = d_of(raw['trip']['end_date'])
        self.nights = (self.end - self.start).days
        self.dates = [self.start + dt.timedelta(days=k) for k in range(self.nights + 1)]
        self.budget = raw['group_budget_ils']
        self.abroad_only = raw.get('abroad_only', False)
        self.allowed = raw['destinations_allowed']
        self.travelers = {t['id']: t for t in raw['travelers']}
        self.ids = [t['id'] for t in raw['travelers']]

    def name(self, i):
        return self.travelers[i].get('name', i)

    def wants(self, i, wish):
        return wish in (self.travelers[i].get('wishes') or [])


# ---------------------------------------------------------------- agents

class DocumentsAgent:
    name = 'documents'

    def __init__(self, world):
        self.w = world

    def check_destination(self, scn, city, traveler_ids, relax=()):
        info = self.w.dest(city)
        reasons, blocked = [], []
        if scn.abroad_only and not info['abroad'] and 'abroad_only' not in relax:
            reasons.append({'kind': 'abroad_only', 'traveler_ids': [],
                            'text': 'abroad_only: %s (%s) אינה בחו"ל, וההנהלה דורשת יעד בחו"ל' % (info['name'], city)})
        pr = info.get('passport')
        if pr and 'passport' not in relax:
            if pr['type'] == 'schengen':
                need = add_months(scn.end, pr['min_validity_months_after_departure'])
            else:
                need = scn.end
            for i in traveler_ids:
                exp = d_of(scn.travelers[i]['passport_expires'])
                if exp < need:
                    blocked.append(i)
                    reasons.append({'kind': 'passport', 'traveler_ids': [i],
                                    'text': 'דרכון: הדרכון של %s פג ב-%s, ו%s דורשת תוקף עד %s' % (
                                        scn.name(i), exp.isoformat(), info['name'], need.isoformat())})
        docs = [{'doc_id': d, 'traveler_ids': list(traveler_ids)} for d in info['documents']]
        return {'city': city, 'eligible': not reasons, 'reasons': reasons, 'blocked': blocked, 'documents': docs}

    def check_all(self, scn, relax=()):
        return {c: self.check_destination(scn, c, scn.ids, relax) for c in scn.allowed}


class BudgetAgent:
    name = 'budget'

    def __init__(self, world):
        self.w = world

    def compute(self, scn, plan):
        ids = plan['traveler_ids']
        info = self.w.dest(plan['destination'])
        per = {i: 0.0 for i in ids}
        cat = {'transport': 0.0, 'lodging': 0.0, 'activities': 0.0, 'documents': 0.0, 'local_transport': 0.0}

        def add(i, c, v):
            per[i] = per.get(i, 0.0) + v
            cat[c] += v

        for tr in plan.get('transport', []):
            for i in tr['traveler_ids']:
                add(i, 'transport', self.w.transport[tr['transport_id']]['price_pp'])
        for lo in plan.get('lodging', []):
            h = self.w.hotels[lo['hotel_id']]
            n = (d_of(lo['check_out']) - d_of(lo['check_in'])).days
            for room in lo['rooms']:
                price = h['room_price_per_night'][room['room_type']] * n
                for i in room['traveler_ids']:
                    add(i, 'lodging', price / len(room['traveler_ids']))
        for day in plan.get('days', []):
            for it in day['items']:
                for i in it['traveler_ids']:
                    add(i, 'activities', self.w.acts[it['activity_id']]['price_pp'])
        for d in plan.get('documents', []):
            for i in d['traveler_ids']:
                add(i, 'documents', self.w.rules['documents'][d['doc_id']]['fee_pp_ils'])
        for i in ids:
            add(i, 'local_transport', info['local_transport_pp_per_day'] * len(scn.dates))
        return {'total': num(sum(cat.values())), 'by_category': {k: num(v) for k, v in cat.items()},
                'per_traveler': {k: num(v) for k, v in per.items()}}

    def evaluate(self, scn, plan, relax=(), claimed_total=None):
        c = self.compute(scn, plan)
        vio = []
        if 'budget' not in relax:
            if c['total'] > scn.budget:
                vio.append({'kind': 'group', 'over': c['total'] - scn.budget,
                            'text': 'תקציב: העלות הכוללת %s ש"ח מעל התקציב של %s ש"ח' % (ils(c['total']), ils(scn.budget))})
            for i in plan['traveler_ids']:
                cap = scn.travelers[i].get('personal_budget_ils')
                if cap is not None and c['per_traveler'][i] > cap:
                    vio.append({'kind': 'personal', 'traveler_id': i, 'over': c['per_traveler'][i] - cap,
                                'text': 'תקרה אישית: העלות של %s היא %s ש"ח, מעל התקרה של %s ש"ח' % (
                                    scn.name(i), ils(c['per_traveler'][i]), ils(cap))})
        if claimed_total is not None and abs(claimed_total - c['total']) > 0:
            vio.append({'kind': 'claimed_total',
                        'text': 'budget.total המוצהר (%s) שונה מהחישוב (%s)' % (ils(claimed_total), ils(c['total']))})
        return {'action': 'veto' if vio else 'approve', 'computed': c, 'violations': vio}

    def verify_tradeoffs(self, scn, plan, tradeoffs):
        """כל טענה מספרית ב-tradeoffs (בשדה _claim) נבדקת מול החישוב."""
        c = self.compute(scn, plan)
        bad = []
        for t in tradeoffs:
            cl = t.get('_claim')
            if not cl:
                continue
            if 'personal_cost' in cl:
                i, v = cl['personal_cost']
                real = c['per_traveler'].get(i)
                cap = scn.travelers[i].get('personal_budget_ils')
                if real != v or (cl.get('within_cap') and cap is not None and real > cap):
                    bad.append('הנימוק על %s טוען %s ש"ח, והחישוב הוא %s' % (scn.name(i), ils(v), ils(real)))
            if 'total' in cl and cl['total'] != c['total']:
                bad.append('נימוק טוען לעלות כוללת %s, והחישוב הוא %s' % (ils(cl['total']), ils(c['total'])))
        return bad


class AccessibilityAgent:
    name = 'accessibility'

    def __init__(self, world):
        self.w = world

    def check(self, scn, plan):
        vio = []
        for lo in plan.get('lodging', []):
            h = self.w.hotels[lo['hotel_id']]
            for room in lo['rooms']:
                for i in room['traveler_ids']:
                    ms = scn.travelers[i]['max_steps']
                    if ms is not None and h['steps'] > ms:
                        vio.append({'kind': 'max_steps', 'item_id': h['id'], 'date': None, 'traveler_id': i,
                                    'text': '%s: %d מדרגות, ול%s מותר עד %d' % (h['id'], h['steps'], scn.name(i), ms)})
        for day in plan.get('days', []):
            for it in day['items']:
                a = self.w.acts[it['activity_id']]
                for i in it['traveler_ids']:
                    t = scn.travelers[i]
                    if t['max_steps'] is not None and a['steps'] > t['max_steps']:
                        vio.append({'kind': 'max_steps', 'item_id': a['id'], 'date': day['date'], 'traveler_id': i,
                                    'text': '%s ב-%s: %d מדרגות, ול%s מותר עד %d' % (
                                        a['id'], day['date'], a['steps'], scn.name(i), t['max_steps'])})
                    if t['dietary'] == 'vegetarian' and a['category'] == 'food' and not a['vegetarian_ok']:
                        vio.append({'kind': 'vegetarian', 'item_id': a['id'], 'date': day['date'], 'traveler_id': i,
                                    'text': '%s ב-%s: לא מתאים לצמחונים, ו%s צמחוני/ת' % (a['id'], day['date'], scn.name(i))})
        return {'action': 'veto' if vio else 'approve', 'violations': vio}


class ItineraryAgent:
    name = 'itinerary'

    def __init__(self, world):
        self.w = world

    # ----- מסגרות: תחבורה x לינה

    def can_stay(self, scn, i, hotel):
        ms = scn.travelers[i]['max_steps']
        return ms is None or hotel['steps'] <= ms

    def frames(self, scn, city, ids):
        """כל צירופי התחבורה והלינה האפשריים ליעד, רק ממזהים בחבילה ורק מה שעומד במדרגות."""
        outs = [t for t in self.w.transport.values()
                if t['city'] == city and t['direction'] == 'outbound' and dow(scn.start) in t['days']]
        rets = [t for t in self.w.transport.values()
                if t['city'] == city and t['direction'] == 'return' and dow(scn.end) in t['days']]
        hotels = [h for h in self.w.hotels.values() if h['city'] == city]
        lodgings = []
        for part in partitions(list(ids)):
            for assign in itertools.product(hotels, repeat=len(part)):
                if len({h['id'] for h in assign}) > 2:
                    continue
                if not all(self.can_stay(scn, i, h) for room, h in zip(part, assign) for i in room):
                    continue
                by_hotel = {}
                for room, h in zip(part, assign):
                    by_hotel.setdefault(h['id'], []).append(
                        {'room_type': 'double' if len(room) == 2 else 'single', 'traveler_ids': list(room)})
                lodgings.append([{'hotel_id': hid, 'check_in': scn.start.isoformat(),
                                  'check_out': scn.end.isoformat(), 'rooms': rooms}
                                 for hid, rooms in sorted(by_hotel.items())])
        for o in outs:
            for r in rets:
                for lod in lodgings:
                    yield {'destination': city, 'traveler_ids': list(ids),
                           'transport': [{'transport_id': o['id'], 'date': scn.start.isoformat(), 'traveler_ids': list(ids)},
                                         {'transport_id': r['id'], 'date': scn.end.isoformat(), 'traveler_ids': list(ids)}],
                           'lodging': lod, 'days': [], 'documents': []}

    # ----- ימים

    def _can_join(self, scn, i, a):
        t = scn.travelers[i]
        if t['max_steps'] is not None and a['steps'] > t['max_steps']:
            return False
        if t['dietary'] == 'vegetarian' and a['category'] == 'food' and not a['vegetarian_ok']:
            return False
        return True

    def _windows(self, scn, plan):
        info = self.w.dest(plan['destination'])
        out = self.w.transport[plan['transport'][0]['transport_id']]
        ret = self.w.transport[plan['transport'][1]['transport_id']]
        buf = self.w.rules['timing']['flight_checkin_buffer_min' if ret['mode'] == 'flight' else 'bus_buffer_min']
        win = {}
        for d in scn.dates:
            lo, hi = DAY_START, DAY_END
            if d == scn.start:
                lo = max(lo, tmin(out['arrive']) + info['transfer_min'])
            if d == scn.end:
                hi = min(hi, tmin(ret['depart']) - buf - info['transfer_min'])
            win[d] = (lo, hi)
        return win

    def _place(self, a, date, who, win, busy):
        o, c = self.w.hours(a, date)
        lo, hi = win[date]
        s = max(o, lo)
        s += (-s) % STEP_MIN
        dur = a['duration_min']
        while s + dur <= min(c, hi):
            if all(not (s < be and bs < s + dur) for i in who for (bs, be) in busy.get((i, date), [])):
                return s
            s += STEP_MIN
        return None

    def _joiners(self, scn, a, ids, minimal):
        cat = a['category']
        who = [i for i in ids if self._can_join(scn, i, a)]
        if minimal:   # חלופה בתקציב משוחרר: רק מה שעונה על רצון מפורש
            if cat == 'nature':
                return [i for i in who if scn.wants(i, WISH_NATURE)]
            if cat == 'nightlife':
                return [i for i in who if scn.wants(i, WISH_NIGHT)]
            return []
        if cat == 'nightlife':  # מי שביקש שקט לא נשלח לבילוי לילה
            return [i for i in who if scn.wants(i, WISH_NIGHT) or not scn.travelers[i].get('wishes')]
        return who

    def build(self, scn, frame, minimal=False):
        plan = json.loads(json.dumps(frame))
        ids = plan['traveler_ids']
        city = plan['destination']
        acts = [a for a in self.w.acts.values() if a['city'] == city]
        win = self._windows(scn, plan)
        busy, used, days = {}, set(), {d: [] for d in scn.dates}
        got = {i: {'nature': 0, 'nightlife': 0} for i in ids}

        def add(a, d, who):
            s = self._place(a, d, who, win, busy)
            if s is None or not who:
                return False
            for i in who:
                busy.setdefault((i, d), []).append((s, s + a['duration_min']))
                if a['category'] in got[i]:
                    got[i][a['category']] += 1
            days[d].append({'activity_id': a['id'], 'start': hhmm(s), 'end': hhmm(s + a['duration_min']),
                            'traveler_ids': list(who)})
            used.add(a['id'])
            return True

        def open_on(a, d):
            return dow(d) in a['days']

        for d in scn.dates:
            todays = [a for a in acts if open_on(a, d)]
            # 1. בוקר: טבע או תרבות. קודם טבע למי שביקש ועוד לא קיבל
            need_nature = [i for i in ids if scn.wants(i, WISH_NATURE) and got[i]['nature'] == 0]
            morning = [a for a in todays if a['category'] in ('nature', 'culture') and a['id'] not in used]
            morning.sort(key=lambda a: (-(a['category'] == 'nature' and any(self._can_join(scn, i, a) for i in need_nature)),
                                        -len(self._joiners(scn, a, ids, minimal)), a['price_pp'], a['id']))
            placed = False
            for a in morning:
                if add(a, d, self._joiners(scn, a, ids, minimal)):
                    placed = True
                    break
            if not placed and not minimal:   # אין חדש שמתאים: חוזרים על פעילות שכבר הייתה
                again = [a for a in todays if a['category'] in ('nature', 'culture') and a['id'] in used]
                again.sort(key=lambda a: (-len(self._joiners(scn, a, ids, minimal)), a['price_pp'], a['id']))
                for a in again:
                    if add(a, d, self._joiners(scn, a, ids, minimal)):
                        break
            if not minimal:
                # 2. ארוחה משותפת שכולם יכולים לאכול בה
                meals = [a for a in todays if a['category'] == 'food'
                         and all(self._can_join(scn, i, a) for i in ids)]
                meals.sort(key=lambda a: (a['price_pp'], a['id']))
                for a in meals:
                    if add(a, d, list(ids)):
                        break
                # 3. אחר הצהריים: מנוחה
                relax = [a for a in todays if a['category'] == 'relax' and a['id'] not in used]
                relax.sort(key=lambda a: (-len(self._joiners(scn, a, ids, minimal)), a['price_pp'], a['id']))
                for a in relax:
                    if add(a, d, self._joiners(scn, a, ids, minimal)):
                        break
            # 4. ערב: בילוי למי שביקש חיי לילה
            if minimal and all(got[i]['nightlife'] for i in ids if scn.wants(i, WISH_NIGHT)):
                continue
            night = [a for a in todays if a['category'] == 'nightlife']
            night.sort(key=lambda a: (a['id'] in used, a['price_pp'], a['id']))
            for a in night:
                if add(a, d, self._joiners(scn, a, ids, minimal)):
                    break
        plan['days'] = [{'date': d.isoformat(), 'items': sorted(days[d], key=lambda x: x['start'])} for d in scn.dates]
        return plan

    # ----- תיקון לפי פסילות

    def _keep_value(self, scn, plan, i, item):
        """כמה חשוב לשמור את המטייל בפריט. נמוך יוצא ראשון."""
        a = self.w.acts[item['activity_id']]
        cat = a['category']
        mine = [it for day in plan['days'] for it in day['items']
                if i in it['traveler_ids'] and self.w.acts[it['activity_id']]['category'] == cat]
        if cat == 'nature' and scn.wants(i, WISH_NATURE):
            return 4 if len(mine) == 1 else 2
        if cat == 'nightlife' and scn.wants(i, WISH_NIGHT):
            return 4 if len(mine) == 1 else 1
        if cat == 'nightlife':
            return 0
        if cat == 'food':
            return 3
        return 1

    def _remove(self, plan, date, aid, i=None):
        for day in plan['days']:
            if day['date'] != date:
                continue
            for it in list(day['items']):
                if it['activity_id'] == aid:
                    if i is None:
                        day['items'].remove(it)
                    elif i in it['traveler_ids']:
                        it['traveler_ids'].remove(i)
                        if not it['traveler_ids']:
                            day['items'].remove(it)

    def _cut(self, scn, plan, amount, only=None):
        """מוציא השתתפויות לפי סדר חשיבות עד שהחיסכון מגיע לסכום. מחזיר מה הוצא."""
        cands = []
        for day in plan['days']:
            for it in day['items']:
                for i in it['traveler_ids']:
                    if only is None or i == only:
                        price = self.w.acts[it['activity_id']]['price_pp']
                        if price > 0:
                            cands.append((self._keep_value(scn, plan, i, it), -price, day['date'], it['activity_id'], i))
        cands.sort()
        saved, removed = 0, []
        for _, negp, date, aid, i in cands:
            if saved >= amount:
                break
            self._remove(plan, date, aid, i)
            saved += -negp
            removed.append((i, aid, date, -negp))
        return saved, removed

    def revise(self, scn, plan, vetoes):
        plan = json.loads(json.dumps(plan))
        fixes, removed = [], []
        for v in vetoes:
            if v['from'] in ('accessibility',) and v.get('date'):
                self._remove(plan, v['date'], v['item_id'], v['traveler_id'])
                fixes.append('%s הוצא/ה מ-%s ב-%s' % (scn.name(v['traveler_id']), v['item_id'], v['date']))
            elif v['from'] == 'code_check' and v.get('activity_id'):
                self._remove(plan, v['date'], v['activity_id'])
                fixes.append('%s ב-%s הוסר' % (v['activity_id'], v['date']))
        saved_total = 0
        for v in vetoes:
            if v['from'] == 'budget' and v['kind'] == 'personal':
                s, r = self._cut(scn, plan, v['over'], only=v['traveler_id'])
                saved_total += s
                removed += r
                fixes.append('%s הוצא/ה מ-%d פעילויות (חיסכון %s ש"ח)' % (scn.name(v['traveler_id']), len(r), ils(s)))
        for v in vetoes:
            if v['from'] == 'budget' and v['kind'] == 'group' and v['over'] > saved_total:
                s, r = self._cut(scn, plan, v['over'] - saved_total)
                removed += r
                fixes.append('הוצאו %d השתתפויות בפעילויות (חיסכון %s ש"ח)' % (len(r), ils(s)))
        return plan, fixes, removed


# ---------------------------------------------------------------- the manager

class TravelAgent:
    name = 'travel_agent'

    def __init__(self, world):
        self.w = world
        self.documents = DocumentsAgent(world)
        self.budget = BudgetAgent(world)
        self.accessibility = AccessibilityAgent(world)
        self.itinerary = ItineraryAgent(world)

    # ----- בדיקה דטרמיניסטית בקוד

    def code_check(self, scn, plan):
        W, vio = self.w, []
        city, ids = plan['destination'], plan['traveler_ids']

        def bad(text, **kw):
            kw.update(text=text, **{'from': 'code_check'})
            vio.append(kw)

        for k in ('destination', 'transport', 'lodging', 'days', 'documents', 'traveler_ids'):
            if k not in plan:
                bad('schema: חסר השדה %s' % k)
        arrive, depart, seen = {}, {}, {}
        info = W.dest(city)
        for tr in plan['transport']:
            t = W.transport.get(tr['transport_id'])
            if not t or t['city'] != city:
                bad('grounding: מזהה תחבורה לא קיים ביעד "%s"' % tr['transport_id'])
                continue
            d = d_of(tr['date'])
            if dow(d) not in t['days']:
                bad('transport: %s לא פועל ב-%s' % (t['id'], d))
            if d != (scn.start if t['direction'] == 'outbound' else scn.end):
                bad('transport: %s בתאריך לא נכון' % t['id'])
            for i in tr['traveler_ids']:
                seen[(i, t['direction'])] = seen.get((i, t['direction']), 0) + 1
                if t['direction'] == 'outbound':
                    arrive[i] = tmin(t['arrive']) + info['transfer_min']
                else:
                    buf = W.rules['timing']['flight_checkin_buffer_min' if t['mode'] == 'flight' else 'bus_buffer_min']
                    depart[i] = tmin(t['depart']) - buf - info['transfer_min']
        for i in ids:
            for dr in ('outbound', 'return'):
                if seen.get((i, dr), 0) != 1:
                    bad('transport: ל%s יש %d כרטיסי %s' % (scn.name(i), seen.get((i, dr), 0), dr))
        beds = {}
        for lo in plan['lodging']:
            h = W.hotels.get(lo['hotel_id'])
            if not h or h['city'] != city:
                bad('grounding: מלון לא קיים ביעד "%s"' % lo['hotel_id'])
                continue
            ci, co = d_of(lo['check_in']), d_of(lo['check_out'])
            for room in lo['rooms']:
                if len(room['traveler_ids']) > W.rules['room_types'][room['room_type']]:
                    bad('lodging: יותר מדי אנשים בחדר %s ב-%s' % (room['room_type'], h['id']))
                for i in room['traveler_ids']:
                    for k in range((co - ci).days):
                        key = (i, ci + dt.timedelta(days=k))
                        beds[key] = beds.get(key, 0) + 1
        for i in ids:
            for k in range(scn.nights):
                if beds.get((i, scn.start + dt.timedelta(days=k)), 0) != 1:
                    bad('lodging: ל%s אין בדיוק מיטה אחת בלילה %d' % (scn.name(i), k + 1))
        busy = {}
        for day in plan['days']:
            d = d_of(day['date'])
            for it in day['items']:
                a = W.acts.get(it['activity_id'])
                if not a or a['city'] != city:
                    bad('grounding: פעילות לא קיימת ביעד "%s"' % it['activity_id'], date=day['date'], activity_id=it['activity_id'])
                    continue
                if dow(d) not in a['days']:
                    bad('%s סגורה ב-%s (%s)' % (a['id'], day['date'], dow(d)), date=day['date'], activity_id=a['id'])
                    continue
                o, c = W.hours(a, d)
                s, e = tmin(it['start']), tmin(it['end'])
                if s < o or e > c or e - s < a['duration_min']:
                    bad('%s ב-%s: %s-%s מחוץ לשעות %s-%s או קצר מ-%d דקות' % (
                        a['id'], day['date'], it['start'], it['end'], hhmm(o), hhmm(c), a['duration_min']),
                        date=day['date'], activity_id=a['id'])
                for i in it['traveler_ids']:
                    if (d == scn.start and s < arrive.get(i, 0)) or (d == scn.end and e > depart.get(i, DAY_END)):
                        bad('%s ב-%s: לא מתאים לשעת ההגעה או היציאה' % (a['id'], day['date']),
                            date=day['date'], activity_id=a['id'])
                    for bs, be, bid in busy.get((i, d), []):
                        if s < be and bs < e:
                            bad('חפיפה ל%s: %s ו-%s ב-%s' % (scn.name(i), bid, a['id'], day['date']),
                                date=day['date'], activity_id=a['id'])
                    busy.setdefault((i, d), []).append((s, e, a['id']))
        return vio

    # ----- עזרים

    def _wish_score(self, scn, plan):
        score = 0
        stay = {i: lo['hotel_id'] for lo in plan['lodging'] for r in lo['rooms'] for i in r['traveler_ids']}
        cats = {i: set() for i in plan['traveler_ids']}
        for day in plan['days']:
            for it in day['items']:
                for i in it['traveler_ids']:
                    cats[i].add(self.w.acts[it['activity_id']]['category'])
        for i in plan['traveler_ids']:
            score += scn.wants(i, WISH_QUIET) and self.w.hotels[stay[i]]['quiet']
            score += scn.wants(i, WISH_NATURE) and 'nature' in cats[i]
            score += scn.wants(i, WISH_NIGHT) and 'nightlife' in cats[i]
        return score

    def _frame_key(self, scn, f, cost, minimal):
        stay = {i: lo['hotel_id'] for lo in f['lodging'] for r in lo['rooms'] for i in r['traveler_ids']}
        quiet = sum(1 for i in f['traveler_ids'] if scn.wants(i, WISH_QUIET) and self.w.hotels[stay[i]]['quiet'])
        capped = sum(cost['per_traveler'][i] for i in f['traveler_ids']
                     if scn.travelers[i].get('personal_budget_ils') is not None)
        if minimal:
            return (-cost['total'], quiet, -len(f['lodging']), -capped)
        return (quiet, -len(f['lodging']), -cost['total'], -capped)

    def _best_frame(self, scn, city, ids, relax, minimal):
        """חיפוש על תחבורה x לינה. budget מתמחר כל מסגרת, accessibility בודק את המלון."""
        best, best_key, cheapest, n_ok, n_all = None, None, None, 0, 0
        for f in self.itinerary.frames(scn, city, ids):
            f['documents'] = self.documents.check_destination(scn, city, ids, relax)['documents']
            n_all += 1
            ev = self.budget.evaluate(scn, f, relax)
            if cheapest is None or ev['computed']['total'] < cheapest[1]['total']:
                cheapest = (f, ev['computed'])
            if ev['action'] != 'approve' or self.accessibility.check(scn, f)['action'] != 'approve':
                continue
            n_ok += 1
            key = self._frame_key(scn, f, ev['computed'], minimal)
            if best_key is None or key > best_key:
                best, best_key = f, key
        return best, cheapest, n_ok, n_all

    def _checks(self, scn, plan, relax, trace, rnd):
        """code_check, accessibility, budget. מחזיר את כל הפסילות הפתוחות."""
        vetoes = []
        cc = self.code_check(scn, plan)
        if cc:
            trace.log(self.name, 'veto', 'code_check: ' + '; '.join(v['text'] for v in cc[:3]), rnd)
        else:
            trace.log(self.name, 'approve', 'code_check: מזהים, ימים, שעות פתיחה, שבת, חפיפות וזמני העברה תקינים', rnd)
        vetoes += cc
        acc = self.accessibility.check(scn, plan)
        trace.log('accessibility', acc['action'],
                  '; '.join(v['text'] for v in acc['violations']) or 'אין מדרגות מעל המגבלה ואין צמחוני במקום לא מתאים', rnd)
        vetoes += [dict(v, **{'from': 'accessibility'}) for v in acc['violations']]
        bud = self.budget.evaluate(scn, plan, relax)
        c = bud['computed']
        caps = ', '.join('%s %s/%s' % (scn.name(i), ils(c['per_traveler'][i]), ils(scn.travelers[i]['personal_budget_ils']))
                         for i in plan['traveler_ids'] if scn.travelers[i].get('personal_budget_ils') is not None)
        summ = 'עלות %s ש"ח מתוך %s' % (ils(c['total']), ils(scn.budget)) + (' (תקרות: %s)' % caps if caps else '')
        if bud['violations']:
            summ += '. ' + '; '.join(v['text'] for v in bud['violations'])
        trace.log('budget', bud['action'], summ, rnd)
        vetoes += [dict(v, **{'from': 'budget'}) for v in bud['violations']]
        return vetoes, c

    def _check_and_revise(self, scn, plan, relax, trace, rnd, advance_round, max_revisions):
        """בודק, ואם יש פסילות מחזיר ל-itinerary לתיקון. בתוכנית הראשית כל תיקון פותח סבב (עד 3).
        בהכנת חלופות אחרי הסלמה התיקונים נרשמים בסבב הנוכחי ולא פותחים סבב חדש."""
        vetoes, c = self._checks(scn, plan, relax, trace, rnd)
        removed, n = [], 0
        while vetoes and n < max_revisions and (not advance_round or rnd < MAX_ROUNDS):
            n += 1
            if advance_round:
                rnd += 1
            trace.log(self.name, 'revise', 'מחזיר ל-itinerary %d פסילות: %s' % (
                len(vetoes), '; '.join(v['text'] for v in vetoes)), rnd)
            plan, fixes, rem = self.itinerary.revise(scn, plan, vetoes)
            removed += rem
            trace.log('itinerary', 'revise', '; '.join(fixes) or 'אין מה לתקן', rnd)
            vetoes, c = self._checks(scn, plan, relax, trace, rnd)
        return plan, vetoes, c, removed, rnd

    def _propose(self, scn, city, ids, relax, minimal, trace, rnd, label=''):
        best, cheapest, n_ok, n_all = self._best_frame(scn, city, ids, relax, minimal)
        if best is None:
            trace.log('budget', 'veto', '%s%s: אף אחת מ-%d מסגרות התחבורה והלינה לא עומדת בתקציב ובתקרות. הזולה עולה %s ש"ח מתוך %s' % (
                label, city, n_all, ils(cheapest[1]['total']), ils(scn.budget)), rnd)
            return None, cheapest
        plan = self.itinerary.build(scn, best, minimal=minimal)
        n_items = sum(len(d['items']) for d in plan['days'])
        hotels = ', '.join(lo['hotel_id'] for lo in plan['lodging'])
        trace.log('itinerary', 'propose', '%s%s: %s ו-%s, לינה ב-%s, %d פעילויות (נבחרה מתוך %d מסגרות שעומדות במדרגות ובתקציב)' % (
            label, city, plan['transport'][0]['transport_id'], plan['transport'][1]['transport_id'], hotels, n_items, n_ok), rnd)
        return plan, cheapest

    def _tradeoffs(self, scn, plan, doc_results, removed, chosen_city):
        out = []
        for city, r in doc_results.items():
            if city == chosen_city or r['eligible']:
                continue
            for reason in r['reasons']:
                t = {'issue': reason['text'], 'decision': '%s נפסלה' % self.w.dest(city)['name'],
                     'reason': 'documents פסל את היעד. נבחרה %s' % self.w.dest(chosen_city)['name']}
                if reason['traveler_ids']:
                    t = dict(traveler_id=reason['traveler_ids'][0], **t)
                out.append(t)
        stay = {i: lo['hotel_id'] for lo in plan['lodging'] for r in lo['rooms'] for i in r['traveler_ids']}
        cats = {i: [] for i in plan['traveler_ids']}
        for day in plan['days']:
            for it in day['items']:
                for i in it['traveler_ids']:
                    cats[i].append(self.w.acts[it['activity_id']]['category'])
        for i in plan['traveler_ids']:
            if scn.wants(i, WISH_QUIET):
                h = self.w.hotels[stay[i]]
                if not h['quiet']:
                    out.append({'traveler_id': i, 'issue': '%s ביקשה שקט' % scn.name(i),
                                'decision': 'לינה ב-%s, שאינו שקט' % h['id'], 'reason': 'אין מלון שקט שמתאים לכל האילוצים'})
                else:
                    out.append({'traveler_id': i, 'issue': '%s ביקשה שקט' % scn.name(i),
                                'decision': 'לינה ב-%s השקט, ובלי בילויי לילה' % h['id'],
                                'reason': 'טיולי טבע וארוחות משותפות אינם מסומנים כולם כשקטים, אבל המלון והערבים שלה שקטים'})
            if scn.wants(i, WISH_NATURE) and 'nature' not in cats[i]:
                out.append({'traveler_id': i, 'issue': '%s ביקשה טבע' % scn.name(i), 'decision': 'אין פעילות טבע',
                            'reason': 'לא נמצאה פעילות טבע שמתאימה לשעות, למדרגות ולתקציב'})
            if scn.wants(i, WISH_NIGHT) and 'nightlife' not in cats[i]:
                out.append({'traveler_id': i, 'issue': '%s ביקש חיי לילה' % scn.name(i), 'decision': 'אין ערב בילוי',
                            'reason': 'לא נמצא בילוי שמתאים לשעות ולתקציב'})
        c = self.budget.compute(scn, plan)
        by_t = {}
        for i, aid, date, price in removed:
            by_t.setdefault(i, []).append('%s (%s)' % (aid, date))
        for i, items in sorted(by_t.items()):
            cap = scn.travelers[i].get('personal_budget_ils')
            if cap is not None:
                out.append({'traveler_id': i, 'issue': 'ל%s תקרה אישית של %s ש"ח' % (scn.name(i), ils(cap)),
                            'decision': 'לא משתתף/ת ב: ' + ', '.join(items),
                            'reason': 'העלות האישית אחרי התיקון היא %s ש"ח, בתוך התקרה' % ils(c['per_traveler'][i]),
                            '_claim': {'personal_cost': (i, c['per_traveler'][i]), 'within_cap': True}})
            else:
                out.append({'traveler_id': i, 'issue': 'התקציב הקבוצתי צמוד',
                            'decision': 'לא משתתף/ת ב: ' + ', '.join(items),
                            'reason': 'העלות הכוללת אחרי התיקון היא %s ש"ח מתוך %s' % (ils(c['total']), ils(scn.budget)),
                            '_claim': {'total': c['total']}})
        ret = self.w.transport[plan['transport'][1]['transport_id']]
        last = [x for x in plan['days'] if x['date'] == scn.end.isoformat()][0]
        if not last['items']:
            out.append({'issue': 'ביום האחרון אין פעילויות',
                        'decision': 'חזרה ב-%s (%s, יציאה ב-%s)' % (ret['id'], ret['mode'], ret['depart']),
                        'reason': 'זו אפשרות החזרה הזולה ביותר, והיא משאירה מקום בתקציב לפעילויות בשאר הימים'})
        for d in scn.dates:
            if dow(d) == 'sat' and plan['destination'] == 'ETH':
                day = [x for x in plan['days'] if x['date'] == d.isoformat()][0]
                if not any(self.w.acts[it['activity_id']]['category'] == 'food' for it in day['items']):
                    out.append({'issue': 'בשבת %s המסעדות באילת סגורות' % d.isoformat(),
                                'decision': 'אין ארוחה מתוכננת בשבת מלבד ארוחת הבוקר במלון',
                                'reason': 'אף מסעדה בחבילה לא פתוחה בשבת'})
        return out

    @staticmethod
    def _public(t):
        return {k: v for k, v in t.items() if not k.startswith('_')}

    def _finalize(self, scn, plan, status, tradeoffs):
        c = self.budget.compute(scn, plan)
        out = {'scenario_id': scn.id, 'status': status, 'destination': plan['destination'],
               'traveler_ids': plan['traveler_ids'], 'transport': plan['transport'], 'lodging': plan['lodging'],
               'days': plan['days'], 'documents': plan['documents'],
               'budget': {'total': c['total'], 'by_category': c['by_category']},
               'tradeoffs': [self._public(t) for t in tradeoffs]}
        return out

    # ----- הסלמה

    def _escalate(self, scn, trace, rnd, doc_results, violated, last_plan):
        trace.log(self.name, 'escalate', 'אין תוכנית שעומדת בכל האילוצים: ' + '; '.join(violated), rnd)
        relevant = []
        for key in RELAX_ORDER:
            for city in scn.allowed:
                r = doc_results[city]
                kinds = {x['kind'] for x in r['reasons']}
                if key == 'passport' and kinds == {'passport'}:
                    relevant.append((key, city, scn.ids))
                elif key == 'abroad_only' and kinds == {'abroad_only'}:
                    relevant.append((key, city, scn.ids))
                elif key == 'budget' and r['eligible']:
                    relevant.append((key, city, scn.ids))
                elif key == 'everyone_travels' and kinds == {'passport'}:
                    relevant.append((key, city, [i for i in scn.ids if i not in r['blocked']]))
        alts, have = [], set()
        for key, city, ids in relevant:
            if key in have or (key == 'everyone_travels' and len(alts) >= 2):
                continue
            relax = [key]
            label = 'חלופה (%s): ' % key
            plan, _ = self._propose(scn, city, ids, relax, key == 'budget', trace, rnd, label)
            if plan is None:
                continue
            plan['documents'] = self.documents.check_destination(scn, city, ids, relax)['documents']
            plan, vetoes, c, removed, _ = self._check_and_revise(scn, plan, relax, trace, rnd, False, 2)
            if vetoes:
                trace.log(self.name, 'veto', 'חלופה (%s) ל-%s נפסלה: %s' % (
                    key, city, '; '.join(v['text'] for v in vetoes)), rnd)
                continue
            tr = [{'issue': 'החלופה משחררת את %s' % RELAX_HE[key],
                   'decision': '%s, %s ש"ח' % (self.w.dest(city)['name'], ils(c['total'])),
                   'reason': self._relax_reason(scn, key, city, ids, c, doc_results)}]
            for i in scn.ids:
                if i not in ids:
                    tr.append({'traveler_id': i, 'issue': '%s לא נוסע/ת בחלופה הזו' % scn.name(i),
                               'decision': 'נשאר/ת בבית', 'reason': '; '.join(x['text'] for x in doc_results[city]['reasons'])})
            alt = self._finalize(scn, plan, 'feasible', tr)
            alt.pop('scenario_id')
            alt.pop('status')
            alt['relaxes'] = relax
            alts.append(alt)
            have.add(key)
        out = {'scenario_id': scn.id, 'status': 'infeasible'}
        if last_plan:
            out.update({k: v for k, v in self._finalize(scn, last_plan, 'infeasible', []).items()
                        if k not in ('scenario_id', 'status', 'tradeoffs')})
        out['tradeoffs'] = []
        out['violated_constraints'] = violated
        out['question_for_human'] = self._question(scn, violated, alts)
        out['alternatives'] = alts
        return out

    def _relax_reason(self, scn, key, city, ids, c, doc_results):
        name = self.w.dest(city)['name']
        if key == 'budget':
            return 'התוכנית הזולה ביותר ל%s עם פעילות לכל רצון מפורש. חריגה של %s ש"ח מהתקציב' % (
                name, ils(c['total'] - scn.budget))
        if key == 'passport':
            return '; '.join(x['text'] for x in doc_results[city]['reasons']) + '. החלופה מניחה שהדרכון יחודש או שהכלל לא יאכף'
        if key == 'abroad_only':
            return '%s בארץ, וההנהלה דרשה חו"ל. בתוך התקציב' % name
        return 'כל מי שנוסע עומד בכללי הכניסה, בתוך התקציב'

    def _question(self, scn, violated, alts):
        opts = []
        for n, a in enumerate(alts, 1):
            who = '' if len(a['traveler_ids']) == len(scn.ids) else ' בלי ' + ', '.join(
                scn.name(i) for i in scn.ids if i not in a['traveler_ids'])
            opts.append('(%d) %s%s ב-%s ש"ח, שמשחררת את %s' % (
                n, self.w.dest(a['destination'])['name'], who, ils(a['budget']['total']), RELAX_HE[a['relaxes'][0]]))
        return 'נועה, אין תוכנית שעומדת בכל האילוצים (%s). אילו מהחלופות לבחור: %s?' % (
            '; '.join(violated), '; '.join(opts))

    # ----- הריצה

    def run(self, raw):
        scn = Scenario(raw)
        trace = Trace()
        rnd = 1
        trace.log(self.name, 'propose', 'פותח משימה ל-%s: %d מטיילים, %s עד %s, תקציב %s ש"ח, יעדים: %s' % (
            scn.id, len(scn.ids), scn.start, scn.end, ils(scn.budget), ', '.join(scn.allowed)), rnd)

        # 1. מסמכים קודם
        docs = self.documents.check_all(scn)
        bad = [r for r in docs.values() if not r['eligible']]
        eligible = [c for c, r in docs.items() if r['eligible']]
        summ = 'כשירים: %s' % (', '.join(eligible) or 'אין')
        if bad:
            summ += '. נפסלו: ' + '; '.join('%s (%s)' % (r['city'], '; '.join(x['text'] for x in r['reasons'])) for r in bad)
        trace.log('documents', 'veto' if bad else 'approve', summ, rnd)
        violated = [x['text'] for r in bad for x in r['reasons']]
        if not eligible:
            return self._escalate(scn, trace, rnd, docs, violated, None), trace.events

        # 2. סבב 1: הצעה לכל יעד כשיר, וכל הצעה עוברת את כל הבדיקות
        cands, cheapest_fail = [], None
        for city in eligible:
            plan, cheapest = self._propose(scn, city, scn.ids, (), False, trace, rnd)
            if plan is None:
                cheapest_fail = cheapest_fail or (city, cheapest)
                violated.append('תקציב: התוכנית הזולה ביותר ל%s (%s) עולה %s ש"ח עוד לפני פעילויות, מעל %s' % (
                    self.w.dest(city)['name'], city, ils(cheapest[1]['total']), ils(scn.budget)))
                continue
            plan['documents'] = docs[city]['documents']
            vetoes, c = self._checks(scn, plan, (), trace, rnd)
            cands.append((plan, vetoes, c))
        if not cands:
            last = None
            if cheapest_fail:
                last = self.itinerary.build(scn, cheapest_fail[1][0], minimal=True)
            return self._escalate(scn, trace, rnd, docs, violated, last), trace.events

        cands.sort(key=lambda x: (len(x[1]), -self._wish_score(scn, x[0]), x[2]['total']))
        plan, vetoes, c = cands[0]
        trace.log(self.name, 'approve' if not vetoes else 'revise',
                  'בוחר את %s: %d פסילות פתוחות, %d רצונות נענו, %s ש"ח' % (
                      plan['destination'], len(vetoes), self._wish_score(scn, plan), ils(c['total'])), rnd)

        # 3. סבבי תיקון, עד 3. ההצעה כבר נבדקה בסבב 1, אז הלולאה מתחילה מהפסילות שנמצאו
        removed = []
        if vetoes:
            rnd += 1
            trace.log(self.name, 'revise', 'מחזיר ל-itinerary %d פסילות: %s' % (
                len(vetoes), '; '.join(v['text'] for v in vetoes)), rnd)
            plan, fixes, removed = self.itinerary.revise(scn, plan, vetoes)
            trace.log('itinerary', 'revise', '; '.join(fixes) or 'אין מה לתקן', rnd)
            plan, vetoes, c, rem, rnd = self._check_and_revise(scn, plan, (), trace, rnd, True, MAX_ROUNDS)
            removed += rem
        if vetoes:
            violated += [v['text'] for v in vetoes]
            return self._escalate(scn, trace, rnd, docs, violated, plan), trace.events

        # 4. tradeoffs, ואימות הנימוקים המספריים אצל budget
        tradeoffs = self._tradeoffs(scn, plan, docs, removed, plan['destination'])
        for other, ov, oc in cands[1:]:
            tradeoffs.append({'issue': '%s עמדה בכללי הכניסה' % self.w.dest(other['destination'])['name'],
                              'decision': 'לא נבחרה', 'reason': '%d פסילות פתוחות, %d רצונות נענו, %s ש"ח, לעומת %s שנבחרה' % (
                                  len(ov), self._wish_score(scn, other), ils(oc['total']), self.w.dest(plan['destination'])['name'])})
        if cheapest_fail:
            city, ch = cheapest_fail
            tradeoffs.append({'issue': '%s עמדה בכללי הכניסה' % self.w.dest(city)['name'],
                              'decision': 'לא נבחרה', 'reason': 'התוכנית הזולה ביותר לשם עולה %s ש"ח עוד לפני פעילויות, מעל התקציב של %s' % (
                                  ils(ch[1]['total']), ils(scn.budget))})
        bad_claims = self.budget.verify_tradeoffs(scn, plan, tradeoffs)
        trace.log('budget', 'veto' if bad_claims else 'approve',
                  '; '.join(bad_claims) or 'כל הנימוקים המספריים ב-tradeoffs תואמים לחישוב', rnd)
        if bad_claims:
            tradeoffs = [dict(t, _claim=None) for t in tradeoffs if not t.get('_claim')]
        out = self._finalize(scn, plan, 'feasible', tradeoffs)
        trace.log(self.name, 'approve', 'תוכנית feasible ל-%s: %s ש"ח מתוך %s, %d tradeoffs' % (
            plan['destination'], ils(out['budget']['total']), ils(scn.budget), len(out['tradeoffs'])), rnd)
        return out, trace.events


# ---------------------------------------------------------------- CLI

def write_json(path, obj):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write('\n')


def main(argv=None):
    p = argparse.ArgumentParser(description='The Trip Quest: צוות סוכנים דטרמיניסטי')
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--all', action='store_true', help='להריץ את s1 עד s4')
    g.add_argument('--scenario', help='להריץ תרחיש אחד, למשל s2')
    p.add_argument('--out', default=OUT_DIR, help='תיקיית הפלט (ברירת מחדל: your_solution/outputs)')
    args = p.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    world = World()
    agent = TravelAgent(world)
    ids = ['s1', 's2', 's3', 's4'] if args.all else [args.scenario]
    os.makedirs(args.out, exist_ok=True)
    for sid in ids:
        plan, trace = agent.run(load(os.path.join(SCEN_DIR, sid + '.json')))
        write_json(os.path.join(args.out, 'trip_plan_%s.json' % sid), plan)
        write_json(os.path.join(args.out, 'trace_%s.json' % sid), trace)
        extra = '' if plan['status'] == 'feasible' else ', %d חלופות' % len(plan['alternatives'])
        print('%s: %s, %s, %s ש"ח, %d אירועים ב-trace%s' % (
            sid, plan['status'], plan.get('destination', '-'), ils(plan.get('budget', {}).get('total', 0)), len(trace), extra))


if __name__ == '__main__':
    main()
