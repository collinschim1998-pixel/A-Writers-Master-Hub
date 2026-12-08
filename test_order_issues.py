"""Isolated V8 API tests: no live data or secrets."""
import os,tempfile,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from contextlib import closing
from fastapi.testclient import TestClient
import server

class TestIssues(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old=server.DATABASE; self.oldcookie=os.environ.get('AWH_SECURE_COOKIES')
        server.DATABASE=Path(self.tmp.name)/'test.sqlite'; os.environ['AWH_SECURE_COOKIES']='0';server.initialize()
        self.ids={};self.clients={};self.headers={}
        with closing(server.db()) as con,con:
            for name,role in [('owner','account_owner'),('otherowner','account_owner'),('writer','writer'),('otherwriter','writer'),('bidder','bidder'),('otherbidder','bidder'),('admin','admin'),('editor','editor')]:
                self.ids[name]=server.create_user(con,name,name+'@example.test','TestPassword123!',role)
            con.execute('UPDATE users SET owner_user_id=? WHERE id IN (?,?)',(self.ids['owner'],self.ids['writer'],self.ids['bidder']))
            stamp=server.timestamp();self.source=con.execute('INSERT INTO source_accounts(label,owner_user_id,created_at) VALUES(?,?,?)',('source',self.ids['owner'],stamp)).lastrowid
            self.deadline=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(timespec='seconds')
            self.task=con.execute('''INSERT INTO tasks(title,service,instructions,deadline,priority,created_by,writer_id,bidder_id,status,created_at,updated_at,order_number,quantity,cpp_kes,order_usd,usd_kes_rate,commission_pct,source_account_id,prepared_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',('Test order','Proofreading','Original instructions',self.deadline,'Normal',self.ids['bidder'],self.ids['writer'],self.ids['bidder'],'In Progress',stamp,stamp,'TEST-8',3,200,10,123,10,self.source,stamp)).lastrowid
        for k in self.ids:
            c=TestClient(server.app);r=c.post('/api/login',json={'email':k+'@example.test','password':'TestPassword123!'});self.assertEqual(r.status_code,200,r.text);self.clients[k]=c;self.headers[k]={'X-CSRF-Token':r.json()['csrf']}
    def tearDown(self):
        server.DATABASE=self.old;self.tmp.cleanup()
        if self.oldcookie is None:os.environ.pop('AWH_SECURE_COOKIES',None)
        else:os.environ['AWH_SECURE_COOKIES']=self.oldcookie
    def post(self,k,path,body,code=200):
        r=self.clients[k].post(f'/api/tasks/{self.task}'+path,json=body,headers=self.headers[k]);self.assertEqual(r.status_code,code,r.text);return r.json()
    def row(self):
        with closing(server.db()) as con:return dict(con.execute('SELECT * FROM tasks WHERE id=?',(self.task,)).fetchone())
    def report(self,kind):return self.post('writer','/issues',{'kind':kind,'reason':'Please clarify the missing required source.' if kind=='clarification' else 'Client requests additional pages.','extra_units':2 if kind=='underbid' else None},201)['id']
    def test_underbid(self):
        i=self.report('underbid')
        self.post('otherwriter','/issues',{'kind':'underbid','reason':'More work requested','extra_units':2},404)
        self.post('writer','/issues',{'kind':'underbid','reason':'More work requested','extra_units':2},409)
        with closing(server.db()) as con:
            recipients={x['user_id'] for x in con.execute("SELECT * FROM notifications WHERE text LIKE '%reported an underbid%'")};self.assertEqual(recipients,{self.ids['owner'],self.ids['bidder']})
        body={'decision':'approve','note':'Client confirmed additional work','extra_units':2,'extra_usd':4,'client_agreed':True}
        self.post('otherowner',f'/issues/{i}/resolve',body,404)
        self.post('editor',f'/issues/{i}/resolve',body,403)
        self.post('owner',f'/issues/{i}/resolve',{**body,'client_agreed':False},400)
        self.post('owner',f'/issues/{i}/resolve',body)
        self.post('owner',f'/issues/{i}/resolve',body,404)
        self.assertEqual(self.row()['quantity'],5);self.assertEqual(self.row()['order_usd'],14)
        t=self.clients['writer'].get('/api/tasks').json()[0];self.assertEqual(t['writer_pay_kes'],1000);self.assertNotIn('order_usd',t);self.assertEqual(t['open_issues'],[])
        self.post('owner','/issues/0/resolve',{**body,'extra_units':1,'extra_usd':0});self.assertEqual(self.row()['quantity'],6)
        server.initialize();self.assertEqual(self.row()['quantity'],6)
    def test_pause_resume(self):
        i=self.report('clarification');self.assertEqual(self.row()['status'],'Needs Clarification')
        self.assertEqual(server.send_deadline_warnings(),0)
        self.post('writer','/status',{'status':'In Review','note':'Finished work'},409)
        self.post('owner','/status',{'status':'Revision Requested','note':'Revision requested'},409)
        self.post('writer',f'/issues/{i}/resolve',{'decision':'resume','note':'Client supplied information'},403)
        self.post('owner',f'/issues/{i}/resolve',{'decision':'resume','note':'Client supplied information'})
        t=self.row();self.assertEqual(t['status'],'In Progress');self.assertIn('Client supplied information',t['instructions']);self.assertIsNone(t['deadline_alert_sent_at']);self.assertLess(abs((server._deadline_dt(t['deadline'])-datetime.now(timezone.utc)).total_seconds()-3600),10)
        self.assertEqual(server.send_deadline_warnings(),1)
        self.assertEqual(server.send_deadline_warnings(),0)
    def test_paid_and_declined(self):
        i=self.report('underbid');self.post('owner',f'/issues/{i}/resolve',{'decision':'reject','note':'Client declined extra units'});self.assertEqual(self.row()['quantity'],3)
        with closing(server.db()) as con,con:con.execute('UPDATE tasks SET writer_paid_at=? WHERE id=?',(server.timestamp(),self.task))
        self.post('owner','/issues/0/resolve',{'decision':'approve','note':'Client confirmed additional work','extra_units':1,'client_agreed':True},409)
        self.assertEqual(self.row()['quantity'],3)
        with closing(server.db()) as con:self.assertEqual(con.execute('SELECT count(*) FROM order_issues').fetchone()[0],1)
if __name__=='__main__':unittest.main()
