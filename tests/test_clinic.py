"""Regresiones del dominio: datos exclusivamente ficticios y SQLite efímero."""
from datetime import timedelta
import unittest
from unittest.mock import patch
from flask import Flask
from cryptography.fernet import Fernet
from extensions import db
import clinic as c


class ClinicTests(unittest.TestCase):
    def setUp(self):
        app=Flask(__name__)
        app.config.update(SQLALCHEMY_DATABASE_URI='sqlite://',DATA_KEY=Fernet.generate_key().decode(),
                          INDEX_KEY='clave-efimera-de-prueba')
        db.init_app(app);self.ctx=app.app_context();self.ctx.push()
        db.create_all();c.seed_demo();db.session.commit()
        self.svc=c.Service.query.filter_by(name='Valoración odontológica').one()
        self.pro=c.professionals(self.svc.id)[0]
        self.day=c.local_today()+timedelta(days=3)
        while self.day.weekday()>4:self.day+=timedelta(days=1)
        self.slots=c.availability(self.svc.id,self.day,self.pro.id)
        self.phone='sim:573001111111'
    def tearDown(self):
        db.session.remove();db.drop_all();db.engine.dispose();self.ctx.pop()
    def reserve(self,slot=0,phone=None):
        a=c.book(phone or self.phone,'Contacto ficticio',self.svc.id,self.pro.id,self.slots[slot]['start'])
        db.session.commit();return a
    def test_publicacion_vigencia_y_faq(self):
        today=c.local_today()
        for n,opts in [('Vencido',dict(valid_to=today-timedelta(days=1))),('Futuro',dict(valid_from=today+timedelta(days=1))),('Inactivo',dict(active=False))]:
            c.configure('plan',dict(name=n,**opts),'staff:1')
        self.assertEqual(len(c.active_plans()),2)
        for kind,obj,fn in [('service',self.svc,c.active_services),('faq',c.active_faqs()[0],c.active_faqs)]:
            c.configure(kind,{'active':False},'staff:1',obj.id)
            self.assertNotIn(obj,fn())
    def test_slots_lunch_and_blocks(self):
        self.assertTrue(self.slots)
        self.assertFalse(any('T12:' in s['start'] for s in self.slots))
        slot=self.slots[0];c.configure('block',dict(professional_id=self.pro.id,start=slot['start'],end=slot['end'],reason='Capacitación'),'staff:1')
        self.assertNotIn(slot,c.availability(self.svc.id,self.day,self.pro.id))
        self.assertEqual(c.Appointment.query.count(),0)
    def test_paciente_cifrado_y_aislado(self):
        a=self.reserve()
        self.assertNotIn('573001111111',a.patient.phone_cipher)
        self.assertNotIn('Contacto ficticio',a.patient.name_cipher)
        self.assertEqual(a.patient.name,'Contacto ficticio')
        for phone in ('573001111111','sim:573002222222'):
            self.assertEqual(c.own_appointments(phone),[])
            with self.assertRaises(ValueError):c.cancel(phone,a.code)
            with self.assertRaises(ValueError):c.reschedule(phone,a.code,self.pro.id,self.slots[5]['start'])
    def test_ocupacion_y_cancelacion_idempotente(self):
        a=self.reserve()
        for i in (0,1):
            with self.assertRaises(ValueError):self.reserve(i,'sim:573002222222')
        self.assertEqual(c.Appointment.query.count(),1)
        c.cancel(self.phone,a.code);c.cancel(self.phone,a.code);db.session.commit()
        self.assertEqual(c.Occupied.query.count(),0)
        self.assertEqual(c.Audit.query.filter_by(action='appointment.cancel').count(),1)
        self.assertIn(self.slots[0],c.availability(self.svc.id,self.day,self.pro.id))
    def test_politica_ausente_y_fuera_de_plazo(self):
        a=self.reserve()
        for h in (None,1000):
            c.configure('settings',{'cancel_hours':h},'staff:1')
            with self.assertRaises(ValueError):c.cancel(self.phone,a.code)
            self.assertEqual(c.owned(self.phone,a.code).status,'confirmed')
    def test_reprogramar_conserva_original_si_falla(self):
        a=self.reserve();start=a.start_at
        existing=self.reserve(4,'sim:573002222222')
        with self.assertRaises(ValueError):c.reschedule(self.phone,a.code,self.pro.id,existing.local_start)
        self.assertEqual(a.start_at,start)
        with self.assertRaises(RuntimeError),patch('clinic._notify',side_effect=RuntimeError('fallo simulado')):
            c.reschedule(self.phone,a.code,self.pro.id,self.slots[8]['start'])
        db.session.rollback()
        self.assertEqual(a.start_at,start)
        self.assertNotIn(self.slots[0],c.availability(self.svc.id,self.day,self.pro.id))
        self.assertIn(self.slots[8],c.availability(self.svc.id,self.day,self.pro.id))
    def test_preferencia_recordatorios_y_nueva_franja(self):
        a=self.reserve();self.assertEqual(c.Reminder.query.count(),0)
        c.set_preference(self.phone,True);c.set_preference(self.phone,True)
        self.assertEqual(c.Reminder.query.count(),1)
        c.reschedule(self.phone,a.code,self.pro.id,self.slots[4]['start'])
        pending=c.Reminder.query.filter_by(status='pending').one()
        self.assertEqual(pending.due_at,a.start_at-timedelta(hours=24))
        self.assertEqual(c.Reminder.query.filter_by(status='cancelled').count(),1)
        c.set_preference(self.phone,False)
        self.assertEqual(c.Reminder.query.filter_by(status='pending').count(),0)
        c.set_preference(self.phone,True);c.cancel(self.phone,a.code)
        self.assertEqual(c.Reminder.query.filter_by(status='pending').count(),0)
    def test_derivacion(self):
        t=c.open_ticket(self.phone);self.assertEqual(c.open_ticket(self.phone).id,t.id)
        c.change_ticket(t.id,'active','staff:2')
        self.assertEqual(c.current_ticket(self.phone).status,'active')
        c.change_ticket(t.id,'resolved','staff:2');self.assertIsNone(c.current_ticket(self.phone))
        with self.assertRaises(ValueError):c.change_ticket(t.id,'active','staff:2')
    def test_advertencia_y_filtros_agenda(self):
        a=self.reserve()
        obj,ws=c.configure('block',dict(professional_id=self.pro.id,start=self.slots[0]['start'],end=self.slots[0]['end'],reason='Reunión'),'staff:1')
        self.assertTrue(any(a.code in w for w in ws))
        self.assertEqual(c.agenda(self.day,self.pro.id,'confirmed'),[a])
        self.assertEqual(c.agenda(self.day,self.pro.id,'cancelled'),[])
        self.assertEqual(a.status,'confirmed')
    def test_validaciones_y_demo_idempotente(self):
        with self.assertRaises(ValueError):c.configure('plan',dict(name='Otro',valid_from='2029-09-10',valid_to='2028-01-01'),'staff:1')
        with self.assertRaises(ValueError):c.configure('service',dict(name='Inválido',duration=0),'staff:1')
        with self.assertRaises(ValueError):c.configure('service',dict(name='Inválido',price='NaN'),'staff:1')
        with self.assertRaises(ValueError):c.configure('schedule',dict(professional_id=self.pro.id,weekday=0,start_time='10:00',end_time='09:00'),'staff:1')
        c.seed_demo();self.assertEqual(c.Service.query.count(),3)
