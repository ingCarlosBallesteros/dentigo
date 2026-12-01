"""Recorridos HTTP del consultorio: permisos, edición, aislamiento y escalamiento."""
import unittest
from uuid import uuid4
from app import create_app
from auth import User
from extensions import db
import clinic as c

class Panel(unittest.TestCase):
    def setUp(self):
        self.app=create_app({"TESTING":True})
        self.ctx=self.app.app_context();self.ctx.push()
        db.create_all();c.seed_demo()
        self.admin=User(username="demo-admin",role="admin",password_hash="test-only",enabled=True)
        self.reception=User(username="demo-recepcion",role="recepcion",password_hash="test-only",enabled=True)
        db.session.add_all([self.admin,self.reception]);db.session.commit()
        self.client=self.app.test_client();self.login(self.admin)
    def tearDown(self):
        db.session.remove();db.engine.dispose();self.ctx.pop()
    def login(self,u):
        with self.client.session_transaction() as s:
            s.clear();s.update(uid=u.id,rev=u.revision)
    def test_all_admin_views_render(self):
        urls=["/","/agenda","/contactos","/atencion","/auditoria","/recordatorios","/simulador"]+["/catalogo/"+k for k in ["settings","service","plan","faq","professional","schedule","block"]]+["/configurar/"+k+"/nuevo" for k in ["service","plan","faq","professional","schedule","block"]]
        for path in urls:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path,follow_redirects=True).status_code,200)
    def test_reception_cannot_reconfigure(self):
        self.login(self.reception)
        for path in ["/configurar/settings/1","/auditoria","/catalogo/professional","/configurar/service/nuevo"]:
            self.assertEqual(self.client.get(path).status_code,403)
        self.assertEqual(self.client.post("/configurar/service/nuevo",data={"name":"Fake"}).status_code,403)
        self.assertEqual(self.client.get("/agenda").status_code,200)
    def test_service_configuration_reject_invalid_and_audit_success(self):
        vals={"name":"Revisión de prueba","description":"Administrativo","active":"1","duration":"-5"}
        url="/configurar/service/nuevo"
        self.client.post(url,data=vals)
        self.assertIsNone(c.Service.query.filter_by(name=vals['name']).first())
        vals['duration']='30'
        self.assertEqual(self.client.post(url,data=vals,follow_redirects=True).status_code,200)
        self.assertIsNotNone(c.Service.query.filter_by(name=vals['name']).one())
        self.assertGreater(c.Audit.query.count(),0)
    def test_agenda_filters_exclude_other_days(self):
        svc=c.active_services()[0];d=c.local_today()
        from datetime import timedelta
        for i in range(1,9):
            slots=c.availability(svc.id,d+timedelta(days=i))
            if slots:break
        slot=slots[0];a=c.book('sim:573000000000','Contacto Único',svc.id,slot['professional_id'],slot['start']);db.session.commit()
        self.assertIn(a.code,self.client.get('/agenda',query_string={'fecha':slot['start'][:10]}).get_data(as_text=True))
        self.assertNotIn(a.code,self.client.get('/agenda',query_string={'fecha':slot['start'][:10],'estado':'cancelled'}).get_data(as_text=True))
    def test_case_reply_only_for_active_ticket_and_same_demo_identity(self):
        result=self.client.post('/simulador/mensaje',json={'text':'hola','id':str(uuid4()),'phone':'573000000001','channel':'whatsapp'})
        self.assertEqual(result.status_code,200)
        with self.client.session_transaction() as s:num=s['demo_number']
        for msg in ('asesor','sí'):
            self.client.post('/simulador/mensaje',json={'text':msg,'id':str(uuid4())})
        t=c.current_ticket('sim:'+num);self.assertIsNotNone(t)
        self.client.post(f'/atencion/{t.id}/estado',data={'status':'active'})
        paused=self.client.post('/simulador/mensaje',json={'text':'Consulta de recepción de prueba','id':str(uuid4())})
        self.assertEqual(paused.json['reply'],'')
        self.client.post(f'/atencion/{t.id}/responder',data={'message':'¿Confirmas el horario?'})
        html=self.client.get(f'/atencion/{t.id}').get_data(as_text=True)
        self.assertIn('Consulta de recepción de prueba',html)
        self.assertIn('¿Confirmas el horario?',html)
        self.assertEqual(self.client.get('/simulador/respuestas').json['messages'][0]['text'],'¿Confirmas el horario?')
        self.client.post(f'/atencion/{t.id}/estado',data={'status':'resolved'})
        self.assertIsNone(c.current_ticket('sim:'+num))
        self.login(self.reception);self.client.get('/simulador')
        self.assertEqual(self.client.get('/simulador/respuestas').json['messages'],[])

    def test_team_reception_forbidden_and_admin_cannot_lock_self(self):
        self.assertEqual(self.client.get('/equipo').status_code,200)
        self.assertEqual(self.client.get('/equipo/nuevo').status_code,200)
        self.client.post(f'/equipo/{self.admin.id}',data={'role':'recepcion'})
        db.session.refresh(self.admin)
        self.assertTrue(self.admin.enabled);self.assertEqual(self.admin.role,'admin')
        self.login(self.reception)
        self.assertEqual(self.client.get('/equipo').status_code,403)
        self.assertEqual(self.client.post('/equipo/nuevo',data={}).status_code,403)
    def test_team_create_reset_disable_and_revoke_sessions(self):
        from werkzeug.security import check_password_hash
        password='Nueva cuenta de prueba'
        path='/equipo/nuevo'
        values={'username':'operador','role':'recepcion','enabled':'1','password':password,'confirm_password':password}
        self.assertEqual(self.client.post(path,data=values).status_code,302)
        u=User.query.filter_by(username='operador').one()
        self.assertTrue(check_password_hash(u.password_hash,password))
        path=f'/equipo/{u.id}'
        other=self.app.test_client()
        with other.session_transaction() as sess:sess.update(uid=u.id,rev=u.revision)
        self.assertEqual(other.get('/mi-cuenta').status_code,200)
        values.update(password=password+' 2',confirm_password=password+' 2')
        self.client.post(path,data=values);self.assertEqual(other.get('/mi-cuenta').status_code,302)
        self.client.post(path,data={'role':'recepcion'})
        self.assertFalse(u.enabled)
        self.assertGreaterEqual(c.Audit.query.filter(c.Audit.action.like('staff.%')).count(),3)
        self.assertEqual(other.post('/login',data={'username':'operador','password':password+' 2'}).status_code,401)
    def test_change_own_password_requires_old_password(self):
        from werkzeug.security import check_password_hash
        old='Anterior contraseña larga';new='Segunda contraseña extensa'
        self.reception.set_password(old);db.session.commit();self.login(self.reception)
        path='/mi-cuenta'
        vals={'current_password':'Incorrecta','password':new,'confirm_password':new}
        self.assertEqual(self.client.post(path,data=vals).status_code,200)
        self.assertTrue(check_password_hash(self.reception.password_hash,old))
        vals['current_password']=old
        self.assertEqual(self.client.post(path,data=vals).status_code,302)
        self.assertEqual(self.client.get(path).status_code,200)
        self.assertTrue(check_password_hash(self.reception.password_hash,new))
