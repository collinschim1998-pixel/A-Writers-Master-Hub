"""V9 API regression tests; only temporary databases."""
import unittest, os
from datetime import date, datetime, timezone, timedelta
from contextlib import closing
import server
from test_order_issues import TestIssues

class V9Tests(unittest.TestCase):
    setUp = TestIssues.setUp
    tearDown = TestIssues.tearDown
    def create(self,role,number,source=None,expect=201,**kwargs):
        body={'order_number':number,'received_date':date.today().isoformat(),'source_account_id':source or self.source,'quantity':3,'unit_type':'Pages','order_usd':10,**kwargs}
        r=self.clients[role].post('/api/tasks',headers=self.headers[role],json=body)
        self.assertEqual(r.status_code,expect,r.text);return r.json()
    def test_order_roles_and_commission(self):
        for role in ('editor','writer','otherowner','otherbidder'):
            # Unlinked bidder retains legacy access; explicitly link other bidder first.
            if role=='otherbidder':
                with closing(server.db()) as con,con:con.execute('UPDATE users SET owner_user_id=? WHERE id=?',(self.ids['otherowner'],self.ids['otherbidder']))
            self.create(role,'NO-'+role,expect=403)
        for role in ('owner','admin','bidder'):
            with self.subTest(role=role):
                t=self.create(role,'NEW-'+role,bidder_id=self.ids['bidder'])
                tid=t['id'];direct=role!='bidder'
                with closing(server.db()) as con:
                    row=con.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone()
                    self.assertEqual(row['commission_pct'],0 if direct else 10)
                    self.assertEqual(row['bidder_id'],None if direct else self.ids['bidder'])
                    self.assertEqual(server.task_dict(row,'admin',con)['bidder_commission_kes'],0 if direct else 123)
                manager='owner' if role=='owner' else 'admin'
                c=self.clients[manager];h=self.headers[manager]
                r=c.post(f'/api/tasks/{tid}/prepare',headers=h,json={'title':'Test order title','service':'Proofreading & Editing','instructions':'Instructions for the writer.','deadline':self.deadline});self.assertEqual(r.status_code,200,r.text)
                body={'writer_id':self.ids['writer'],'bidder_id':self.ids['bidder'],'quantity':3,'cpp_kes':200,'order_usd':10,'unit_type':'Pages'}
                if direct:
                    r=c.post(f'/api/tasks/{tid}/assign',headers=h,json=body);self.assertEqual(r.status_code,403,r.text)
                    body['bidder_id']=None
                r=c.post(f'/api/tasks/{tid}/assign',headers=h,json=body);self.assertEqual(r.status_code,200,r.text)
                with closing(server.db()) as con:
                    row=con.execute('SELECT * FROM tasks WHERE id=?',(tid,)).fetchone();d=server.task_dict(row,'admin',con)
                    self.assertEqual(d['bidder_commission_kes'],0 if direct else 123);self.assertEqual(d['writer_pay_kes'],600)
        server.initialize()
        with closing(server.db()) as con:
            self.assertEqual(con.execute("SELECT commission_pct FROM tasks WHERE order_number='NEW-owner'").fetchone()[0],0)
        self.assertEqual(self.clients['owner'].get('/api/settings').status_code,200)
    def test_scan_no_pdf(self):
        for role in ('writer','owner','admin','editor'):
            c=self.clients[role];h=self.headers[role]
            for kwargs in ({'data':{'text':'Short sample.'}},{'files':{'file':('test.txt',b'Short sample.','text/plain')}}):
                r=c.post('/api/private-ai-scan',headers=h,**kwargs)
                self.assertEqual(r.status_code,200,r.text);self.assertNotIn('pdf_base64',r.json());self.assertIn('report',r.json());self.assertEqual(r.json()['report']['status'],'INSUFFICIENT')
        self.assertEqual(self.clients['bidder'].post('/api/private-ai-scan',headers=self.headers['bidder'],data={'text':'Short.'}).status_code,403)
        self.assertEqual(self.clients['writer'].get(f'/api/tasks/{self.task}/local-ai-report-pdf/1').status_code,404)
        self.assertEqual(self.clients['admin'].get('/api/reports/income.pdf').status_code,200)
if __name__=='__main__':unittest.main()
