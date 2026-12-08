import json,tempfile,unittest
from pathlib import Path
from extended_ai import extra_features,EXTRA_KEYS
from statistical_ai import features,BASE_KEYS,VERSION,classifier_result
from local_ai_review import analyze_document_text
class TestExtended(unittest.TestCase):
    def test_profile(self):
        text=' '.join('Furthermore, the researcher documented the evidence and carefully reviewed the report.' if i%2 else 'The researcher found several relevant sources for discussion and compared the outcomes.' for i in range(25))
        r=analyze_document_text(text)
        self.assertEqual(r['extended_statistics']['status'],'READY')
        self.assertTrue(r['extended_statistics']['metrics']['phrase_hits_per_1000']>0)
        self.assertIsNone(analyze_document_text('Short sentence.')['score'])
        self.assertEqual(r['statistics']['classifier']['status'],'NOT_CONFIGURED')
    def test_artifacts(self):
        text=' '.join('The analysis evaluates documents carefully, using evidence to review the findings.' for _ in range(25))
        f=features(text);f.update(extra_features(text))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'model.json'
            for version,keys in ((VERSION,list(BASE_KEYS)),('awmh-statistical-v7',list(BASE_KEYS)+list(EXTRA_KEYS))):
                model=dict(version=version,mode='stats',features=keys,coef=[0]*len(keys),mean=[0]*len(keys),scale=[1]*len(keys),intercept=1,threshold=.8,test_metrics={'fixture':'plumbing only'})
                path.write_text(json.dumps(model));result=classifier_result(f,str(path),'')
                self.assertEqual(result['status'],'READY');self.assertFalse(result['review_suggested'])
if __name__=='__main__':unittest.main()
