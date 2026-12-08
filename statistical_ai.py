"""Local statistical features and optional offline language model/classifier.
Not an AI-authorship verdict. No document text is sent over a network.
"""
from __future__ import annotations
import os, re, math, json, threading
from pathlib import Path
from collections import Counter
from statistics import mean, pstdev
from functools import lru_cache

VERSION = 'awmh-statistical-v1'
BASE_KEYS = ('sentence_cv','adjacent_variation','mattr50','hapax_fraction','repeated_trigram_fraction','starter_diversity','paragraph_cv','punctuation_per_100','mean_sentence_words','lexical_entropy')
LM_KEYS = ('mean_token_nll','token_nll_sd','window_nll_sd')
LOCK = threading.Lock()

def tokens(text):
    return re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)?", text.lower())

def sentences(text):
    return [x.strip() for x in re.split(r'(?<=[.!?])\s+|\n\s*\n', text) if len(tokens(x))>=5]

def cv(values):
    return pstdev(values)/mean(values) if values and mean(values)>0 else 0.0

def features(text):
    w=tokens(text); s=sentences(text); lens=[len(tokens(x)) for x in s]; n=len(w)
    if n<180 or len(s)<7: raise ValueError('At least 180 readable English words and seven sentences required.')
    counts=Counter(w); tri=Counter(zip(w,w[1:],w[2:])); starters=Counter(tuple(tokens(x)[:2]) for x in s)
    # Moving average type-token ratio reduces length bias.
    windows=[len(set(w[i:i+50]))/50 for i in range(n-49)]
    paras=[len(tokens(x)) for x in re.split(r'\n\s*\n',text) if len(tokens(x))>=10]
    return dict(zip(BASE_KEYS,[cv(lens),mean(abs(a-b) for a,b in zip(lens,lens[1:]))/mean(lens),mean(windows),sum(v==1 for v in counts.values())/len(counts),sum(v-1 for v in tri.values())/max(1,n-2),len(starters)/len(s),cv(paras),100*len(re.findall(r'[,;:!?—–]',text))/n,mean(lens),-sum(v/n*math.log2(v/n) for v in counts.values())]))

@lru_cache(maxsize=1)
def load_lm(path):
    # Explicit local directory only; never download model weights during a scan.
    if not Path(path).is_dir(): raise ValueError('Local model directory not found.')
    import torch
    from transformers import AutoTokenizer, AutoModelForCausalLM
    torch.set_num_threads(max(1,min(4,int(os.environ.get('AWH_LM_THREADS','2')))))
    tok=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(path,local_files_only=True,trust_remote_code=False,use_safetensors=True).to('cpu').eval()
    return torch,tok,model

def token_losses(text, path):
    # Sliding windows; each predicted token scored once, preserving preceding context.
    # Resource cap is explicit: long documents are sampled at beginning only.
    torch,tok,model=load_lm(path)
    cap=4096
    ids=tok(text,return_tensors='pt',truncation=True,max_length=cap,add_special_tokens=False)['input_ids']
    n=ids.shape[1]; size=min(512,int(getattr(model.config,'max_position_embeddings',512))); stride=min(256,size//2)
    if n<2 or stride<1: raise ValueError('Insufficient language-model tokens.')
    losses=[]; chunks=[]; prev=1
    with torch.inference_mode():
        for begin in range(0,n,stride):
            end=min(begin+size,n)
            if end<=prev: continue
            part=ids[:,begin:end]
            logits=model(part).logits[:,:-1,:]
            all_loss=torch.nn.functional.cross_entropy(logits.reshape(-1,logits.shape[-1]),part[:,1:].reshape(-1),reduction='none')
            start=max(prev,begin+1)-begin-1
            selected=all_loss[start:].tolist()
            if selected: losses.extend(selected); chunks.append(mean(selected))
            prev=end
            if end==n: break
    if len(losses)!=n-1 or not all(math.isfinite(x) for x in losses): raise ValueError('Language-model score unavailable.')
    m=mean(losses)
    return dict(zip(LM_KEYS,[m,pstdev(losses),pstdev(chunks)])),{'perplexity':round(math.exp(min(m,50)),3),'tokens_scored':len(losses),'token_cap':cap,'possibly_truncated':n==cap}

def classifier_result(f, path, lm_id):
    if not path: return {'status':'NOT_CONFIGURED','message':'No trained classifier configured. Statistics only.'}
    try:
        p=Path(path)
        if p.stat().st_size>1000000: raise ValueError('Artifact too large')
        a=json.loads(p.read_text())
        keys=a['features']; expected=list(BASE_KEYS)+(list(LM_KEYS) if a['mode']=='lm' else [])
        if a.get('version') == 'awmh-statistical-v7':
            from extended_ai import EXTRA_KEYS
            expected=list(BASE_KEYS)+list(EXTRA_KEYS)+(list(LM_KEYS) if a['mode']=='lm' else [])
        if a['version'] not in (VERSION,'awmh-statistical-v7') or a['mode'] not in ('stats','lm') or keys!=expected or (a['mode']=='lm' and (not lm_id or a.get('lm_id')!=lm_id)): raise ValueError('Feature/model mismatch')
        if len(a['coef'])!=len(keys) or len(a['mean'])!=len(keys) or len(a['scale'])!=len(keys): raise ValueError('Invalid coefficient lengths')
        if any(k not in f for k in keys): return {'status':'UNAVAILABLE','message':'Classifier requires language-model features that are not available.'}
        z=float(a['intercept'])+sum(float(c)*(f[k]-float(m))/float(s) for k,c,m,s in zip(keys,a['coef'],a['mean'],a['scale']))
        if not math.isfinite(z): raise ValueError('Invalid score')
        score=1/(1+math.exp(-max(-60,min(60,z))))
        threshold=float(a['threshold']); metrics=a['test_metrics']
        if not 0<threshold<=1 or not math.isfinite(threshold): raise ValueError('Invalid threshold')
        return {'status':'READY','score':round(score,6),'threshold':threshold,'review_suggested':score>=threshold,'test_metrics':metrics,'message':'Document-level model score (not percent AI-written). Human review only.'}
    except Exception as exc:
        return {'status':'UNAVAILABLE','message':f'Classifier artifact unavailable or incompatible ({type(exc).__name__}).'}

def analyze_statistics(text):
    try: f=features(text)
    except ValueError as exc: return {'status':'INSUFFICIENT','message':str(exc)}
    path=os.environ.get('AWH_LM_MODEL_DIR','').strip(); lm_id=os.environ.get('AWH_LM_MODEL_ID','').strip()
    lm={'status':'NOT_CONFIGURED','message':'Local language model not installed/configured.'}
    if path:
        # One CPU inference at a time; do not queue unlimited heavy work.
        if LOCK.acquire(blocking=False):
            try:
                lf,detail=token_losses(text,path); f.update(lf); lm={'status':'READY',**detail,'model_id':lm_id or 'unspecified'}
            except Exception as exc: lm={'status':'UNAVAILABLE','message':f'Language-model analysis unavailable ({type(exc).__name__}).'}
            finally: LOCK.release()
        else: lm={'status':'BUSY','message':'Local model is busy. Recheck this document later.'}
    from extended_ai import extra_features
    f.update(extra_features(text))
    c=classifier_result(f,os.environ.get('AWH_CLASSIFIER_PATH','').strip(),lm_id)
    return {'status':'READY','version':VERSION,'metrics':{k:round(v,5) for k,v in f.items()},'language_model':lm,'classifier':c}

def report_signals(r):
    if r.get('status')!='READY': return []
    f=r['metrics']; lm=r['language_model']; c=r['classifier']
    detail=(f"Sentence length CV {f['sentence_cv']:.3f}; adjacent-length variation {f['adjacent_variation']:.3f}; "
            f"moving vocabulary diversity (50 words) {f['mattr50']:.3f}; repeated trigram fraction {f['repeated_trigram_fraction']:.3f}; "
            f"two-word starter diversity {f['starter_diversity']:.3f}; paragraph-length CV {f['paragraph_cv']:.3f}. These are measurements, not AI evidence by themselves.")
    out=[{'title':'Statistical writing profile','detail':detail,'points':0,'excerpt':''}]
    if lm['status']=='READY':
        msg=f"Perplexity {lm['perplexity']:.3f}; {lm['tokens_scored']} predicted tokens; token loss SD {f['token_nll_sd']:.3f}; window loss SD {f['window_nll_sd']:.3f}. " + ('Input may be truncated to the first 4096 tokens. ' if lm['possibly_truncated'] else '') + 'Lower perplexity indicates predictability, not proof of AI authorship.'
    else: msg=lm['message']
    out.append({'title':'Local language-model perplexity','detail':msg,'points':0,'excerpt':''})
    if c['status']=='READY':
        msg=f"Classifier score {c['score']:.3f} (0–1); calibrated review cutoff {c['threshold']:.3f}. " + ('Human review suggested. ' if c['review_suggested'] else 'Below model review cutoff. ') + 'Not the proportion of AI-written text. Held-out corpus metrics: '+json.dumps(c['test_metrics'],ensure_ascii=True)
    else: msg=c['message']
    out.append({'title':'Calibrated statistical classifier','detail':msg,'points':0,'excerpt':''})
    return out
