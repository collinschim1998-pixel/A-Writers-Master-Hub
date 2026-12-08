"""Two-stage local statistical classification over overlapping prose windows.
No network, no database matching, no trained weights bundled. Advisory only.
"""
from __future__ import annotations
import json, math, os
from pathlib import Path
from statistics import mean
from statistical_ai import features, sentences, tokens, BASE_KEYS

VERSION = 'awmh-window-v1'
KEYS = [k for k in BASE_KEYS if k != 'paragraph_cv']
TARGET_WORDS = 300
MAX_WINDOWS = 36
MAX_WORDS = 5000


def windows(text):
    s = sentences(text)
    lengths = [len(tokens(x)) for x in s]
    if sum(lengths) < 180 or len(s) < 7:
        raise ValueError('At least 180 qualifying words and seven prose sentences are required.')
    if sum(lengths) > MAX_WORDS or len(tokens(text)) > MAX_WORDS:
        raise ValueError('Window analysis supports up to 5,000 words; split longer documents into sections.')
    result = []
    start = 0
    while start < len(s):
        end = start
        words = 0
        while end < len(s) and (words < TARGET_WORDS or end-start < 7):
            words += lengths[end]; end += 1
        if end == len(s) and (words < 180 or end-start < 7):
            while start > 0 and (words < 180 or end-start < 7):
                start -= 1; words += lengths[start]
        if not result or (start,end) != result[-1][:2]:
            result.append((start,end,features('\n\n'.join(s[start:end]))))
        if end == len(s): break
        start += max(1,(end-start)//2)
        if len(result) >= MAX_WINDOWS:
            raise ValueError('Document exceeds the window-analysis resource limit; split it into sections.')
    return s,result


def _prob(f, m):
    vals = [float(m['intercept'])]
    for k,c,mu,sd in zip(KEYS,m['coef'],m['mean'],m['scale']):
        if float(sd) <= 0: raise ValueError('Invalid scale')
        vals.append(float(c)*(f[k]-float(mu))/float(sd))
    z = sum(vals)
    if not math.isfinite(z): raise ValueError('Invalid model score')
    return 1/(1+math.exp(-max(-60,min(60,z))))


def load_artifact(path):
    p=Path(path)
    if p.stat().st_size > 1000000: raise ValueError('Artifact too large')
    a=json.loads(p.read_text(encoding='utf-8'))
    if a.get('version')!=VERSION or a.get('features')!=KEYS: raise ValueError('Model feature version mismatch')
    for name in ('generation','paraphrase'):
        m=a[name]
        if any(len(m[k])!=len(KEYS) for k in ('coef','mean','scale')): raise ValueError('Bad coefficient length')
        if not 0<float(m['threshold'])<=1: raise ValueError('Invalid threshold')
        if not all(math.isfinite(float(x)) for k in ('coef','mean','scale') for x in m[k]) or not math.isfinite(float(m['intercept'])): raise ValueError('Non-finite parameters')
    if not isinstance(a['test_metrics'],dict): raise ValueError('Missing evaluation metadata')
    return a


def mapped_scores(n, w, model):
    sums=[0.0]*n; counts=[0]*n
    for start,end,f in w:
        p=_prob(f,model)
        for i in range(start,end): sums[i]+=p; counts[i]+=1
    if not all(counts): raise ValueError('Incomplete coverage')
    return [s/c for s,c in zip(sums,counts)]


def analyze_windows(text):
    try: s,w=windows(text)
    except ValueError as exc: return {'status':'INSUFFICIENT','message':str(exc)}
    base={'version':VERSION,'window_count':len(w),'sentence_count':len(s),'qualifying_words':sum(len(tokens(x)) for x in s),'target_words':TARGET_WORDS,'message':'Window scores are contextual screening signals, not independent sentence probabilities or proof of authorship.'}
    neural_path=os.environ.get('AWH_NEURAL_MODEL_DIR','').strip()
    neural_result=None
    if neural_path:
        from neural_ai import analyze_neural
        neural_result=analyze_neural(s,w,neural_path)
        if neural_result['status']=='READY':return neural_result
    path=os.environ.get('AWH_WINDOW_CLASSIFIER_PATH','').strip()
    if neural_result and not path:return neural_result
    if not path:
        return dict(base,status='NOT_CONFIGURED',message='Overlapping windows prepared; no trained two-stage window classifier is installed. No AI or paraphrase scores available.')
    try:
        a=load_artifact(path)
        g=mapped_scores(len(s),w,a['generation']); p=mapped_scores(len(s),w,a['paraphrase'])
        gt=float(a['generation']['threshold']); pt=float(a['paraphrase']['threshold'])
        flagged=[i for i,x in enumerate(g) if x>=gt]
        para={i for i in flagged if p[i]>=pt}
        rows=[{'sentence_number':i+1,'text':s[i][:2000], 'generation_score':round(g[i],4), 'paraphrase_score':round(p[i],4),'category':'paraphrase_review' if i in para else 'generation_review'} for i in flagged]
        # Word-weighted flagged share, counting each sentence once; no overlap double-count.
        n=base['qualifying_words']; genwords=sum(len(tokens(s[i])) for i in flagged if i not in para); parawords=sum(len(tokens(s[i])) for i in para)
        return dict(base,status='READY',engine='Trained contextual classifier',fallback_from_neural=bool(neural_result),generation_threshold=gt,paraphrase_threshold=pt,flagged_sentence_count=len(flagged),flagged_sentence_percent=round(100*len(flagged)/len(s),2),generation_word_share=round(100*genwords/n,2),paraphrase_word_share=round(100*parawords/n,2),passages=rows[:100],display_truncated=len(rows)>100,test_metrics=a['test_metrics'])
    except Exception as exc:
        return dict(base,status='UNAVAILABLE',message=f'Window classifier unavailable ({type(exc).__name__}). No authorship score was inferred.')


def report_signal(r):
    if r['status']!='READY':
        detail=r['message']
    elif r.get('paraphrase_available') is False:
        detail=(f"Pretrained academic classifier: {r['generation_word_share']:.2f}% of qualifying words flagged. "
                'Contextual screening only; paraphrase classifier unavailable. Not independently validated locally.')
    else:
        detail=(f"{r['window_count']} overlapping windows, {r['sentence_count']} qualifying sentences. "
                f"Generation-review share {r['generation_word_share']:.2f}% and conditional paraphrase-review share {r['paraphrase_word_share']:.2f}% of qualifying words. "
                'These are thresholded model flags, not verified proportions of AI text. Contextual scores require human review.')
    return {'title':'Two-stage contextual classifier','detail':detail,'points':0,'excerpt':''}
