"""Local CLI for evaluating a held-out text or supported document using the actual installed model."""
import argparse,json
from pathlib import Path
from local_ai_review import analyze_file
p=argparse.ArgumentParser(description=__doc__);p.add_argument('file');a=p.parse_args()
r=analyze_file(Path(a.file));w=r.get('window_analysis',{})
print(json.dumps(w,indent=2,ensure_ascii=False))
if w.get('status')!='READY':raise SystemExit(2)
