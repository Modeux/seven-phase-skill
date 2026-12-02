import json,glob,os,time,collections
cut=time.time()-21*86400
files=[f for f in glob.glob(os.path.expanduser('~/.claude/projects/-Users-huntwu-Desktop-deepweave-deepweave*/*.jsonl')) if os.path.getmtime(f)>cut]
C=collections.Counter(); H=collections.defaultdict(collections.Counter)
for f in files:
    for line in open(f,encoding='utf-8',errors='ignore'):
        if 'AskUserQuestion' not in line and 'questions' not in line: continue
        try:d=json.loads(line)
        except:continue
        if d.get('isSidechain'): continue
        t=d.get('toolUseResult')
        if not isinstance(t,dict) or 'questions' not in t or 'answers' not in t: continue
        ts=d.get('timestamp','')
        if ts and ts<'2026-11-11': continue
        ans=t.get('answers') or {}
        for q in t['questions']:
            a=ans.get(q.get('question',''))
            opts=[o.get('label','') for o in q.get('options',[])]
            h=q.get('header','')
            if a is None: k='no-answer'
            elif q.get('multiSelect'): k='multi'
            elif opts and a==opts[0]: k='first'
            elif a in opts: k='other-option'
            else: k='free-text'
            C[k]+=1
            cat=('prod' if any(x in h for x in ['prod','正式','查詢']) else 'model' if '模型' in h else 'commit' if 'ommit' in h or 'push' in h.lower() else 'flow' if h in ('分流','下一步','同步 dev') else 'other')
            H[cat][k]+=1
print(C, sum(C.values()))
for k,v in H.items(): print(k,dict(v),sum(v.values()))
