"""Agenda, catálogo y solicitudes de un único consultorio.

La unidad de trabajo pertenece al llamador. Los cambios de reglas y las
reservas toman el mismo cerrojo InnoDB; cada franja ocupada también tiene
una restricción única. No hay llamadas externas dentro del dominio.
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re

from sqlalchemy import CheckConstraint
from extensions import db
from privacy import seal, open_text, fingerprint


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Settings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    clinic_name = db.Column(db.String(130), nullable=False, default="DentiGO")
    address = db.Column(db.String(255), nullable=False, default="")
    contact = db.Column(db.String(180), nullable=False, default="")
    opening_text = db.Column(db.String(255), nullable=False, default="")
    privacy_notice = db.Column(db.String(1000), nullable=False, default="Usamos tu nombre y número para gestionar la cita. No envíes información clínica.")
    timezone = db.Column(db.String(70), nullable=False, default="America/Bogota")
    cancel_hours = db.Column(db.Integer)
    reschedule_hours = db.Column(db.Integer)
    reminder_hours = db.Column(db.Integer, nullable=False, default=24)


class Service(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    description = db.Column(db.String(900), nullable=False, default="")
    duration = db.Column(db.Integer, nullable=False, default=30)
    price = db.Column(db.Numeric(12, 2))
    publish_price = db.Column(db.Boolean, nullable=False, default=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (CheckConstraint("duration > 0 AND duration <= 480"),)


class Plan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    benefits = db.Column(db.String(900), nullable=False, default="")
    conditions = db.Column(db.String(900), nullable=False, default="")
    valid_from = db.Column(db.Date)
    valid_to = db.Column(db.Date)
    price = db.Column(db.Numeric(12, 2))
    publish_price = db.Column(db.Boolean, nullable=False, default=False)
    active = db.Column(db.Boolean, nullable=False, default=True)


class FAQ(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question = db.Column(db.String(255), nullable=False, unique=True)
    answer = db.Column(db.String(1000), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)


professional_services = db.Table("professional_services",
    db.Column("professional_id", db.Integer, db.ForeignKey("professional.id"), primary_key=True),
    db.Column("service_id", db.Integer, db.ForeignKey("service.id"), primary_key=True))


class Professional(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    specialty = db.Column(db.String(120), nullable=False, default="")
    active = db.Column(db.Boolean, nullable=False, default=True)
    services = db.relationship("Service", secondary=professional_services, order_by="Service.name")


class Schedule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), nullable=False, index=True)
    professional = db.relationship("Professional")
    weekday = db.Column(db.Integer, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)


class Block(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), nullable=False, index=True)
    professional = db.relationship("Professional")
    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)
    reason = db.Column(db.String(180), nullable=False, default="No disponible")
    active = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def local_start(self): return to_local(self.start_at)
    @property
    def local_end(self): return to_local(self.end_at)


class Patient(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone_hash = db.Column(db.String(128), nullable=False, unique=True)
    phone_cipher = db.Column(db.Text, nullable=False)
    name_cipher = db.Column(db.Text)
    channel = db.Column(db.String(10), nullable=False)
    opt_in = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    @property
    def name(self): return open_text(self.name_cipher) if self.name_cipher else "Sin registrar"
    @property
    def phone(self): return open_text(self.phone_cipher)
    @property
    def identity(self): return 'sim:'+self.phone if self.channel=='sim' else self.phone
    @property
    def display_contact(self):
        return {'web':'Chat del portal','desk':'Recepción presencial'}.get(self.channel) or self.phone


class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False, unique=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patient.id"), nullable=False, index=True)
    service_id = db.Column(db.Integer, db.ForeignKey("service.id"), nullable=False)
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), nullable=False)
    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="confirmed")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    patient = db.relationship("Patient")
    service = db.relationship("Service")
    professional = db.relationship("Professional")
    __table_args__ = (db.Index("ix_agenda_lookup", "professional_id","status","start_at","end_at"),)
    @property
    def local_start(self): return to_local(self.start_at)
    @property
    def local_end(self): return to_local(self.end_at)


class Occupied(db.Model):
    """Unique ticks survive even erroneous concurrent inserts from another writer."""
    professional_id = db.Column(db.Integer, db.ForeignKey("professional.id"), primary_key=True)
    tick = db.Column(db.DateTime, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id"), nullable=False,index=True)


class Reminder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointment.id"), nullable=False,index=True)
    appointment = db.relationship("Appointment")
    due_at = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    provider_id = db.Column(db.String(255), unique=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow,onupdate=utcnow)
    __table_args__ = (db.Index("ix_reminder_due","status","due_at"),)


class Ticket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patient.id"), nullable=False,index=True)
    patient = db.relationship("Patient")
    reason = db.Column(db.String(160), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow,onupdate=utcnow)


class Audit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    at = db.Column(db.DateTime, nullable=False, default=utcnow,index=True)
    action = db.Column(db.String(100), nullable=False)
    actor_hash = db.Column(db.String(128), nullable=False)
    resource = db.Column(db.String(120), nullable=False)
    result = db.Column(db.String(32), nullable=False)


def audit(action,actor,resource,result="ok"):
    db.session.add(Audit(action=action,actor_hash=fingerprint(str(actor)),resource=str(resource),result=result))


def settings():
    obj=db.session.get(Settings,1)
    if obj is None:
        obj=Settings(id=1)
        db.session.add(obj);db.session.flush()
    return obj


def lock_rules():
    """Serialize modifications to the clinic schedule; transactions are short."""
    obj=db.session.scalar(db.select(Settings).where(Settings.id==1)
                          .with_for_update().execution_options(populate_existing=True))
    return obj if obj else settings()


def zone():
    return ZoneInfo(settings().timezone)


def to_local(utc):
    return utc.replace(tzinfo=timezone.utc).astimezone(zone()).replace(tzinfo=None)


def _utc(local,tz=None):
    tz=tz or zone()
    tentative=local.replace(tzinfo=tz)
    converted=tentative.astimezone(timezone.utc).replace(tzinfo=None)
    if converted.replace(tzinfo=timezone.utc).astimezone(tz).replace(tzinfo=None)!=local or tentative.utcoffset()!=local.replace(tzinfo=tz,fold=1).utcoffset():
        raise ValueError("La hora local no es válida o es ambigua en la zona configurada.")
    return converted


def local_today():
    return to_local(utcnow()).date()


def date_value(v):
    try: return v if type(v) is date else date.fromisoformat(str(v))
    except (ValueError,TypeError): raise ValueError("Introduce una fecha válida (AAAA-MM-DD).") from None


def local_value(v):
    try: dt=v if isinstance(v,datetime) else datetime.fromisoformat(str(v))
    except (ValueError,TypeError): raise ValueError("Introduce una fecha y hora válidas.") from None
    if dt.tzinfo or dt.second or dt.microsecond: raise ValueError("Indica hora y minuto locales del consultorio.")
    return dt


def _text(v,label,maxlen,required=True):
    s=str(v or "").strip()
    if (not s and required) or len(s)>maxlen or any(ord(c)<32 and c not in '\n\r' for c in s):
        raise ValueError(f"Revisa el campo {label} (máximo {maxlen} caracteres).")
    return s


def _number(v,label,low,high):
    try:
        if isinstance(v,bool) or not re.fullmatch(r'[0-9]+',str(v)): raise ValueError
        n=int(v)
    except (TypeError,ValueError): raise ValueError(f"{label}: introduce un entero entre {low} y {high}.") from None
    if not low<=n<=high: raise ValueError(f"{label}: introduce un valor entre {low} y {high}.")
    return n


def _boolean(v):
    if v is True or str(v).lower() in ('1','true','on','sí','si'): return True
    if v is False or str(v).lower() in ('0','false','off','no',''): return False
    raise ValueError("El valor debe ser sí o no.")


def active_services(): return Service.query.filter_by(active=True).order_by(Service.name).all()
def active_faqs(): return FAQ.query.filter_by(active=True).order_by(FAQ.id).all()
def active_plans():
    d=local_today()
    return Plan.query.filter(Plan.active.is_(True),db.or_(Plan.valid_from==None,Plan.valid_from<=d),
        db.or_(Plan.valid_to==None,Plan.valid_to>=d)).order_by(Plan.name).all()


def professionals(service_id=None):
    q=Professional.query.filter_by(active=True)
    if service_id is not None: q=q.filter(Professional.services.any(Service.id==int(service_id)))
    return q.order_by(Professional.name,Professional.id).all()


def normalize_phone(phone):
    p=str(phone or '').strip()
    if re.fullmatch(r'(?:web|desk):[0-9a-f]{32}',p): return p
    sim=p.startswith('sim:')
    digits=(p[4:] if sim else p).removeprefix('+')
    if not re.fullmatch('[0-9]{8,15}',digits): raise ValueError("Número de contacto no válido.")
    return ('sim:' if sim else '')+digits


def _hash(phone):
    return fingerprint('patient:'+normalize_phone(phone))


def _patient(phone,name=None):
    num=normalize_phone(phone)
    pat=Patient.query.filter_by(phone_hash=_hash(num)).populate_existing().one_or_none()
    if pat is None:
        pat=Patient(phone_hash=_hash(num),phone_cipher=seal(num.removeprefix('sim:')),
                    channel=num.split(':',1)[0] if ':' in num else 'wa')
        db.session.add(pat)
    if name is not None: pat.name_cipher=seal(_text(name,"nombre",100))
    db.session.flush()
    return pat


def availability(service_id,day,professional_id=None,exclude_code=None):
    """Ofrece inicios cada 15 minutos dentro de los turnos del profesional."""
    day=date_value(day)
    today=local_today()
    if day<today: return []
    if day>today+timedelta(days=366): raise ValueError("Selecciona una fecha dentro del próximo año.")
    svc=db.session.get(Service,int(service_id))
    if not svc or not svc.active: return []
    from perfil_principal import PerfilPrincipal
    # La agenda del consultorio de la profesional destacada se gestiona fuera de DentiGO.
    disponibles = Professional.query.filter(
        Professional.active.is_(True), Professional.services.any(Service.id == svc.id),
        ~db.exists().where(PerfilPrincipal.profesional_id == Professional.id),
    )
    if professional_id is not None:
        disponibles = disponibles.filter(Professional.id == int(professional_id))
    now=utcnow(); tz=zone()
    low=_utc(datetime.combine(day,time()),tz); high=_utc(datetime.combine(day+timedelta(days=1),time()),tz)
    rows=[]
    for pro in disponibles.all():
        q=Appointment.query.filter(Appointment.professional_id==pro.id,Appointment.status=='confirmed',
                                   Appointment.start_at<high,Appointment.end_at>low)
        if exclude_code: q=q.filter(Appointment.code!=exclude_code)
        occupied=[(a.start_at,a.end_at) for a in q.all()]
        occupied.extend((b.start_at,b.end_at) for b in Block.query.filter(Block.active.is_(True),
                        Block.professional_id==pro.id,Block.start_at<high,Block.end_at>low).all())
        schedules=Schedule.query.filter_by(active=True,professional_id=pro.id,weekday=day.weekday()).order_by(Schedule.start_time).all()
        for seg in schedules:
            start=datetime.combine(day,seg.start_time); stop=datetime.combine(day,seg.end_time)
            while start+timedelta(minutes=svc.duration)<=stop:
                end=start+timedelta(minutes=svc.duration)
                try: a,b=_utc(start,tz),_utc(end,tz)
                except ValueError:
                    start+=timedelta(minutes=15);continue
                if a>now and not any(x<b and a<y for x,y in occupied):
                    rows.append(dict(start=start.isoformat(timespec='minutes'),end=end.isoformat(timespec='minutes'),
                                     professional_id=pro.id,professional_name=pro.name))
                start+=timedelta(minutes=15)
    return sorted(rows,key=lambda s:(s['start'],s['professional_name']))


def owned(phone,code):
    from vinculos_paciente import condicion_propiedad
    a=Appointment.query.join(Patient).filter(condicion_propiedad(phone),Appointment.code==str(code).strip().upper()).populate_existing().one_or_none()
    if not a: raise ValueError("No encontramos esa cita entre tus reservas.")
    return a


def own_appointments(phone):
    from vinculos_paciente import condicion_propiedad
    return Appointment.query.join(Patient).filter(condicion_propiedad(phone),
        Appointment.status=='confirmed',Appointment.start_at>utcnow()).order_by(Appointment.start_at).all()


def agenda(day=None,professional_id=None,status=None):
    q=Appointment.query
    if day:
        d=date_value(day);start=datetime.combine(d,time())
        q=q.filter(Appointment.start_at>=_utc(start),Appointment.start_at<_utc(start+timedelta(days=1)))
    if professional_id: q=q.filter_by(professional_id=int(professional_id))
    if status:
        if status not in ('confirmed','cancelled'):raise ValueError("Estado de cita no válido.")
        q=q.filter_by(status=status)
    return q.order_by(Appointment.start_at,Appointment.id).all()


def _check_slot(sid,pid,start,excluding=None):
    local=local_value(start)
    key=local.isoformat(timespec='minutes')
    slot=next((s for s in availability(sid,local.date(),pid,excluding) if s['start']==key),None)
    if not slot: raise ValueError("La franja ya no está disponible. Selecciona otro horario.")
    return _utc(local),_utc(local_value(slot['end']))


def _occupy(a):
    tick=a.start_at
    while tick<a.end_at:
        db.session.add(Occupied(professional_id=a.professional_id,tick=tick,appointment_id=a.id))
        tick+=timedelta(minutes=5)


def _notify(a):
    # Keep accepted/delivered history; cancel outstanding sends for the obsolete time.
    Reminder.query.filter(Reminder.appointment_id==a.id,Reminder.status.in_(['pending','processing'])).update(
        {Reminder.status:'cancelled',Reminder.updated_at:utcnow()},synchronize_session='fetch')
    if a.status=='confirmed' and a.patient.opt_in and a.start_at>utcnow():
        db.session.add(Reminder(appointment_id=a.id,due_at=max(utcnow(),a.start_at-timedelta(hours=settings().reminder_hours))))
    from google_calendar_sync import enqueue_appointment
    enqueue_appointment(a)


def book(phone,name,service_id,professional_id,start,*,actor=None):
    lock_rules(); a,b=_check_slot(service_id,professional_id,start)
    patient=_patient(phone,name)
    appt=Appointment(patient=patient,service_id=int(service_id),professional_id=int(professional_id),
        code='DG-'+uuid4().hex[:12].upper(),start_at=a,end_at=b,status='confirmed')
    db.session.add(appt); db.session.flush()
    _occupy(appt);_notify(appt);audit('appointment.create',actor if actor is not None else normalize_phone(phone),appt.code)
    db.session.flush()
    return appt


def policy_check(appt,action):
    if action not in ('cancel','reschedule'):raise ValueError("Acción no válida.")
    if appt.status!='confirmed' or appt.start_at<=utcnow():raise ValueError("Esta cita ya no admite cambios.")
    hours=getattr(settings(),action+'_hours')
    if hours is None:raise ValueError("No hay una política automática configurada. Solicita atención humana.")
    if appt.start_at<utcnow()+timedelta(hours=hours):
        raise ValueError(f"El cambio requiere al menos {hours} horas de anticipación. Solicita atención humana.")


def cancel(phone,code,*,actor=None):
    lock_rules(); a=owned(phone,code)
    if a.status=='cancelled':return a
    policy_check(a,'cancel')
    a.status='cancelled'
    Occupied.query.filter_by(appointment_id=a.id).delete(synchronize_session=False)
    _notify(a);audit('appointment.cancel',actor if actor is not None else normalize_phone(phone),a.code);db.session.flush()
    return a


def reschedule(phone,code,professional_id,start,*,actor=None):
    lock_rules();a=owned(phone,code);policy_check(a,'reschedule')
    new_start,new_end=_check_slot(a.service_id,professional_id,start,a.code)
    if a.start_at==new_start and a.professional_id==int(professional_id):
        raise ValueError("Selecciona un horario distinto al actual.")
    Occupied.query.filter_by(appointment_id=a.id).delete(synchronize_session=False)
    a.professional_id=int(professional_id);a.start_at=new_start;a.end_at=new_end
    db.session.expire(a,['professional'])
    _occupy(a);_notify(a);audit('appointment.reschedule',actor if actor is not None else normalize_phone(phone),a.code);db.session.flush()
    return a


def set_preference(phone,enabled):
    lock_rules(); p=_patient(phone); enabled=_boolean(enabled)
    if p.opt_in!=enabled:
        p.opt_in=enabled
        for a in own_appointments(phone):
            if a.patient_id == p.id:
                _notify(a)
        audit('reminder.preference',normalize_phone(phone),p.id)
    db.session.flush();return p


def current_ticket(phone):
    return Ticket.query.join(Patient).filter(Patient.phone_hash==_hash(phone),
            Ticket.status.in_(['pending','active'])).order_by(Ticket.id.desc()).populate_existing().first()


def open_ticket(phone,reason='Atención administrativa'):
    lock_rules(); t=current_ticket(phone)
    if t:return t
    p=_patient(phone); t=Ticket(code='AT-'+uuid4().hex[:10].upper(),patient=p,
           reason=_text(reason,'motivo administrativo',160),status='pending')
    db.session.add(t);db.session.flush();audit('ticket.open',normalize_phone(phone),t.code);return t


def change_ticket(id,status,actor):
    lock_rules();t=db.session.get(Ticket,int(id),populate_existing=True)
    if not t: raise ValueError("Solicitud no encontrada.")
    if status==t.status:return t
    if status not in {'pending':('active','resolved'),'active':('resolved',),'resolved':()}[t.status]:
        raise ValueError("La solicitud no puede pasar a ese estado.")
    t.status=status;audit('ticket.'+status,actor,t.code);db.session.flush();return t


def _price(value):
    if value in (None,""):return None
    try:
        p=Decimal(str(value))
        if not p.is_finite() or p<0 or p>Decimal('9999999999.99') or p!=p.quantize(Decimal('0.01')):
            raise ValueError
        return p
    except (InvalidOperation,ValueError,TypeError): raise ValueError("El precio debe ser positivo o cero, con máximo dos decimales.") from None


def _clock(value):
    try:
        t=value if isinstance(value,time) else time.fromisoformat(str(value))
        if t.second or t.microsecond or t.tzinfo or t.minute%5:raise ValueError
        return t
    except (TypeError,ValueError):raise ValueError("Usa una hora local en incrementos de 5 minutos (HH:MM).") from None


def _conflicts(kind,obj,old_pro):
    q=Appointment.query.filter(Appointment.status=='confirmed',Appointment.start_at>=utcnow())
    if kind=='professional':q=q.filter_by(professional_id=obj.id)
    elif kind=='service':q=q.filter_by(service_id=obj.id)
    elif kind in ('schedule','block'):
        q=q.filter(Appointment.professional_id.in_(list({old_pro or obj.professional_id,obj.professional_id})))
    else:return []
    n=0;codes=[]
    for a in q.all():
        x,y=a.local_start,a.local_end
        hours=Schedule.query.filter_by(professional_id=a.professional_id,weekday=x.weekday(),active=True).all()
        ok=(a.service.active and a.professional.active and a.service in a.professional.services
            and (a.end_at-a.start_at).total_seconds()==60*a.service.duration
            and x.date()==y.date() and any(s.start_time<=x.time() and s.end_time>=y.time() for s in hours))
        blocked=Block.query.filter(Block.professional_id==a.professional_id,Block.active.is_(True),
                         Block.start_at<a.end_at,Block.end_at>a.start_at).first() is not None
        if not ok or blocked:
            n+=1
            if len(codes)<8:codes.append(a.code)
    return [f"Hay {n} cita(s) confirmada(s) incompatibles con las reglas actuales: {', '.join(codes)}. Conservan su horario. Revisa la agenda y contacta al paciente."] if n else []


def configure(kind,data,actor,row_id=None):
    """Partial updates are supported. Caller rolls back on any exception."""
    st=lock_rules()
    classes={'service':Service,'plan':Plan,'professional':Professional,'faq':FAQ,
             'schedule':Schedule,'block':Block,'settings':Settings}
    model=classes.get(kind)
    if not model:raise ValueError("Tipo de configuración no válido.")
    obj=st if kind=='settings' else db.session.get(model,int(row_id)) if row_id else model()
    if obj is None:raise ValueError("Registro no encontrado.")
    from professional_registry import ProfessionalArchive
    if kind == "professional" and row_id and db.session.get(ProfessionalArchive, int(row_id)):
        raise ValueError("El profesional fue eliminado del directorio.")
    old_pro=getattr(obj,'professional_id',None)
    new=not row_id and kind!='settings'
    def value(k,default=None):
        if k in data:return data[k]
        v=getattr(obj,k,None)
        return default if v is None else v
    def set_text(key,lim,req=True):
        setattr(obj,key,_text(value(key),key,lim,req))
    with db.session.no_autoflush:
        if kind!='settings':obj.active=_boolean(value('active',True))
        if kind in ('service','plan','professional'):
            set_text('name',120)
        if kind in ('service','plan'):
            obj.price=_price(value('price'))
            obj.publish_price=_boolean(value('publish_price',False))
        if kind=='service':
            set_text('description',900,False)
            obj.duration=_number(value('duration',30),'Duración',5,480)
            if obj.duration%5:raise ValueError("La duración debe ser múltiplo de 5 minutos.")
        if kind=='plan':
            for key in ('benefits','conditions'):set_text(key,900,False)
            for k in ('valid_from','valid_to'):setattr(obj,k,date_value(value(k)) if value(k) else None)
            if obj.valid_from and obj.valid_to and obj.valid_from>obj.valid_to:
                raise ValueError("El fin de la vigencia no puede ser anterior al inicio.")
        if kind=='faq':
            set_text('question',255);set_text('answer',1000)
        if kind=='professional':
            set_text('specialty',120,False)
            if 'service_ids' in data:
                ids=data.get('service_ids',[])
                if not isinstance(ids,(list,tuple,set)):raise ValueError("Selecciona una lista de servicios.")
                ids=set(_number(v,'Servicio',1,2147483647) for v in ids)
                objs=Service.query.filter(Service.id.in_(ids)).all() if ids else []
                if len(objs)!=len(ids):raise ValueError("Hay servicios que no existen.")
                obj.services=objs
        if kind in ('schedule','block'):
            pid=_number(value('professional_id'),'Profesional',1,2147483647)
            if not db.session.get(Professional,pid):raise ValueError("El profesional no existe.")
            if db.session.get(ProfessionalArchive, pid):
                raise ValueError("El profesional fue eliminado del directorio.")
            obj.professional_id=pid
        if kind=='schedule':
            obj.weekday=_number(value('weekday'),'Día de la semana',0,6)
            obj.start_time=_clock(value('start_time'));obj.end_time=_clock(value('end_time'))
            if obj.end_time<=obj.start_time:raise ValueError("La hora final debe ser posterior al inicio.")
            others=Schedule.query.filter(Schedule.active.is_(True),Schedule.professional_id==obj.professional_id,
                        Schedule.weekday==obj.weekday,Schedule.start_time<obj.end_time,Schedule.end_time>obj.start_time)
            if obj.id:others=others.filter(Schedule.id!=obj.id)
            if obj.active and others.first():raise ValueError("El horario se cruza con otro intervalo del mismo profesional.")
        if kind=='block':
            for k in ('start','end'):
                if k in data:setattr(obj,k+'_at',_utc(local_value(data[k])))
                if getattr(obj,k+'_at') is None:raise ValueError("Indica el inicio y fin del bloqueo.")
            if obj.end_at<=obj.start_at:raise ValueError("El fin del bloqueo debe ser posterior al inicio.")
            set_text('reason',180,False)
        if kind=='settings':
            set_text('clinic_name',130);set_text('address',255,False);set_text('contact',180,False)
            set_text('opening_text',255,False);set_text('privacy_notice',1000)
            tz_key=_text(value('timezone'),'zona horaria',70)
            try:ZoneInfo(tz_key)
            except (ValueError,ZoneInfoNotFoundError):raise ValueError("La zona horaria no existe (ejemplo: America/Bogota).") from None
            if obj.timezone!=tz_key and Appointment.query.filter(Appointment.status=='confirmed',Appointment.start_at>utcnow()).first():
                raise ValueError("Hay citas futuras confirmadas: gestiona sus horarios antes de cambiar la zona horaria.")
            obj.timezone=tz_key
            for k in ('cancel_hours','reschedule_hours'):
                v=value(k)
                setattr(obj,k,None if v in (None,'') else _number(v,'Anticipación',0,8760))
            previous_reminder=obj.reminder_hours
            obj.reminder_hours=_number(value('reminder_hours',24),'Recordatorio',1,720)
            if previous_reminder!=obj.reminder_hours:
                pending=Reminder.query.filter_by(status='pending').all()
                for rem in pending:
                    rem.due_at=max(utcnow(),rem.appointment.start_at-timedelta(hours=obj.reminder_hours))
    if kind in ('plan','service','faq'):
        unique='question' if kind=='faq' else 'name'
        with db.session.no_autoflush:
            dup=model.query.filter(getattr(model,unique)==getattr(obj,unique),model.id!=obj.id).first()
        if dup:raise ValueError("Ya existe un registro con ese nombre o pregunta.")
    db.session.add(obj); db.session.flush()
    warnings=_conflicts(kind,obj,old_pro)
    audit('config.'+kind+('.create' if new else '.update'),actor,f'{kind}:{obj.id}')
    db.session.flush()
    return obj,warnings


class DemoSeed(db.Model):
    """Marker prevents restart from overwriting edits or re-adding retired items."""
    id = db.Column(db.Integer, primary_key=True)


def seed_demo():
    st=lock_rules()
    if db.session.get(DemoSeed,1):return
    if Service.query.first() or Professional.query.first() or Plan.query.first() or FAQ.query.first():
        return  # A configured installation is never mixed with demonstration data.
    st.clinic_name="Consultorio DentiGO · Demostración"
    st.address="Sede de demostración · Pereira"
    st.contact="recepcion@example.invalid"
    st.opening_text="Lunes a viernes de 8:00 a 17:00; sábados de 8:00 a 12:00."
    st.cancel_hours=2;st.reschedule_hours=2;st.reminder_hours=24
    st.privacy_notice="Demostración académica: utiliza datos ficticios. Usamos nombre y número solo para administrar tus citas. No compartas datos clínicos."
    a=Service(name="Valoración odontológica",description="Primera cita presencial de valoración con el profesional del consultorio.",duration=30,price=60000,publish_price=True)
    b=Service(name="Higiene oral",description="Sesión presencial de higiene oral. Su pertinencia se confirma con el profesional.",duration=45,price=95000,publish_price=True)
    c=Service(name="Control de seguimiento",description="Cita de seguimiento administrativo con el profesional asignado.",duration=30,publish_price=False)
    p=Professional(name="Dra. Sofía Ramírez",specialty="Odontología general",services=[a,b,c])
    q=Professional(name="Dr. Mateo Torres",specialty="Odontología general",services=[a,c])
    db.session.add_all([p,q,Plan(name="Plan Esencial",benefits="Una valoración y una sesión de higiene oral.",conditions="Plan ficticio de muestra. Solicita los detalles a recepción.",price=130000,publish_price=True),
             Plan(name="Plan Familiar",benefits="Valoraciones programadas para el grupo familiar.",conditions="Cotización personalizada a través de recepción.",publish_price=False),
             FAQ(question="¿Cuáles son los medios de pago?",answer="En este consultorio de demostración puedes pagar en recepción. DentiGO no recibe pagos."),
             FAQ(question="¿Qué debo llevar a mi cita?",answer="Para la agenda de demostración basta con el código de confirmación; no envíes documentos por el chat.")])
    db.session.flush()
    for pro in (p,q):
        for wd in range(6):
            for start,end in ((time(8),time(12)),) if wd==5 else ((time(8),time(12)),(time(13),time(17))):
                db.session.add(Schedule(professional_id=pro.id,weekday=wd,start_time=start,end_time=end))
    db.session.add(DemoSeed(id=1));audit('setup.demo','system','clinic:1')
    db.session.flush()
