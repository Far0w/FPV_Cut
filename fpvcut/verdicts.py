"""What the pilot thinks of the shorts, as the project keeps it."""
import re

BAD, GOOD, SUPER = 1, 2, 3      # 0 is a shot seen without an opinion
FAVOURITES = 2
ROUNDS = 30
KEY = '[0-9a-f]{16}'


def check_review(review):
    """Verdicts and rounds come from the page or from a project file."""
    def number(n):
        return type(n) is int and 0 <= n < 2**40

    def texts(rows, pattern, most):
        return isinstance(rows, list) and len(rows) <= most and all(
            isinstance(v, str) and re.fullmatch(pattern, v) for v in rows)

    def judged(v):
        clip = v.get('clip') if isinstance(v, dict) else None
        return (isinstance(v, dict) and texts([v.get('short')], KEY, 1) and isinstance(v.get('name'), str)
                and all(number(v.get(k)) for k in ('at', 'start', 'size', 'used', 'landing')) and v['used'] > 0
                and type(v.get('v')) is int and 0 <= v['v'] <= SUPER and texts([v.get('label', '')], '.{0,40}', 1)
                and (clip is None or number(clip)) and type(v.get('shift', 0)) is int and abs(v.get('shift', 0)) < 2**20)

    def kept(plan):
        return (isinstance(plan, dict) and texts([plan.get('key')], KEY, 1)
                and isinstance(plan.get('segments'), list) and isinstance(plan.get('marks'), list)
                and len(plan['marks']) == len(plan['segments']) and isinstance(plan.get('order'), list)
                and all(m is None or isinstance(m, list) and len(m) == 2 and isinstance(m[0], str) and number(m[1])
                        for m in plan['marks']))
    ok = isinstance(review, dict)
    if ok:
        rounds = review.get('rounds', [])
        ok = (isinstance(rounds, list) and len(rounds) <= ROUNDS
              and all(isinstance(r, dict) and isinstance(r.get('plans'), list) and isinstance(r.get('before'), list)
                      and 1 <= len(r['plans']) == len(r['before']) <= FAVOURITES
                      and isinstance(r.get('music'), str) and all(map(kept, r['plans']+r['before'])) for r in rounds)
              and number(review.get('active', 0)) and review.get('active', 0) <= len(rounds)
              and isinstance(review.get('verdicts', []), list) and len(review.get('verdicts', [])) <= 20000
              and all(map(judged, review.get('verdicts', [])))
              and texts(review.get('favourites', []), KEY, 1000)
              and texts(review.get('taught', []), '.{1,120}', 5000)
              and texts([review.get('built', '')], '.{0,64}', 1)
              and isinstance(review.get('avoid', []), list) and len(review.get('avoid', [])) <= 20000
              and all(isinstance(a, list) and len(a) == 3 and isinstance(a[0], str) and number(a[1]) and number(a[2])
                      and a[1] < a[2] for a in review.get('avoid', [])))
    if not ok:
        raise ValueError('Invalid review of the shorts.')
