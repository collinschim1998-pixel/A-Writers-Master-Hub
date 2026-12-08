"""Deterministic date/ledger tests on temporary databases only."""
import os,tempfile,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from contextlib import closing
import payout_cycle as pc

class CycleTests(unittest.TestCase):
    def test_calendar(self):
        first=pc.ANCHOR
        self.assertEqual(first.strftime('%A'),'Friday')
        self.assertIsNone(pc.current_cycle(first-timedelta(seconds=1)))
        self.assertEqual(pc.next_cycle(first).date().isoformat(),'2027-01-01')
        self.assertEqual(pc.next_cycle(first+timedelta(days=14)).date().isoformat(),'2027-01-15')
        def task(paid,release,finished,status='Finished'):
            return dict(status=status,client_paid_at=paid.isoformat(),hold_release_at=release.isoformat(),last_finished_at=finished.isoformat())
        t=task(first-pc.INTERVAL,first,first-pc.INTERVAL)
        self.assertEqual(pc.eligible_cycle(t),first)
        t=task(first-pc.INTERVAL+timedelta(seconds=1),first+timedelta(seconds=1),first-pc.INTERVAL+timedelta(seconds=1))
        self.assertEqual(pc.eligible_cycle(t),first+pc.INTERVAL)
        t['status']='In Review';self.assertIsNone(pc.eligible_cycle(t))
        t=task(first-pc.INTERVAL,first,first+timedelta(seconds=1))
        self.assertEqual(pc.eligible_cycle(t),first+pc.INTERVAL)
        t['hold_release_at']=None;self.assertIsNone(pc.eligible_cycle(t))
    def test_scheduler(self):
        # Imported test server may already exist; temporarily use a separate database.
        with tempfile.TemporaryDirectory() as root:
            os.environ.setdefault('AWH_DB',str(Path(root)/'first.sqlite'))
            import server
            previous=server.DATABASE; old=os.environ.get('AWH_AUTO_MARK_PAID')
            try:
                server.DATABASE=Path(root)/'cycle.sqlite';server.initialize()
                first=pc.ANCHOR;stamp=(first-pc.INTERVAL).isoformat(); release=first.isoformat()
                with closing(server.db()) as con,con:
                    for role in ('admin','writer','bidder','editor','account_owner'):
                        server.create_user(con,role,role+'@example.test','TestingPass123!',role)
                    users={x['role']:x['id'] for x in con.execute('SELECT * FROM users')}
                    def task(n,status='Finished',paid=stamp,hold=release,finished=stamp,already=None):
                        return con.execute('''INSERT INTO tasks(title,service,instructions,deadline,priority,created_by,writer_id,bidder_id,status,created_at,updated_at,order_number,client_paid_at,hold_release_at,last_finished_at,quantity,cpp_kes,order_usd,usd_kes_rate,commission_pct,writer_paid_at,writer_paid_amount_kes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(n,'Proofreading','test',stamp,'Normal',users['bidder'],users['writer'],users['bidder'],status,stamp,stamp,n,paid,hold,finished,2,200,10,123,10,already,321 if already else None)).lastrowid
                    good=task('GOOD'); late=task('LATE',paid=(first-pc.INTERVAL+timedelta(seconds=1)).isoformat(),hold=(first+timedelta(seconds=1)).isoformat()); unfinished=task('UNFIN','In Review'); cancel=task('CANCEL','Cancelled'); already=task('ALREADY',already=stamp); nohold=task('NOHOLD',hold=None); reopened=task('REOPENED',finished=(first+timedelta(seconds=1)).isoformat())
                    con.execute("INSERT INTO fines(recipient_id,order_id,amount_kes,reason,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",(users['writer'],good,100,'Documented fine',users['admin'],stamp,stamp))
                    con.execute('INSERT INTO staff_income(recipient_id,order_id,amount_kes,description,created_at,created_by) VALUES(?,?,?,?,?,?)',(users['editor'],good,75,'Editing',stamp,users['admin']))
                    con.execute('INSERT INTO staff_income(recipient_id,order_id,amount_kes,description,created_at,created_by) VALUES(?,?,?,?,?,?)',(users['account_owner'],None,99,'Unlinked',stamp,users['admin']))
                os.environ['AWH_AUTO_MARK_PAID']='0';self.assertEqual(server.run_scheduled_payouts(first),0)
                os.environ['AWH_AUTO_MARK_PAID']='1';self.assertEqual(server.run_scheduled_payouts(first-timedelta(seconds=1)),0)
                self.assertEqual(server.run_scheduled_payouts(first),4);self.assertEqual(server.run_scheduled_payouts(first),0)
                with closing(server.db()) as con,con:
                    t={x['order_number']:x for x in con.execute('SELECT * FROM tasks')}
                    self.assertEqual(t['GOOD']['writer_paid_amount_kes'],300);self.assertEqual(t['GOOD']['bidder_paid_amount_kes'],123);self.assertEqual(t['ALREADY']['writer_paid_amount_kes'],321)
                    for n in ('LATE','UNFIN','CANCEL','NOHOLD','REOPENED'):self.assertIsNone(t[n]['writer_paid_at']);self.assertIsNone(t[n]['bidder_paid_at'])
                    self.assertEqual(con.execute('SELECT COUNT(*) FROM scheduled_payouts').fetchone()[0],4)
                    self.assertIsNone(con.execute('SELECT paid_at FROM staff_income WHERE order_id IS NULL').fetchone()[0])
                    con.execute("UPDATE tasks SET writer_paid_at=NULL,writer_paid_method='manual_hold' WHERE id=?",(good,))
                self.assertEqual(server.run_scheduled_payouts(first+timedelta(days=14,hours=3)),4)
                self.assertEqual(server.run_scheduled_payouts(first+timedelta(days=15)),0)
                with closing(server.db()) as con:
                    self.assertIsNone(con.execute('SELECT writer_paid_at FROM tasks WHERE id=?',(good,)).fetchone()[0]);self.assertEqual(con.execute('SELECT COUNT(*) FROM scheduled_payouts').fetchone()[0],8)
                server.initialize() # Re-run additive migration without loss.
                with closing(server.db()) as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],7)
            finally:
                server.DATABASE=previous
                if old is None:os.environ.pop('AWH_AUTO_MARK_PAID',None)
                else:os.environ['AWH_AUTO_MARK_PAID']=old
if __name__=='__main__':unittest.main()
