#!/usr/bin/env python3
"""Run the /resolve seed set and report exact / overlapping / different / none
plus p95 latency.

Live endpoint (needs APP_KEY, the same key the app sends):
  APP_KEY=... python3 tools/resolve_eval.py --url https://rafiq-api-lsu0.onrender.com \
      --seed /path/to/seedset.jsonl

Local service (needs GROQ_API_KEY in the environment, and a persistent
RAFIQ_LOG_SECRET or APP_KEY):
  python3 tools/resolve_eval.py --local --seed /path/to/seedset.jsonl
"""
import argparse
import json
import os
import statistics
import sys
import time
import uuid


def load_seed(path):
    out = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                out.append(json.loads(line))
    return out


def overlap(matches, want_from, want_to):
    ws, wa = (int(x) for x in want_from.split(':'))
    we = int(want_to.split(':')[1])
    for m in matches:
        ms, ma = (int(x) for x in m['from'].split(':'))
        me = int(m['to'].split(':')[1])
        if ms == ws and not (me < wa or ma > we):
            return True
    return False


# نفس هيدر الجهاز اللي التطبيق بيبعته، بقيمة بادئها eval- عشان اللوج يفرّق
# طلبات القياس عن طلبات الناس الحقيقية.
DEVICE_ID = 'eval-' + uuid.uuid4().hex[:8]


def call_live(url, key, item):
    import urllib.request
    body = json.dumps({'request_id': item['rid'], 'query': item['q']}).encode()
    req = urllib.request.Request(url.rstrip('/') + '/resolve', data=body,
                                 headers={'content-type': 'application/json',
                                          'X-App-Key': key,
                                          'X-Device-Id': DEVICE_ID})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    return data, (time.time() - t0) * 1000.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', required=True)
    ap.add_argument('--url')
    ap.add_argument('--local', action='store_true')
    a = ap.parse_args()
    items = load_seed(a.seed)
    svc = None
    if a.local:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from rafiq.core import SurahIndex, TafsirStore, Router
        from rafiq.quran import QuranText
        from rafiq.concepts import Concepts
        from rafiq.retrieval import Retriever
        from rafiq import resolve as resolve_mod, chat as chat_mod
        idx, store = SurahIndex(), TafsirStore()
        router, quran = Router(idx, store), QuranText()
        svc = resolve_mod.ResolveService(
            idx, store, router, quran, Retriever(idx, store, router), Concepts(),
            client=chat_mod.GroqClient(os.getenv('GROQ_API_KEY', '')),
            model=os.getenv('RAFIQ_RESOLVE_MODEL', 'openai/gpt-oss-120b'))
    exact = overlap_n = diff = none = err = 0
    lat = []
    for n, item in enumerate(items, 1):
        item['rid'] = 'eval-%s-%d' % (uuid.uuid4().hex[:8], n)
        try:
            if svc is not None:
                t0 = time.time()
                res = svc.resolve(item['rid'], item['q'])
                ms = (time.time() - t0) * 1000.0
            else:
                res, ms = call_live(a.url, os.getenv('APP_KEY', ''), item)
        except Exception as e:
            err += 1
            print('ERROR line %d: %s' % (n, e))
            continue
        lat.append(ms)
        if res.get('request_id') != item['rid']:
            err += 1
            print('BAD ECHO line %d' % n)
            continue
        ms_ = res.get('matches') or []
        if res.get('status') != 'match' or not ms_:
            none += 1
            continue
        if any(m['from'] == item['from'] and m['to'] == item['to'] for m in ms_):
            exact += 1
        elif overlap(ms_, item['from'], item['to']):
            overlap_n += 1
        else:
            diff += 1
    lat.sort()
    p95 = lat[int(len(lat) * 0.95) - 1] if lat else 0.0
    print('items %d | exact %d | overlapping %d | different %d | none %d | errors %d'
          % (len(items), exact, overlap_n, diff, none, err))
    print('latency ms: p50 %.0f | p95 %.0f | max %.0f'
          % (statistics.median(lat) if lat else 0, p95, lat[-1] if lat else 0))
    return 0


if __name__ == '__main__':
    sys.exit(main())
