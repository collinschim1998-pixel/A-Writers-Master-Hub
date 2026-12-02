"""Offline pretrained academic text classifier; review signal only, no document matching.
Architecture documented at https://huggingface.co/desklib/ai-text-detector-academic-v1.01
"""
from __future__ import annotations
import math, os, re
from functools import lru_cache
from pathlib import Path
from statistical_ai import LOCK, tokens

MODEL_ID = 'desklib/ai-text-detector-academic-v1.01'

@lru_cache(maxsize=1)
def load_model(directory):
    path = Path(directory)
    if not path.is_dir() or not (path/'model.safetensors').is_file():
        raise ValueError('Local safetensors model not installed.')
    import torch
    from torch import nn
    from transformers import AutoConfig, AutoTokenizer, AutoModel, PreTrainedModel
    class AcademicDetector(PreTrainedModel):
        config_class = AutoConfig
        def __init__(self, config):
            super().__init__(config)
            self.model = AutoModel.from_config(config, trust_remote_code=False)
            self.classifier = nn.Linear(config.hidden_size, 1)
            self.post_init()
        def forward(self, input_ids, attention_mask):
            hidden = self.model(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
            mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
            return self.classifier((hidden*mask).sum(1)/mask.sum(1).clamp(min=1))
    torch.set_num_threads(max(1,min(4,int(os.getenv('AWH_LM_THREADS','2')))))
    opts=dict(local_files_only=True, trust_remote_code=False)
    config=AutoConfig.from_pretrained(str(path),**opts)
    if config.model_type!='deberta-v2' or config.hidden_size!=1024:
        raise ValueError('Unexpected model architecture.')
    tok=AutoTokenizer.from_pretrained(str(path),**opts)
    model, info=AcademicDetector.from_pretrained(str(path),config=config,use_safetensors=True,output_loading_info=True,**opts)
    if info.get('missing_keys') or info.get('mismatched_keys') or info.get('error_msgs'):
        raise ValueError('Checkpoint weights incomplete or incompatible.')
    return torch, tok, model.to('cpu').eval()

def infer(directory, texts):
    torch, tok, model=load_model(directory)
    scores=[]
    with torch.inference_mode():
        for text in texts:
            batch=tok(text, return_tensors='pt', truncation=False)
            if batch['input_ids'].shape[1]>768:
                raise ValueError('Context exceeds model token limit; split text into smaller sections.')
            p=torch.sigmoid(model(batch['input_ids'],batch['attention_mask'])).item()
            if not math.isfinite(p) or not 0<=p<=1: raise ValueError('Invalid score')
            scores.append(p)
    return scores

def analyze_neural(s,w,directory):
    """Map overlapping contextual model scores to qualifying sentences, without double counting."""
    n=sum(len(tokens(x)) for x in s)
    base={'version':'awmh-neural-v1','engine':'DeBERTa academic classifier','window_count':len(w),'sentence_count':len(s),'qualifying_words':n,'target_words':300,'paraphrase_available':False}
    revision=os.getenv('AWH_NEURAL_MODEL_REVISION','').strip()
    if not re.fullmatch(r'[0-9a-f]{40}',revision):
        return dict(base,status='UNAVAILABLE',message='Configure the exact 40-character model revision before using this checkpoint.')
    if not LOCK.acquire(blocking=False):
        return dict(base,status='BUSY',message='Local model is busy. Recheck this document later.')
    try:
        threshold=float(os.getenv('AWH_NEURAL_REVIEW_THRESHOLD','0.95'))
        if not .5<=threshold<=1: raise ValueError('Invalid threshold')
        scores=infer(directory,['\n'.join(s[a:b]) for a,b,_ in w])
        if len(scores)!=len(w) or any(not math.isfinite(p) or not 0<=p<=1 for p in scores): raise ValueError('Invalid window outputs')
        sums=[0.]*len(s); counts=[0]*len(s)
        for (a,b,_),p in zip(w,scores):
            for i in range(a,b): sums[i]+=p; counts[i]+=1
        if not all(counts): raise ValueError('Incomplete context coverage')
        mapped=[v/c for v,c in zip(sums,counts)]
        flags=[i for i,p in enumerate(mapped) if p>=threshold]
        lengths=[len(tokens(x)) for x in s]
        share=100*sum(lengths[i] for i in flags)/n
        rows=[{'sentence_number':i+1,'text':s[i][:2000],'category':'generation_review','generation_score':round(mapped[i],4)} for i in flags]
        return dict(base,status='READY',model_id=MODEL_ID+'@'+revision,generation_threshold=threshold,paraphrase_threshold=None,paraphrase_word_share=None,generation_word_share=round(share,2),flagged_sentence_count=len(flags),flagged_sentence_percent=round(100*len(flags)/len(s),2),mean_context_score=round(sum(p*k for p,k in zip(mapped,lengths))/n,6),passages=rows[:100],display_truncated=len(rows)>100,test_metrics={'status':'Not independently validated on AWMH documents'},message='Pretrained academic model screening. Overlapping context scores are not sentence-level probabilities or proof of authorship. Threshold is provisional, not locally calibrated. Separate paraphrase classification is unavailable in neural mode.')
    except Exception as exc:
        return dict(base,status='UNAVAILABLE',message=f'Local neural classifier unavailable ({type(exc).__name__}). No neural score inferred.')
    finally: LOCK.release()
