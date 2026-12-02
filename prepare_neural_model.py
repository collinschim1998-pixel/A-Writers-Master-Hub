"""Download public model weights once on a trusted internet-connected machine; no document upload."""
import argparse, re
from pathlib import Path
from huggingface_hub import snapshot_download
from neural_ai import MODEL_ID
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('destination');p.add_argument('--revision',required=True,help='Exact reviewed 40-character model commit SHA from Hugging Face Files/versions')
a=p.parse_args()
if not re.fullmatch(r'[0-9a-f]{40}',a.revision):p.error('Exact model commit SHA required')
snapshot_download(repo_id=MODEL_ID,revision=a.revision,local_dir=a.destination,allow_patterns=['config.json','model.safetensors','tokenizer.json','tokenizer_config.json','special_tokens_map.json','spm.model','README.md','LICENSE'])
if not (Path(a.destination)/'model.safetensors').exists(): raise SystemExit('No complete safetensors checkpoint found.')
print('Set AWH_NEURAL_MODEL_DIR='+str(Path(a.destination).resolve()))
print('Set AWH_NEURAL_MODEL_REVISION='+a.revision)
