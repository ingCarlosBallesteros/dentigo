"""Contratos funcionales del canal; todo envío HTTP es simulado."""
import hashlib
import hmac
import json
import os
import re
import unittest
from datetime import timedelta
from unittest.mock import Mock, patch
from uuid import uuid4

import requests

import clinic as c
from app import create_app
from appointment_email import AppointmentEmail
from conversation import InboundEvent, Outbox, process_message, utc
from extensions import db
from whatsapp import work_once, queue_staff_reply, demo_replies


class BotTests(unittest.TestCase):
    phone='573000000001'
    def setUp(self):
        opts={}
        if os.getenv('DENTIGO_BOT_TEST_URL'):
            from sqlalchemy.engine import make_url
            u=make_url(os.environ['DENTIGO_BOT_TEST_URL'])
            if u.get_backend_name()!='mysql' or not re.fullmatch(r'dentigo_bt_[a-f0-9]{16}',u.database or ''):
                raise RuntimeError('Las pruebas requieren un esquema temporal dedicado.')
            opts['SQLALCHEMY_DATABASE_URI']=u
        self.app=create_app(dict(**opts,TESTING=True,BOOKING_VERIFICATION_MODE='simulation',WA_ENABLED='1',WA_GRAPH_VERSION='v23.0',WA_APP_SECRET='secret-for-test',
                  WA_VERIFY_TOKEN='verify-for-test',WA_ACCESS_TOKEN='not-a-live-access-token',WA_PHONE_NUMBER_ID='9001',
                  WA_REMINDER_TEMPLATE='recordatorio_cita',WA_TEMPLATE_LANG='es_CO'))
        self.ctx=self.app.app_context();self.ctx.push()
        from sqlalchemy import inspect
        if inspect(db.engine).get_table_names():raise RuntimeError('Esquema de pruebas no vacío.')
        db.create_all();c.seed_demo();db.session.commit()
        day=c.local_today()+timedelta(days=4)
        self.day=day+timedelta(days=(7-day.weekday())%7)
        self.client=self.app.test_client()

    def tearDown(self):
        db.session.remove();db.drop_all();db.engine.dispose();self.ctx.pop()

    def say(self,text,key=None,phone=None,channel='demo'):
        return process_message(phone or self.phone,text,key or uuid4().hex,channel)

    def pending_book(self):
        for cmd in ('agendar','1','1',self.day.isoformat(),'1','Paciente Demo','paciente@example.org','3112223344'):
            last=self.say(cmd)
        self.assertIn('123456',last)
        return last

    def booked(self):
        self.pending_book();self.assertIn('Cita registrada',self.say('123456'))
        return c.own_appointments('sim:'+self.phone)[0]

    def test_01_services_inactive_and_price_policy(self):
        s=c.active_services()[0];s.publish_price=False;s.price=123456
        hidden=c.Service(name='Item oculto',active=False)
        db.session.add(hidden);db.session.commit()
        self.assertNotIn(hidden.name,self.say('servicios'))
        msg=self.say('1');self.assertIn(s.name,msg);self.assertNotIn('123.456',msg)
        self.assertIn('Tarifa: No publicado',msg)

    def test_02_plans_only_valid_and_no_purchase(self):
        db.session.add(c.Plan(name='Vencido',valid_to=c.local_today()-timedelta(days=1)))
        db.session.commit()
        self.assertNotIn('Vencido',self.say('planes'))
        self.assertIn('Condiciones:',self.say('1'))
        self.assertIn('Planes vigentes',self.say('contratar'))

    def test_03_faq_and_unsupported(self):
        f=c.active_faqs()[0]
        self.assertIn(c.settings().address,self.say('ubicación'))
        self.assertIn(f.answer,self.say('1'))
        self.assertIn('HUMANO',self.say('¿Qué medicamento tomo?'))

    def test_04_availability_is_readonly_abandon(self):
        self.pending_book();self.say('menú')
        self.assertEqual(c.Appointment.query.count(),0)

    def test_05_replay_does_not_book_twice(self):
        self.pending_book();key=uuid4().hex;reply=self.say('123456',key)
        for _ in range(10):self.assertEqual(reply,self.say('123456',key))
        self.assertEqual(c.Appointment.query.count(),1)
        self.assertEqual(Outbox.query.count(),0)
        self.assertEqual(AppointmentEmail.query.count(),0)  # El simulador no genera correos.

    def test_web_confirmation_enqueues_email_only_after_valid_code_once(self):
        from portal import create_space
        space = create_space()
        db.session.commit()
        identity = space.identity
        def say(text, key=None):
            return self.say(text, key=key, phone=identity, channel='web')
        for cmd in ('agendar','1','1',self.day.isoformat(),'1','Paciente Web','web@example.org','3112223344'):
            say(cmd)
        self.assertEqual(AppointmentEmail.query.count(), 0)
        say('111111')
        self.assertEqual(c.Appointment.query.count(), 0)
        self.assertEqual(AppointmentEmail.query.count(), 0)
        key = uuid4().hex
        self.assertIn('Cita registrada', say('123456', key))
        for _ in range(5):
            say('123456', key)
        appointment = c.Appointment.query.one()
        delivery = AppointmentEmail.query.one()
        self.assertEqual(delivery.appointment_id, appointment.id)
        self.assertEqual(delivery.status, 'queued')
        self.assertFalse(appointment.patient.opt_in)
        self.assertEqual(c.Reminder.query.count(), 0)

    def test_rnf07_replay_30_confirmations_ten_times(self):
        """10 reservas, 10 reprogramaciones y 10 cancelaciones; cada evento se recibe 10 veces."""
        from privacy import fingerprint
        for i in range(10):
            phone=f'5730011111{i:02d}'
            def say(s,key=None):
                return self.say(s,key=key,phone=phone,channel='whatsapp')
            def replay(expected, respuesta='sí'):
                key=uuid4().hex
                replies=[say(respuesta,key) for _ in range(10)]
                self.assertEqual(len(set(replies)),1);self.assertIn(expected,replies[0])
                self.assertEqual(Outbox.query.filter_by(key=fingerprint('whatsapp:'+key)).count(),1)
            day=self.day+timedelta(days=7*i)
            say('recordatorios');say('activar')
            for cmd in ('agendar','1','1',day.isoformat(),'1','Paciente Demo',f'paciente.{i}@example.org',str(3112223344+i)):say(cmd)
            replay('Cita registrada','123456')
            a=c.own_appointments(phone)[0]
            self.assertEqual(AppointmentEmail.query.filter_by(appointment_id=a.id).count(),1)
            self.assertEqual(c.Reminder.query.filter_by(appointment_id=a.id,status='pending').count(),1)
            for cmd in ('reprogramar','1','1',(day+timedelta(days=1)).isoformat(),'1'):say(cmd)
            replay('Cita reprogramada')
            self.assertEqual(c.Reminder.query.filter_by(appointment_id=a.id,status='pending').count(),1)
            say('cancelar');say('1');replay('cancelada')
            self.assertEqual(c.Reminder.query.filter_by(appointment_id=a.id,status='pending').count(),0)
        self.assertEqual(c.Appointment.query.filter_by(status='cancelled').count(),10)
        self.assertEqual(AppointmentEmail.query.count(),10)

    def test_06_ownership_and_simulator_namespacing(self):
        a=self.booked();self.assertIn(a.code,self.say('mis citas'))
        self.assertNotIn(a.code,self.say('mis citas',phone='573000000002'))
        self.assertNotIn(a.code,self.say('mis citas',channel='whatsapp'))
        self.assertEqual(Outbox.query.count(),1)

    def test_07_cancel_requires_confirmation(self):
        a=self.booked();self.say('cancelar');self.assertIn(a.code,self.say('1'));self.say('no')
        self.assertEqual(a.status,'confirmed')
        self.say('cancelar');self.say('1');self.assertIn('cancelada',self.say('sí'))
        self.assertEqual(a.status,'cancelled')

    def test_08_move_conflict_retains_previous_slot(self):
        a=self.booked();old=a.start_at
        self.say('reprogramar');self.say('1');self.say('1')
        day=self.day+timedelta(days=1);self.say(day.isoformat())
        self.assertIn('Nuevo horario',self.say('1'))
        target=c.availability(a.service_id,day)[0]
        c.book('573000000002','Otro paciente',a.service_id,target['professional_id'],target['start']);db.session.commit()
        self.assertIn('disponible',self.say('sí'));self.assertEqual(a.start_at,old)
        self.say('reprogramar');self.say('1');self.say('1');self.say(day.isoformat());self.say('1')
        self.assertIn('reprogramada',self.say('sí'));self.assertNotEqual(a.start_at,old)

    def test_switching_operations_discards_previous_name_slot_and_booking_code(self):
        original=self.booked();old=original.start_at
        for cmd in ('reprogramar','1','1',(self.day+timedelta(days=1)).isoformat(),'1'):
            last=self.say(cmd)
        self.assertIn('Nuevo horario',last)
        self.say('AGENDAR')
        for cmd in ('1','1',(self.day+timedelta(days=2)).isoformat(),'1'):last=self.say(cmd)
        self.assertIn('nombre de contacto',last)
        self.say('Nuevo Contacto');self.say('nuevo@example.org')
        summary=self.say('3001234567')
        self.assertIn('Nuevo Contacto',summary);self.assertNotIn('Paciente Demo',summary)
        self.assertNotIn(original.code,summary)
        confirmation=self.say('123456')
        self.assertIn('Cita registrada',confirmation)
        self.assertNotIn(original.code,confirmation)
        self.assertEqual(original.start_at,old)
        self.assertEqual(c.Appointment.query.count(),2)
        self.pending_book();self.say('CANCELAR');self.say('1');self.say('no')
        self.assertEqual(c.Appointment.query.filter_by(status='confirmed').count(),2)

    def test_temporary_handoff_thread_consent_ttl_and_encryption(self):
        from conversation import HandoffMessage
        from whatsapp import ticket_thread
        self.say('humano');self.say('2');self.say('sí')
        t=c.current_ticket('sim:'+self.phone)
        self.assertEqual(t.reason,'Planes y tarifas')
        c.change_ticket(t.id,'active','staff');db.session.commit()
        self.assertEqual(self.say('Deseo cotizar este plan.'),'')
        queue_staff_reply(self.phone,'Con gusto revisamos la solicitud.','demo');db.session.commit()
        self.assertEqual([x['sender'] for x in ticket_thread(t.id)],['patient','staff'])
        msg=HandoffMessage.query.filter_by(sender='patient').one();self.assertNotIn('Deseo',msg.cipher)
        msg.at=utc()-timedelta(hours=25);db.session.commit()
        self.assertEqual([x['sender'] for x in ticket_thread(t.id)],['staff'])
        work_once();self.assertIsNone(HandoffMessage.query.filter_by(sender='patient').first())

    def test_09_reminders_and_opt_out(self):
        self.say('recordatorios');self.say('activar');a=self.booked()
        reminder=c.Reminder.query.filter_by(appointment_id=a.id,status='pending').one()
        self.say('recordatorios');self.say('desactivar')
        self.assertEqual(reminder.status,'cancelled')
        self.say('recordatorios');self.say('activar')
        r=c.Reminder.query.filter_by(appointment_id=a.id,status='pending').one()
        r.due_at=utc()-timedelta(seconds=1);db.session.commit()
        with patch('whatsapp.requests.post',side_effect=AssertionError('No debe enviarse')):work_once()
        self.assertEqual(r.status,'simulated')

    def test_10_handoff_pause_and_resume(self):
        self.say('humano');self.assertIn('registrada',self.say('sí'))
        case=c.current_ticket('sim:'+self.phone)
        c.change_ticket(case.id,'active','staff');db.session.commit()
        self.assertEqual('',self.say('menú'))
        queue_staff_reply(self.phone,'Te atiende recepción.','demo');db.session.commit()
        self.assertEqual(demo_replies(self.phone)[0]['text'],'Te atiende recepción.')
        self.assertIn('retomado',self.say('retomar'))
        self.assertEqual(case.status,'resolved')

    def post(self,**value):
        data=json.dumps({'object':'whatsapp_business_account','entry':[{'changes':[{'field':'messages','value':{
                  'metadata':{'phone_number_id':'9001'},**value}}]}]}).encode()
        sig='sha256='+hmac.new(b'secret-for-test',data,hashlib.sha256).hexdigest()
        return self.client.post('/webhooks/whatsapp',data=data,content_type='application/json',headers={'X-Hub-Signature-256':sig})

    def test_webhook_signed_idempotent_and_wrong_number(self):
        uri='/webhooks/whatsapp'
        self.assertEqual(self.client.get(uri+'?hub.mode=subscribe&hub.verify_token=verify-for-test&hub.challenge=17').text,'17')
        self.assertEqual(self.client.post(uri,json={}).status_code,403)
        msg={'from':self.phone,'id':'wamid.demo','type':'text','text':{'body':'hola'}}
        self.post(messages=[msg],metadata={'phone_number_id':'987'})
        self.assertEqual(Outbox.query.count(),0)
        for _ in range(10):self.assertEqual(self.post(messages=[msg]).status_code,200)
        self.assertEqual(Outbox.query.count(),1);self.assertEqual(InboundEvent.query.count(),1)

    def test_accepted_is_not_delivered_and_status_cannot_regress(self):
        self.say('hola',channel='whatsapp')
        with patch('whatsapp.requests.post',return_value=Mock(status_code=200,json=lambda:{'messages':[{'id':'wamid.response'}]})):
            work_once()
        row=Outbox.query.one();self.assertEqual(row.status,'accepted')
        for status in ('sent','delivered','read','delivered','failed'):
            self.post(statuses=[{'status':status,'id':'wamid.response','recipient_id':self.phone}])
        self.assertEqual(row.status,'read')

    def test_rnf05_cien_consultas_no_exponen_pii_en_logs_ni_contexto_persistido(self):
        import contextlib, io, logging
        from conversation import ChatState
        sink=io.StringIO();handler=logging.StreamHandler(sink)
        logger=logging.getLogger();logger.addHandler(handler)
        try:
            with contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
                for i in range(100):
                    phone=f'5738811100{i:02d}'
                    self.say('Consulta no publicada DATOCLINICO '+str(i),phone=phone,channel='whatsapp')
        finally:logger.removeHandler(handler)
        self.assertEqual(InboundEvent.query.count(),100)
        self.assertEqual(Outbox.query.count(),100)
        for i in range(100):
            self.assertNotIn(f'5738811100{i:02d}',sink.getvalue())
        self.assertNotIn('DATOCLINICO',sink.getvalue())
        for row in Outbox.query.all():
            self.assertNotIn('5738811100',row.phone_cipher)
            self.assertNotIn('DATOCLINICO',row.content_cipher)
        self.assertTrue(all(x.draft is None for x in ChatState.query.all()))

    def test_reminder_template_rejection_and_optout_after_retry(self):
        s=c.active_services()[0];slot=c.availability(s.id,self.day)[0]
        c.set_preference(self.phone,True)
        a=c.book(self.phone,'Paciente Demo',s.id,slot['professional_id'],slot['start'])
        r=c.Reminder.query.filter_by(appointment_id=a.id,status='pending').one()
        r.due_at=utc()-timedelta(minutes=1);db.session.commit()
        with patch('whatsapp.requests.post',return_value=Mock(status_code=429)) as post:
            work_once()
            payload=post.call_args.kwargs['json']
            self.assertEqual(payload['type'],'template')
            self.assertEqual(payload['template']['language']['code'],'es_CO')
            self.assertEqual(payload['template']['components'][0]['parameters'][0]['text'],a.local_start.strftime('%d/%m/%Y a las %H:%M'))
        rbox=Outbox.query.one();self.assertEqual(rbox.status,'queued')
        c.set_preference(self.phone,False);rbox.retry_at=utc()-timedelta(seconds=1);db.session.commit()
        with patch('whatsapp.requests.post',side_effect=AssertionError('Se retiró el consentimiento.')):work_once()
        self.assertEqual(rbox.status,'cancelled')
        self.assertEqual(r.status,'cancelled')

    def test_limite_de_tasa_preserva_orden_de_respuestas_y_otros_contactos(self):
        self.say('hola',channel='whatsapp')
        self.say('¿Qué planes tienen?',channel='whatsapp')
        self.say('mis citas',channel='whatsapp',phone='573000000009')
        def fake(url,**kwargs):
            if kwargs['json']['to']==self.phone:return Mock(status_code=429)
            return Mock(status_code=200,json=lambda:{'messages':[{'id':'wamid.other'}]})
        with patch('whatsapp.requests.post',side_effect=fake) as send:work_once()
        rows=Outbox.query.order_by(Outbox.id).all()
        self.assertEqual(send.call_count,2)
        self.assertEqual([r.status for r in rows],['queued','queued','accepted'])
        self.assertEqual(rows[1].attempts,0)

    def test_rechazo_del_proveedor_nunca_es_entrega(self):
        self.say('hola',channel='whatsapp')
        with patch('whatsapp.requests.post',return_value=Mock(status_code=400)):
            work_once()
        self.assertEqual(Outbox.query.one().status,'failed')

    def test_ambiguous_timeout_is_not_resent(self):
        self.say('hola',channel='whatsapp')
        with patch('whatsapp.requests.post',side_effect=requests.ReadTimeout) as post:
            work_once();work_once();self.assertEqual(post.call_count,1)
        self.assertEqual(Outbox.query.one().status,'uncertain')
