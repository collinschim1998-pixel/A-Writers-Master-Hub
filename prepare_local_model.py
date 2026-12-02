"""Run on a trusted machine with internet access, never on uploaded documents."""
import argparse
from pathlib import Path
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('destination');p.add_argument('--revision',required=True,help='Exact trusted Hugging Face commit hash');a=p.parse_args()
    from huggingface_hub import snapshot_download
    if len(a.revision)!=40 or any(c not in '0123456789abcdef' for c in a.revision):p.error('Supply an exact 40-character model commit hash.')
    dest=Path(a.destination);dest.mkdir(parents=True,exist_ok=True)
    snapshot_download(repo_id='distilbert/distilgpt2',revision=a.revision,local_dir=str(dest),allow_patterns=['config.json','generation_config.json','model.safetensors','tokenizer.json','tokenizer_config.json','vocab.json','merges.txt','special_tokens_map.json'])
    print('Model saved locally. Use AWH_LM_MODEL_ID=distilbert/distilgpt2@'+a.revision)
