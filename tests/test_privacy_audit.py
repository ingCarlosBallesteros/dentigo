"""Evidencia reproducible RNF-05 y RNF-11 en un backend de pruebas aislado."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import io
import json
import logging
import unittest
from uuid import uuid4

from app import create_app
from extensions import db
from privacy import fingerprint, open_text
import clinic as c
from conversation import ChatState, InboundEvent, Outbox


class PrivacyAndAuditTests(unittest.TestCase):
    def setUp(self):
        self.secret=uuid4().hex
        self.app=create_app({'TESTING':True,'BOOKING_VERIFICATION_MODE':'simulation','WA_ENABLED':'1','WA_APP_SECRET':self.secret,'WA_PHONE_NUMBER_ID':'98765432'})
        self.ctx=self.app.app_context();self.ctx.push()
        db.create_all();c.seed_demo();db.session.commit()
        self.day=c.local_today()+timedelta(days=4)
        while self.day.weekday()>4:self.day+=timedelta(days=1)
    def tearDown(self):
        db.session.remove();db.drop_all();db.engine.dispose();self.ctx.pop()

    def test_rnf11_reconcilia_40_cambios_con_sus_eventos(self):
        pro=c.professionals()[0];svc=pro.services[0];slots=c.availability(svc.id,self.day,pro.id)
        start=datetime.now(timezone.utc).replace(tzinfo=None)
        expected=[]
        for i in range(10):
            phone='sim:'+str(573002500000+i); actor='staff:recepcion-'+str(i)
            a=c.book(phone,'Persona ficticia',svc.id,pro.id,slots[0]['start'])
            c.reschedule(phone,a.code,pro.id,slots[-1]['start'])
            c.cancel(phone,a.code)
            c.configure('settings',dict(address='Dirección ficticia '+str(i)),actor,1)
            db.session.commit()
            expected.extend([(action,fingerprint(phone),a.code) for action in
                             ('appointment.create','appointment.reschedule','appointment.cancel')])
            expected.append(('config.settings.update',fingerprint(actor),'settings:1'))
        events=c.Audit.query.filter(c.Audit.action!='setup.demo').order_by(c.Audit.id).all()
        self.assertEqual(len(events),40)
        self.assertCountEqual([(e.action,e.actor_hash,e.resource) for e in events],expected)
        end=datetime.now(timezone.utc).replace(tzinfo=None)
        for event in events:
            self.assertLessEqual(start,event.at);self.assertLessEqual(event.at,end)
            self.assertEqual(event.result,'ok')
            self.assertRegex(event.actor_hash,'^[0-9a-f]{64}$')
        self.assertEqual(c.Appointment.query.filter_by(status='cancelled').count(),10)

    def test_rnf05_webhooks_no_exponen_identificadores_en_logs(self):
        """Diez conversaciones de doce mensajes incluyen contacto, asunto clínico, teléfono y firma."""
        logger=logging.getLogger()
        output=io.StringIO()
        capture=logging.StreamHandler(output)
        logger.addHandler(capture)
        # Captura las mismas categorías de logging del proceso Flask/ORM/integración.
        # No habilitamos echo ni debug (no se usan en la aplicación entregada).
        client=self.app.test_client()
        sensitive=[self.secret]
        signatures=[]
        try:
            for i in range(10):
                phone=str(573005100000+i)
                name='Nombre Privado '+chr(65+i)
                clinical='Dato clínico ficticio reservado número '+str(i)
                email = f"persona.{i}@example.org"
                mobile = str(3004112200+i)
                sensitive.extend([phone,name,clinical,email,mobile])
                for raw in ['AGENDAR','1','1',self.day.isoformat(),'1',name,email,mobile,'NO',clinical,'HUMANO','SÍ']:
                    payload={'object':'whatsapp_business_account','entry':[{'changes':[{'field':'messages','value':{
                        'metadata':{'phone_number_id':'98765432'},
                        'messages':[{'id':'prueba-'+uuid4().hex,'type':'text','from':phone,'text':{'body':raw}}]}}]}]}
                    body=json.dumps(payload,ensure_ascii=False).encode()
                    sig='sha256='+hmac.new(self.secret.encode(),body,hashlib.sha256).hexdigest()
                    signatures.append(sig)
                    resp=client.post('/webhooks/whatsapp',data=body,content_type='application/json',
                                     headers={'X-Hub-Signature-256':sig})
                    self.assertEqual(resp.status_code,200)
        finally:
            logger.removeHandler(capture)
        # Evidencia positiva: hubo 120 eventos, 120 respuestas y 10 derivaciones,
        # no una captura vacía consecuencia de no haber ejecutado solicitudes.
        self.assertEqual(InboundEvent.query.count(),120)
        self.assertEqual(Outbox.query.count(),120)
        self.assertEqual(c.Ticket.query.count(),10)
        self.assertEqual(c.Audit.query.filter_by(action='ticket.open').count(),10)
        replies=InboundEvent.query.all()
        self.assertEqual(sum('Código de correo electrónico: 123456.' in open_text(e.reply) for e in replies),10)
        self.assertNotIn('Traceback',output.getvalue())
        audit_dump='\n'.join(f'{e.at} {e.actor_hash} {e.action} {e.resource} {e.result}' for e in c.Audit.query)
        persisted='\n'.join([e.reply or '' for e in replies]+[e.owner for e in replies]
             +[o.content_cipher+' '+o.phone_cipher for o in Outbox.query]
             +[state.draft or '' for state in ChatState.query]
             +[p.phone_cipher+' '+(p.name_cipher or '')+' '+p.phone_hash for p in c.Patient.query])
        checked=output.getvalue()+'\n'+audit_dump+'\n'+persisted
        for token in sensitive+signatures:self.assertNotIn(token,checked)
