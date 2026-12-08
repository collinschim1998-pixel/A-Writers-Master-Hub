"""Train an optional document-level classifier from verified, consented samples.
CSV columns: path,label,group,split. label=human|ai; split=train|calibration|test.
All related drafts, prompts, authors and paraphrases must share a group/split.
Do not use this program to train on private writer files without consent.
"""
import argparse,csv,json,math,hashlib,os
from pathlib import Path
from collections import Counter
from statistical_ai import VERSION,BASE_KEYS,LM_KEYS,features,token_losses
from local_ai_review import extract_text
from extended_ai import EXTRA_KEYS,extra_features

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('manifest'); ap.add_argument('output'); ap.add_argument('--mode',choices=['stats','lm'],default='stats'); ap.add_argument('--target-fpr',type=float,default=.05); args=ap.parse_args()
    if not 0<args.target_fpr<=.1: ap.error('target-fpr must be >0 and <=0.1')
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    import numpy as np
    manifest=Path(args.manifest).resolve(); keys=list(BASE_KEYS)+list(EXTRA_KEYS)+(list(LM_KEYS) if args.mode=='lm' else [])
    lm_path=os.environ.get('AWH_LM_MODEL_DIR',''); lm_id=os.environ.get('AWH_LM_MODEL_ID','')
    if args.mode=='lm' and (not lm_path or not lm_id): ap.error('Set AWH_LM_MODEL_DIR and AWH_LM_MODEL_ID to the exact local model/version.')
    groups={}; digests=set(); rows={k:[] for k in ['train','calibration','test']}
    with manifest.open(newline='',encoding='utf-8-sig') as inp:
        for row in csv.DictReader(inp):
            split=row['split'].strip(); label=row['label'].strip(); group=row['group'].strip()
            if split not in rows or label not in ('human','ai') or not group: raise ValueError('Invalid split, label or group.')
            if group in groups and groups[group]!=split: raise ValueError(f'Group leakage: {group}')
            groups[group]=split
            p=(manifest.parent/row['path']).resolve(); text=extract_text(p)
            digest=hashlib.sha256(' '.join(text.lower().split()).encode()).hexdigest()
            if digest in digests: raise ValueError(f'Duplicate text: {p.name}')
            digests.add(digest); f=features(text); f.update(extra_features(text))
            if args.mode=='lm': f.update(token_losses(text,lm_path)[0])
            rows[split].append(([f[k] for k in keys],int(label=='ai'),group))
    for split,items in rows.items():
        counts=Counter(y for _,y,_ in items); group_counts={y:len({g for _,yy,g in items if yy==y}) for y in (0,1)}
        minimum=50 if split=='train' else 30
        if min(counts.get(0,0),counts.get(1,0))<minimum or min(group_counts.values())<10: raise ValueError(f'{split}: need >= {minimum} documents and >=10 groups per label.')
    def xy(split): return np.array([r[0] for r in rows[split]]),np.array([r[1] for r in rows[split]])
    x,y=xy('train'); scaler=StandardScaler().fit(x); model=LogisticRegression(max_iter=1000,random_state=42,class_weight='balanced').fit(scaler.transform(x),y)
    def predictions(split): x,y=xy(split); return model.predict_proba(scaler.transform(x))[:,1],y
    scores,y=predictions('calibration'); humans=sorted(scores[y==0]); permitted=math.floor(len(humans)*args.target_fpr)
    # Highest sensitivity available while respecting empirical calibration human FPR.
    boundary=humans[len(humans)-permitted-1]; threshold=float(np.nextafter(boundary,1.0))
    if not 0<threshold<=1: raise ValueError('No valid cutoff.')
    def metrics(split):
        p,y=predictions(split); flags=p>=threshold; return {'human_n':int((y==0).sum()),'ai_n':int((y==1).sum()),'false_positive_rate':round(float(flags[y==0].mean()),4),'true_positive_rate':round(float(flags[y==1].mean()),4),'roc_auc':round(float(roc_auc_score(y,p)),4)}
    artifact={'version':'awmh-statistical-v7','mode':args.mode,'lm_id':lm_id if args.mode=='lm' else None,'features':keys,'coef':model.coef_[0].tolist(),'intercept':float(model.intercept_[0]),'mean':scaler.mean_.tolist(),'scale':scaler.scale_.tolist(),'threshold':threshold,'target_fpr':args.target_fpr,'calibration_metrics':metrics('calibration'),'test_metrics':metrics('test'),'note':'Empirical rates on this corpus only. Not a percent of AI-authored text. No deployment approval implied.'}
    Path(args.output).write_text(json.dumps(artifact,indent=2),encoding='utf-8'); print(json.dumps({k:artifact[k] for k in ('threshold','calibration_metrics','test_metrics')},indent=2))
if __name__=='__main__': main()
