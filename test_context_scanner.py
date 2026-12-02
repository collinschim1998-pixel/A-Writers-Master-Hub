"""Local workflow smoke tests. Synthetic model coefficients test plumbing only, NOT accuracy."""
import base64, json, os, tempfile, unittest
from pathlib import Path

_TEMP=tempfile.TemporaryDirectory(); ROOT=Path(_TEMP.name)
os.environ['AWH_DB']=str(ROOT/'test.sqlite')
os.environ['AWH_SECURE_COOKIES']='0'
for k in ('AWH_LM_MODEL_DIR','AWH_CLASSIFIER_PATH','AWH_WINDOW_CLASSIFIER_PATH'):
    os.environ.pop(k,None)
from fastapi.testclient import TestClient
from window_ai import windows, analyze_windows, KEYS, VERSION
from server import app,db,create_user
from local_ai_review import analyze_document_text

TEXT=' '.join(f'The research team reviewed several different documents in section {i} and recorded the relevant information carefully.' for i in range(65))

def fake_model(path):
    # This intentionally trivial artifact exercises serialization and UI branches.
    # It must never be installed on a production service.
    m={'coef':[0.0]*len(KEYS),'mean':[0.0]*len(KEYS),'scale':[1.0]*len(KEYS),'intercept':4.,'threshold':.9}
    path.write_text(json.dumps({'version':VERSION,'features':KEYS,'generation':m,'paraphrase':m,'test_metrics':{'fixture':'synthetic plumbing only'}}))

class TestScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with db() as con:
            for role in ('writer','account_owner','client','bidder','admin','editor'):
                create_user(con,'Test '+role,role+'@example.test','TestPassword123!',role)
    def client(self,role):
        c=TestClient(app); r=c.post('/api/login',json={'email':role+'@example.test','password':'TestPassword123!'});self.assertEqual(r.status_code,200,r.text);return c,{'X-CSRF-Token':r.json()['csrf']}
    def test_windows(self):
        s,w=windows(TEXT);self.assertGreater(len(w),2);self.assertEqual(set(i for a,b,_ in w for i in range(a,b)),set(range(len(s))))
        self.assertEqual(analyze_windows(TEXT)['status'],'NOT_CONFIGURED'); self.assertEqual(analyze_windows('Too short.')['status'],'INSUFFICIENT')
    def test_private_roles_and_csrf(self):
        self.assertEqual(TestClient(app).post('/api/private-ai-scan',data={'text':TEXT}).status_code,401)
        for role in ('client','bidder'):
            c,h=self.client(role); self.assertEqual(c.post('/api/private-ai-scan',headers=h,data={'text':TEXT}).status_code,403)
        c,h=self.client('writer');self.assertEqual(c.post('/api/private-ai-scan',data={'text':TEXT}).status_code,403)
    def test_text_and_upload(self):
        for role in ('writer','account_owner','admin','editor'):
            c,h=self.client(role)
            for kwargs in ({'data':{'text':TEXT}},{'files':{'file':('test.txt',TEXT.encode(),'text/plain')}}):
                r=c.post('/api/private-ai-scan',headers=h,**kwargs);self.assertEqual(r.status_code,200,r.text[:1000]);data=r.json();self.assertEqual(data['report']['window_analysis']['status'],'NOT_CONFIGURED');self.assertTrue(base64.b64decode(data['pdf_base64']).startswith(b'%PDF-'));self.assertEqual(r.headers['cache-control'],'private, no-store')
        self.assertEqual(c.post('/api/private-ai-scan',headers=h,data={'text':TEXT},files={'file':('test.txt',b'x')}).status_code,400)
        self.assertEqual(c.post('/api/private-ai-scan',headers=h,files={'file':('test.exe',b'x')}).status_code,400)
        with db() as con:
            self.assertEqual(con.execute('select count(*) from local_ai_reviews').fetchone()[0],0)
            self.assertEqual(con.execute('select count(*) from notifications').fetchone()[0],0)
    def test_contextual_model_pdf(self):
        p=ROOT/'fixture.json';fake_model(p);os.environ['AWH_WINDOW_CLASSIFIER_PATH']=str(p)
        try:
            c,h=self.client('writer');r=c.post('/api/private-ai-scan',headers=h,data={'text':TEXT});self.assertEqual(r.status_code,200,r.text[:1000]);data=r.json();w=data['report']['window_analysis'];self.assertEqual(w['status'],'READY');self.assertEqual(w['paraphrase_word_share'],100);self.assertEqual(w['generation_word_share'],0);self.assertTrue(all(x['category']=='paraphrase_review' for x in w['passages'])); pdf=base64.b64decode(data['pdf_base64']);self.assertTrue(pdf.startswith(b'%PDF-'))
            from pypdf import PdfReader
            import io
            t=' '.join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages);self.assertIn('Private standalone scan',t);self.assertIn('Conditional paraphrase review',t)
            if os.environ.get('AWMH_TEST_PDF_PATH'):Path(os.environ['AWMH_TEST_PDF_PATH']).write_bytes(pdf)
        finally: os.environ.pop('AWH_WINDOW_CLASSIFIER_PATH',None)

if __name__=='__main__': unittest.main()
