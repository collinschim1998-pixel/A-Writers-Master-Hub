"""Train two local statistical classifiers; requires verified homogeneous documents.
Manifest CSV: path,label,group,split. Labels human,ai,ai_paraphrased.
Group related prompts, authors, revisions and AI/paraphrased pairs together.
Never train on private writer work without explicit consent.
"""
import argparse,csv,json,hashlib,math
from pathlib import Path
from collections import Counter
from window_ai import VERSION,KEYS,windows,mapped_scores
from local_ai_review import extract_text

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('manifest'); ap.add_argument('output'); ap.add_argument('--target-fpr',type=float,default=.05); args=ap.parse_args()
    if not 0<args.target_fpr<=.1: ap.error('Choose a target false positive rate between 0 and 0.1.')
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import roc_auc_score
    labels=('human','ai','ai_paraphrased'); splits={s:[] for s in ('train','calibration','test')}; groups={}; hashes=set()
    mf=Path(args.manifest).resolve()
    with mf.open(newline='',encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            label=r['label'].strip(); group=r['group'].strip(); split=r['split'].strip()
            if label not in labels or split not in splits or not group: raise ValueError('Invalid manifest row')
            if groups.setdefault(group,split)!=split: raise ValueError('Group leakage: '+group)
            text=extract_text((mf.parent/r['path']).resolve()); digest=hashlib.sha256(' '.join(text.lower().split()).encode()).hexdigest()
            if digest in hashes: raise ValueError('Duplicate document: '+r['path'])
            hashes.add(digest); s,w=windows(text); splits[split].append((label,group,len(s),w))
    for split,docs in splits.items():
        minimum=50 if split=='train' else 30
        for label in labels:
            subset=[d for d in docs if d[0]==label]
            if len(subset)<minimum or len({d[1] for d in subset})<10: raise ValueError(f'{split}: need {minimum} documents and 10 distinct groups per label')
    def fit(negative,positive):
        X=[]; y=[]; weight=[]
        for label,group,n,w in splits['train']:
            if label not in negative+positive: continue
            for _,_,f in w: X.append([f[k] for k in KEYS]); y.append(int(label in positive)); weight.append(1/len(w))
        scaler=StandardScaler().fit(X,sample_weight=weight); clf=LogisticRegression(max_iter=1500,class_weight='balanced',random_state=42).fit(scaler.transform(X),y,sample_weight=weight)
        m={'coef':clf.coef_[0].tolist(),'intercept':float(clf.intercept_[0]),'mean':scaler.mean_.tolist(),'scale':scaler.scale_.tolist()}
        def doc_scores(split):
            return [(max(mapped_scores(n,w,m)),int(label in positive)) for label,_,n,w in splits[split] if label in negative+positive]
        cal=doc_scores('calibration'); neg=sorted(p for p,y in cal if not y); allowed=math.floor(len(neg)*args.target_fpr)
        m['threshold']=float(np.nextafter(neg[len(neg)-allowed-1],1.0))
        if not 0<m['threshold']<=1: raise ValueError('No valid threshold')
        def metrics(split):
            pairs=doc_scores(split); p=np.array([x for x,_ in pairs]); y=np.array([y for _,y in pairs]); flags=p>=m['threshold']
            return {'negative_documents':int((y==0).sum()),'positive_documents':int((y==1).sum()),'document_fpr':float(flags[y==0].mean()),'document_recall':float(flags[y==1].mean()),'roc_auc':float(roc_auc_score(y,p))}
        return m,metrics('calibration'),metrics('test')
    gen,gc,gt=fit(('human',),('ai','ai_paraphrased')); par,pc,pt=fit(('ai',),('ai_paraphrased',))
    a={'version':VERSION,'features':KEYS,'generation':gen,'paraphrase':par,'target_fpr':args.target_fpr,'calibration_metrics':{'generation':gc,'paraphrase':pc},'test_metrics':{'generation':gt,'paraphrase':pt},'note':'Document-level metrics on held-out homogeneous samples; sentence localization and mixed-text accuracy are NOT established. No deployment approval implied.'}
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(a,indent=2),encoding='utf-8'); print(json.dumps(a['test_metrics'],indent=2))
if __name__=='__main__': main()
