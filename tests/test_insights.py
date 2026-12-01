import unittest
from datetime import timedelta
from app import create_app
from auth import User
from extensions import db
import clinic as c
class ReportsTest(unittest.TestCase):
    def setUp(self):
        self.app=create_app({'TESTING':True});self.ctx=self.app.app_context();self.ctx.push()
        db.create_all();c.seed_demo();self.user=User(username='recepcion',role='recepcion',password_hash='no-login');db.session.add(self.user);db.session.commit();self.client=self.app.test_client()
    def tearDown(self):db.session.remove();db.engine.dispose();self.ctx.pop()
    def test_aggregates_permissions_timezone_and_csv(self):
        for path in ('/informes','/informes/diario.csv'):self.assertEqual(self.client.get(path).status_code,302)
        with self.client.session_transaction() as s:s.update(uid=self.user.id,rev=self.user.revision)
        p=c._patient('sim:573100001111','Prueba privada');s=c.active_services()[0];pro=c.professionals(s.id)[0]
        from insights import bounds
        d=c.local_today()
        for i,(ts,status) in enumerate(((bounds(d)-timedelta(minutes=1),'confirmed'),(bounds(d)+timedelta(hours=1),'cancelled'))):
            db.session.add(c.Appointment(code=f'PRUEBA-{i}',patient_id=p.id,service_id=s.id,professional_id=pro.id,start_at=ts,end_at=ts+timedelta(minutes=s.duration),status=status))
        db.session.commit()
        result=self.client.get('/informes/diario.csv?dias=7')
        self.assertEqual(result.status_code,200); body=result.get_data(as_text=True)
        self.assertIn(f'{d.isoformat()};0;1;1',body);self.assertIn(f'{(d-timedelta(days=1)).isoformat()};1;0;1',body);self.assertNotIn('Prueba privada',body)
        self.assertEqual(self.client.get('/informes?dias=0').status_code,400);self.assertEqual(self.client.get('/informes').status_code,200)
