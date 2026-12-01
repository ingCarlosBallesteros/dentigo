import unittest
from datetime import timedelta
from app import create_app
from extensions import db
import clinic as c
from portal import PortalSpace

class PrivateCalendar(unittest.TestCase):
    def test_file_is_private_escaped_and_timezone_independent(self):
        app=create_app({"TESTING":True})
        with app.app_context():
            db.create_all();c.seed_demo()
            browser, stranger = app.test_client(), app.test_client()
            browser.post('/pacientes/iniciar')
            space=PortalSpace.query.one()
            p=c._patient(space.identity,"Nombre privado"); svc=c.active_services()[0]; pro=c.professionals(svc.id)[0]
            start=c.utcnow().replace(microsecond=0)+timedelta(days=7)
            a=c.Appointment(code="ABCD12",patient_id=p.id,service_id=svc.id,professional_id=pro.id,start_at=start,end_at=start+timedelta(minutes=45),status="confirmed")
            c.settings().address="Bogotá, Calle 1; piso 2\r\n"+"á"*95
            db.session.add(a);db.session.commit()
            path='/pacientes/citas/ABCD12/calendario.ics'
            self.assertEqual(stranger.get(path).status_code,404)
            stranger.post('/pacientes/iniciar')
            self.assertEqual(stranger.get(path).status_code,404)
            response=browser.get(path);self.assertEqual(response.status_code,200)
            self.assertEqual(response.mimetype,'text/calendar')
            lines=response.data.split(b'\r\n');self.assertTrue(all(len(line)<=75 for line in lines))
            text=response.data.decode().replace('\r\n ','')
            self.assertIn('DTSTART:'+start.strftime('%Y%m%dT%H%M%SZ'),text)
            self.assertIn(r'Bogotá\, Calle 1\; piso 2\n',text);self.assertNotIn("Nombre privado",text)
            a.status='cancelled';db.session.commit()
            self.assertEqual(browser.get(path).status_code,404)
            db.session.remove(); db.engine.dispose()
