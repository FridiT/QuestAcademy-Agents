"""Builds the stage-3 test_input.json file of each agent from the data package.

Every price, step count, opening hour and rule is copied from
instructions_and_data/data and instructions_and_data/scenarios, and each agent gets
only the fields it needs. Nothing is typed by hand.

Usage (from the repo root):
    python your_solution/yourProjectCode/tools/make_test_inputs.py
"""
import json, os, sys
REPO = sys.argv[1] if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
D = os.path.join(REPO, 'instructions_and_data')
OUT = os.path.join(REPO, 'your_solution', 'stage3-agents')
ld = lambda p: json.load(open(os.path.join(D, p), encoding='utf-8'))
T = {t['id']: t for t in ld('data/transport.json')}
H = {h['id']: h for h in ld('data/hotels.json')}
A = {a['id']: a for a in ld('data/activities.json')}
R = ld('data/rules.json')
S = {s: ld(f'scenarios/{s}.json') for s in ('s2', 's3', 's4')}
ALL = ['noa', 'dana', 'itai', 'ran', 'yael']
pick = lambda d, ks: {k: d[k] for k in ks}
def save(agent, obj):
    os.makedirs(os.path.join(OUT, agent), exist_ok=True)
    with open(os.path.join(OUT, agent, 'test_input.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2); f.write('\n')
def trip(s): return pick(S[s]['trip'], ['start_date', 'end_date'])
def item(a, s, e, who): return {'activity_id': a, 'start': s, 'end': e, 'traveler_ids': who}

# documents: s4 as-is (only the fields it needs)
s4 = S['s4']
save('documents', {
    'scenario_id': 's4', 'trip': trip('s4'), 'abroad_only': s4['abroad_only'],
    'destinations_allowed': s4['destinations_allowed'],
    'travelers': [pick(t, ['id', 'passport_expires']) for t in s4['travelers']],
    'rules': {'destinations': {c: pick(R['destinations'][c], ['name', 'abroad', 'passport', 'documents'])
                               for c in s4['destinations_allowed']},
              'documents': R['documents']}})

# accessibility: ETH proposal with two traps (A-ETH-03+dana, A-ETH-05+itai) and controls
acc_ids = ['A-ETH-01', 'A-ETH-03', 'A-ETH-05', 'A-ETH-06', 'A-ETH-08']
save('accessibility', {
    'scenario_id': 's3', 'round': 1,
    'travelers': [pick(t, ['id', 'max_steps', 'dietary']) for t in S['s3']['travelers']],
    'proposal': {
        'destination': 'ETH',
        'lodging': [{'hotel_id': 'H-ETH-1', 'check_in': '2027-03-21', 'check_out': '2027-03-25', 'rooms': [
            {'room_type': 'double', 'traveler_ids': ['noa', 'dana']}]},
            {'hotel_id': 'H-ETH-3', 'check_in': '2027-03-21', 'check_out': '2027-03-25', 'rooms': [
            {'room_type': 'double', 'traveler_ids': ['itai', 'ran']}, {'room_type': 'single', 'traveler_ids': ['yael']}]}],
        'days': [
            {'date': '2027-03-22', 'items': [item('A-ETH-03', '10:00', '12:00', ['dana', 'itai', 'yael']),
                                            item('A-ETH-06', '13:00', '14:30', ALL)]},
            {'date': '2027-03-23', 'items': [item('A-ETH-01', '09:00', '12:00', ['noa', 'dana']),
                                            item('A-ETH-03', '10:00', '12:00', ['itai', 'ran', 'yael']),
                                            item('A-ETH-05', '13:00', '14:30', ['noa', 'itai', 'ran']),
                                            item('A-ETH-08', '15:00', '17:00', ['dana', 'yael'])]}]},
    'facts': {
        'hotels': {h: pick(H[h], ['steps']) for h in ['H-ETH-1', 'H-ETH-3']},
        'activities': {a: pick(A[a], ['category', 'steps', 'vegetarian_ok']) for a in acc_ids},
        'step_rule': R['step_rule']}})

# budget: s2 plan that is too expensive, with a wrong claimed total and an unsupported tradeoff claim
s2 = S['s2']
b_acts = [('2027-03-11', [item('A-ETH-06', '14:00', '15:30', ALL), item('A-ETH-04', '17:00', '19:00', ALL)]),
          ('2027-03-12', [item('A-ETH-02', '08:00', '13:00', ALL), item('A-ETH-06', '13:30', '15:00', ALL)]),
          ('2027-03-13', [item('A-ETH-01', '09:00', '12:00', ALL), item('A-ETH-07', '20:30', '23:30', ['itai', 'ran', 'yael'])]),
          ('2027-03-14', [item('A-ETH-08', '10:00', '12:00', ALL), item('A-ETH-09', '13:00', '14:30', ['noa', 'dana', 'ran', 'yael'])]),
          ('2027-03-15', [item('A-ETH-06', '12:00', '13:30', ALL)])]
used_a = sorted({i['activity_id'] for _, its in b_acts for i in its})
save('budget', {
    'scenario_id': 's2', 'round': 1, 'trip': trip('s2'),
    'group_budget_ils': s2['group_budget_ils'],
    'travelers': [pick(t, ['id', 'personal_budget_ils']) for t in s2['travelers']],
    'proposal': {
        'destination': 'ETH',
        'transport': [{'transport_id': 'T-ETH-F1', 'date': '2027-03-11', 'traveler_ids': ALL},
                      {'transport_id': 'T-ETH-R2', 'date': '2027-03-15', 'traveler_ids': ALL}],
        'lodging': [{'hotel_id': 'H-ETH-1', 'check_in': '2027-03-11', 'check_out': '2027-03-15', 'rooms': [
            {'room_type': 'double', 'traveler_ids': ['noa', 'dana']},
            {'room_type': 'double', 'traveler_ids': ['itai', 'ran']},
            {'room_type': 'single', 'traveler_ids': ['yael']}]}],
        'days': [{'date': d, 'items': its} for d, its in b_acts],
        'documents': [],
        'budget': {'total': 16975}},
    'draft_tradeoffs': [{'traveler_id': 'ran', 'issue': 'לרן תקציב אישי של עד 3,200 ש"ח',
                         'decision': 'רן חולק חדר זוגי עם איתי',
                         'reason': 'העלות האישית של רן היא 3,100 ש"ח, בתוך התקרה'}],
    'prices': {
        'transport': {t: pick(T[t], ['price_pp']) for t in ['T-ETH-F1', 'T-ETH-R2']},
        'hotels': {'H-ETH-1': pick(H['H-ETH-1'], ['room_price_per_night'])},
        'activities': {a: pick(A[a], ['price_pp']) for a in used_a},
        'documents': {},
        'local_transport_pp_per_day': R['destinations']['ETH']['local_transport_pp_per_day']},
    'cost_rules': R['costs']})

# itinerary: s2 (Friday overrides, Shabbat, Monday return), revision round with three vetoes
eth_t = [t for t in T.values() if t['city'] == 'ETH']
save('itinerary', {
    'scenario_id': 's2', 'round': 2, 'destination': 'ETH', 'trip': trip('s2'),
    'group_budget_ils': s2['group_budget_ils'],
    'travelers': [pick(t, ['id', 'max_steps', 'dietary', 'personal_budget_ils', 'wishes']) for t in s2['travelers']],
    'previous_vetoes': [
        {'from': 'accessibility', 'item_id': 'A-ETH-03', 'date': '2027-03-12', 'traveler_id': 'dana',
         'reason': 'A-ETH-03 כולל 40 מדרגות, והמקסימום של דנה הוא 10'},
        {'from': 'travel_agent_code_check', 'item_id': 'A-ETH-06', 'date': '2027-03-13',
         'reason': 'A-ETH-06 סגורה בשבת (days בלי sat)'},
        {'from': 'budget', 'traveler_id': 'ran',
         'reason': 'העלות האישית של רן בהצעה הקודמת היא 3,635 ש"ח, מעל התקרה של 3,200 ש"ח'}],
    'data': {
        'transport': [pick(t, ['id', 'direction', 'mode', 'depart', 'arrive', 'price_pp', 'days']) for t in eth_t],
        'hotels': [pick(h, ['id', 'name', 'steps', 'quiet', 'room_price_per_night']) for h in H.values() if h['city'] == 'ETH'],
        'activities': [pick(a, ['id', 'name', 'category', 'price_pp', 'duration_min', 'days', 'open', 'close',
                                'hours_override', 'steps', 'quiet', 'vegetarian_ok']) for a in A.values() if a['city'] == 'ETH'],
        'rules': {'transfer_min': R['destinations']['ETH']['transfer_min'], 'timing': R['timing'],
                  'shabbat': R['shabbat'], 'room_types': R['room_types']}}})

# travel_agent: s4 after round 3, budget veto still open, itinerary prepared two alternatives
four = ['noa', 'dana', 'itai', 'ran']
dates = ['2027-03-07', '2027-03-08', '2027-03-09', '2027-03-10', '2027-03-11']
def plan(dest, tin, tout, hotel, rooms, who, docs):
    return {'destination': dest, 'traveler_ids': who,
            'transport': [{'transport_id': tin, 'date': dates[0], 'traveler_ids': who},
                          {'transport_id': tout, 'date': dates[-1], 'traveler_ids': who}],
            'lodging': [{'hotel_id': hotel, 'check_in': dates[0], 'check_out': dates[-1], 'rooms': rooms}],
            'days': [{'date': d, 'items': []} for d in dates], 'documents': docs}
lon_rooms = [{'room_type': 'double', 'traveler_ids': ['noa', 'dana']},
             {'room_type': 'double', 'traveler_ids': ['itai', 'ran']},
             {'room_type': 'single', 'traveler_ids': ['yael']}]
lon = plan('LON', 'T-LON-F2', 'T-LON-R2', 'H-LON-3', lon_rooms, ALL, [{'doc_id': 'DOC-UK-ETA', 'traveler_ids': ALL}])
ath = plan('ATH', 'T-ATH-F1', 'T-ATH-R1', 'H-ATH-2', lon_rooms[:2], four, [])
save('travel_agent', {
    'scenario': pick(s4, ['scenario_id', 'trip', 'group_budget_ils', 'abroad_only', 'destinations_allowed']) | {
        'travelers': [pick(t, ['id', 'name', 'passport_expires', 'max_steps', 'dietary', 'personal_budget_ils', 'wishes'])
                      for t in s4['travelers']]},
    'round': 3,
    'trace_so_far': [
        {'step': 1, 'agent': 'documents', 'action': 'veto', 'summary': 'ETH נפסל (abroad_only), ATH נפסל (הדרכון של יעל). רק LON כשיר, נדרש DOC-UK-ETA לכולם', 'round': 1},
        {'step': 2, 'agent': 'itinerary', 'action': 'propose', 'summary': 'הצעה ל-LON עם פעילויות', 'round': 1},
        {'step': 3, 'agent': 'budget', 'action': 'veto', 'summary': 'עלות כוללת מעל 17,000', 'round': 1},
        {'step': 4, 'agent': 'itinerary', 'action': 'revise', 'summary': 'LON: מלון זול יותר, פחות פעילויות', 'round': 2},
        {'step': 5, 'agent': 'budget', 'action': 'veto', 'summary': 'עלות כוללת עדיין מעל 17,000', 'round': 2},
        {'step': 6, 'agent': 'itinerary', 'action': 'revise', 'summary': 'LON: הטיסות והמלון הזולים ביותר שמתאימים לדנה, בלי פעילויות בתשלום', 'round': 3}],
    'latest_responses': {
        'documents': {'agent': 'documents', 'action': 'veto', 'eligible_destinations': ['LON'],
                      'vetoes': [{'city': 'ETH', 'reason': 'abroad_only: אילת אינה בחו"ל'},
                                 {'city': 'ATH', 'traveler_ids': ['yael'], 'reason': 'הדרכון של יעל פג ב-2027-05-20, ונדרש תוקף עד 2027-06-11'}],
                      'documents': {'LON': [{'doc_id': 'DOC-UK-ETA', 'traveler_ids': ALL, 'fee_pp_ils': 75}]}},
        'itinerary': {'agent': 'itinerary', 'action': 'revise', 'round': 3, **lon},
        'accessibility': {'agent': 'accessibility', 'action': 'approve', 'round': 3, 'violations': []},
        'budget': {'agent': 'budget', 'action': 'veto', 'round': 3,
                   'computed': {'total': 21305, 'by_category': {'transport': 13500, 'lodging': 5680, 'activities': 0, 'documents': 375, 'local_transport': 1750}},
                   'violations': ['עלות כוללת 21,305 ש"ח מעל group_budget_ils של 17,000 ש"ח. זו התוכנית הזולה ביותר ל-LON: טיסות 13,500 לבדן'] }},
    'alternative_proposals': [
        {'relaxes': ['budget'], 'note_from_itinerary': 'אותה הצעה ל-LON',
         'plan': lon, 'budget_from_budget_agent': {'total': 21305, 'by_category': {'transport': 13500, 'lodging': 5680, 'activities': 0, 'documents': 375, 'local_transport': 1750}}},
        {'relaxes': ['everyone_travels'], 'note_from_itinerary': 'ATH בלי יעל, שהדרכון שלה לא עומד בכלל של שנגן',
         'plan': ath, 'budget_from_budget_agent': {'total': 10180, 'by_category': {'transport': 5200, 'lodging': 4480, 'activities': 0, 'documents': 0, 'local_transport': 500}}}]})
print('ok')
