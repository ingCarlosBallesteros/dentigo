"""Adaptador Meta Cloud API. El webhook no espera una llamada de red saliente."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import uuid

import requests
from flask import Blueprint, current_app, request
from sqlalchemy import select
from sqlalchemy.orm import aliased

import clinic as c
from extensions import db
from privacy import seal, open_text, fingerprint
from conversation import ChatState, HandoffMessage, Outbox, process_message, identity, record_handoff, utc

bp=Blueprint('whatsapp',__name__)
PROGRESS={'accepted':0,'sent':1,'delivered':2,'read':3}


def cfg(key,default=''):
    return str(current_app.config.get('WA_'+key) or default)


def enabled():
    return cfg('ENABLED') == '1'


def ready():
    return enabled() and all(cfg(k) for k in ('ACCESS_TOKEN','APP_SECRET','VERIFY_TOKEN','PHONE_NUMBER_ID')) and re.fullmatch(r'v\d{1,3}\.\d',cfg('GRAPH_VERSION')) and re.fullmatch(r'[0-9]{1,30}',cfg('PHONE_NUMBER_ID'))


def handle_status(st):
    provider=st.get('id');status=st.get('status');recipient=st.get('recipient_id')
    if not isinstance(provider,str) or not 1<=len(provider)<=255 or status not in ('sent','delivered','read','failed'):return
    q=select(Outbox).where(Outbox.provider_id==provider)
    opaque=st.get('biz_opaque_callback_data','')
    if isinstance(opaque,str) and re.fullmatch(r'dg:[0-9]{1,16}',opaque):
        q=select(Outbox).where(Outbox.id==int(opaque[3:]))
    row=db.session.scalar(q.with_for_update())
    if not row or (row.provider_id and row.provider_id!=provider) or not isinstance(recipient,str) or row.owner!=fingerprint(recipient):return
    row.provider_id=provider
    if row.status in ('cancelled','simulated') or row.status=='failed' and status=='sent':return
    if status=='failed' and row.status in ('delivered','read'):return
    if status in PROGRESS and PROGRESS.get(row.status,-1)>PROGRESS[status]:return
    row.status=status;row.last_error='provider_failed' if status=='failed' else None
    if row.reminder_id:
        rem=db.session.get(c.Reminder,row.reminder_id)
        if rem and rem.status!='cancelled':rem.status=status;rem.provider_id=provider


@bp.route('/webhooks/whatsapp',methods=['GET','POST'])
def webhook():
    if not enabled():return '',404
    if request.method=='GET':
        token=cfg('VERIFY_TOKEN')
        incoming=request.args.get('hub.verify_token','')
        if token and request.args.get('hub.mode')=='subscribe' and hmac.compare_digest(incoming.encode(),token.encode()):
            return request.args.get('hub.challenge',''),200,{'Content-Type':'text/plain'}
        return '',403
    secret=cfg('APP_SECRET')
    if not secret or not cfg('PHONE_NUMBER_ID'):return '',503
    sig=request.headers.get('X-Hub-Signature-256','')
    expected='sha256='+hmac.new(secret.encode(),request.get_data(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig.encode(),expected.encode()):return '',403
    body=request.get_json(silent=True)
    if not isinstance(body,dict) or body.get('object')!='whatsapp_business_account':return '',400
    try:
        for entry in body.get('entry',[]):
            for change in entry.get('changes',[]):
                if change.get('field')!='messages':continue
                value=change.get('value',{})
                if value.get('metadata',{}).get('phone_number_id')!=cfg('PHONE_NUMBER_ID'):continue
                for st in value.get('statuses',[]):handle_status(st)
                db.session.commit()
                for msg in value.get('messages',[]):
                    phone=msg.get('from');event=msg.get('id')
                    if not isinstance(phone,str) or not re.fullmatch(r'[0-9]{8,15}',phone) or not isinstance(event,str) or not 1<=len(event)<=512:continue
                    stamp=msg.get('timestamp');origin=None
                    if stamp is not None:
                        import time
                        try:age=time.time()-int(stamp)
                        except (ValueError,TypeError):continue
                        if age>86400 or age < -300:continue
                        origin=datetime.fromtimestamp(int(stamp),timezone.utc).replace(tzinfo=None)
                    if msg.get('type')=='text':text=msg.get('text',{}).get('body','')
                    elif msg.get('type')=='interactive':
                        action=msg.get('interactive',{});kind=action.get('type','')
                        text=action.get(kind,{}).get('title','') if kind in ('button_reply','list_reply') else ''
                    elif msg.get('type')=='button':text=msg.get('button',{}).get('text','')
                    else:text=''
                    if isinstance(text,str) and len(text)<=4096:process_message(phone,text,event,channel='whatsapp',received_at=origin)
    except (AttributeError,TypeError):
        db.session.rollback();return '',400
    return '',200


def queue_staff_reply(phone,text,channel='whatsapp'):
    who=identity(phone,channel)
    if not isinstance(text,str) or not 1<=len(text.strip())<=1200:raise ValueError('Escribe un mensaje de hasta 1200 caracteres.')
    c.lock_rules()
    ticket=c.current_ticket(who)
    if not ticket or ticket.status!='active':raise ValueError('La solicitud no se encuentra en atención.')
    owner=fingerprint(who);state=db.session.get(ChatState,owner)
    if channel!='web' and (not state or state.last_seen+timedelta(hours=23,minutes=55)<=utc()):
        raise ValueError('La ventana de conversación terminó. Espera un nuevo mensaje del paciente.')
    if channel=='web':
        from portal import append_message
        msg=append_message(who,'staff',text)
        record_handoff(ticket.id,'staff',text);db.session.flush()
        return msg.id
    if channel=='whatsapp' and not ready():raise ValueError('El envío real de WhatsApp aún no está configurado.')
    row=Outbox(key=fingerprint('staff:'+uuid.uuid4().hex),owner=owner,phone_cipher=seal(who),
               content_cipher=seal(text.strip()),kind='staff',status='simulated' if channel=='demo' else 'queued',
               expires_at=state.last_seen+timedelta(hours=23,minutes=55))
    db.session.add(row);record_handoff(ticket.id,'staff',text);db.session.flush()
    return row.id


def demo_replies(phone,after_id=0):
    owner=fingerprint(identity(phone,'demo'))
    rows=db.session.scalars(select(Outbox).where(Outbox.owner==owner,Outbox.kind=='staff',Outbox.status=='simulated',Outbox.id>after_id,Outbox.created_at>utc()-timedelta(hours=24)).order_by(Outbox.id).limit(40))
    return [{'id':r.id,'text':open_text(r.content_cipher)} for r in rows]


def ticket_thread(ticket_id):
    """Solo para personal autorizado por la ruta llamante. Máximo una jornada de contexto."""
    rows=db.session.scalars(select(HandoffMessage).where(HandoffMessage.ticket_id==ticket_id,
              HandoffMessage.at>utc()-timedelta(hours=24)).order_by(HandoffMessage.id.desc()).limit(50)).all()
    return [{'id':r.id,'sender':r.sender,'text':open_text(r.cipher),'at':r.at} for r in reversed(rows)]


def purge_transient():
    # Las operaciones administrativas y la evidencia de entrega no son la transcripción del chat.
    from portal import purge_portal
    purge_portal()
    cutoff=utc()-timedelta(hours=24)
    HandoffMessage.query.filter(HandoffMessage.at<=cutoff).delete(synchronize_session=False)
    Outbox.query.filter(Outbox.kind=='staff',Outbox.created_at<=cutoff,Outbox.content_cipher!='',
                        Outbox.status.notin_(['queued','sending'])).update({Outbox.content_cipher:''},synchronize_session=False)
    ChatState.query.filter(ChatState.draft.is_not(None),ChatState.last_seen<=utc()-timedelta(minutes=30)).update(
                {ChatState.draft:None},synchronize_session=False)
    db.session.commit()


def sync_reminders():
    now=utc()
    rows=db.session.scalars(select(c.Reminder).where(c.Reminder.status=='pending',c.Reminder.due_at<=now)
                .order_by(c.Reminder.due_at).limit(50).with_for_update(skip_locked=True)).all()
    for reminder in rows:
        a=reminder.appointment
        if a.status!='confirmed' or a.start_at<=now or not a.patient.opt_in:
            reminder.status='cancelled';continue
        if a.patient.channel=='web':
            from portal import append_message
            append_message(a.patient.identity,'assistant',f'Recordatorio de tu cita: {a.code} · {a.service.name} · {a.local_start:%d/%m/%Y a las %H:%M}. Consulta Mis citas si necesitas hacer un cambio.')
            reminder.status='delivered';continue
        if a.patient.channel=='desk':
            reminder.status='cancelled';continue
        if a.patient.channel=='sim':
            reminder.status='simulated';continue
        if not ready() or not cfg('REMINDER_TEMPLATE'):
            reminder.status='failed';continue
        key=fingerprint('reminder:'+str(reminder.id))
        db.session.add(Outbox(key=key,owner=fingerprint(a.patient.phone),phone_cipher=seal(a.patient.phone),
                              content_cipher=seal(a.local_start.strftime('%d/%m/%Y a las %H:%M')),kind='reminder',
                              reminder_id=reminder.id,expires_at=a.start_at))
        reminder.status='processing'
    db.session.commit()
    return len(rows)


def finish(row,status,reason=None):
    row.status=status;row.last_error=reason
    if row.reminder_id:
        rem=db.session.get(c.Reminder,row.reminder_id)
        if rem and rem.status!='cancelled':
            rem.status=status if status in ('accepted','sent','delivered','read','cancelled','uncertain') else ('processing' if status=='queued' else 'failed')
            rem.provider_id=row.provider_id
    db.session.commit()


def deliver():
    now=utc()
    # Preserva el orden de los turnos por contacto ante un 429 y con varios workers.
    # Un recordatorio retrasado no bloquea la atención interactiva.
    older=aliased(Outbox)
    pending_earlier=select(older.id).where(older.owner==Outbox.owner,older.id<Outbox.id,
             older.kind!='reminder',older.status.in_(('queued','sending'))).correlate(Outbox).exists()
    q=select(Outbox).where(Outbox.status=='queued',Outbox.retry_at<=now,~pending_earlier
             ).order_by(Outbox.id).limit(1).with_for_update(skip_locked=True)
    row=db.session.scalar(q)
    if row is None:db.session.commit();return False
    if row.expires_at<=now:finish(row,'cancelled','expired');return True
    phone=open_text(row.phone_cipher)
    if not re.fullmatch(r'[0-9]{8,15}',phone):finish(row,'failed','bad_destination');return True
    payload={'messaging_product':'whatsapp','to':phone,'biz_opaque_callback_data':'dg:'+str(row.id)}
    if row.kind=='reminder':
        rem=db.session.scalar(select(c.Reminder).where(c.Reminder.id==row.reminder_id).with_for_update())
        if not rem or rem.status!='processing' or rem.appointment.status!='confirmed' or not rem.appointment.patient.opt_in:
            finish(row,'cancelled','withdrawn');return True
        payload.update(type='template',template={'name':cfg('REMINDER_TEMPLATE'),'language':{'code':cfg('TEMPLATE_LANG','es_CO')},
                       'components':[{'type':'body','parameters':[{'type':'text','text':open_text(row.content_cipher)}]}]})
    else:
        payload.update(type='text',text={'preview_url':False,'body':open_text(row.content_cipher)})
    row_id=row.id
    row.status='sending';row.attempts+=1;db.session.commit()
    reason=None;provider=None
    try:
        res=requests.post('https://graph.facebook.com/'+cfg('GRAPH_VERSION')+'/'+cfg('PHONE_NUMBER_ID')+'/messages',
            headers={'Authorization':'Bearer '+cfg('ACCESS_TOKEN')},json=payload,timeout=(4,12),allow_redirects=False)
        if 200<=res.status_code<300:
            try:provider=res.json()['messages'][0]['id']
            except (ValueError,KeyError,TypeError,IndexError):provider=None
            status='accepted' if isinstance(provider,str) and 0<len(provider)<=255 else 'uncertain'
            if status=='uncertain':reason='no_receipt';provider=None
        elif res.status_code==429:status='queued';reason='rate_limited'
        elif res.status_code>=500:status='uncertain';reason='provider_unavailable'
        else:status='failed';reason='http_'+str(res.status_code)
    except requests.ConnectTimeout:status='queued';reason='connect_timeout'
    except requests.RequestException:status='uncertain';reason='network_ambiguous'
    row=db.session.scalar(select(Outbox).where(Outbox.id==row_id).with_for_update().execution_options(populate_existing=True))
    if row.status!='sending':db.session.commit();return True
    if provider:row.provider_id=provider
    if status=='queued':
        if row.attempts>=5:status='failed'
        else:row.retry_at=utc()+timedelta(seconds=min(600,15*2**row.attempts))
    finish(row,status,reason)
    return True


def work_once():
    """Arma recordatorios y envía un lote. Nunca sintetiza confirmaciones de entrega."""
    try:
        purge_transient()
        stale=db.session.scalars(select(Outbox).where(Outbox.status=='sending',Outbox.updated_at<utc()-timedelta(minutes=5))
                                 .limit(50).with_for_update(skip_locked=True)).all()
        for row in stale:
            row.status='uncertain';row.last_error='interrupted'
            if row.reminder_id:
                rem=db.session.get(c.Reminder,row.reminder_id)
                if rem and rem.status=='processing':rem.status='uncertain'
        db.session.commit()
        count=sync_reminders()
        if ready():
            for _ in range(20):
                if not deliver():break
                count+=1
        return count
    except Exception:
        db.session.rollback();raise
