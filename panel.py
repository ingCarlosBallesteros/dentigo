"""Panel administrativo para un consultorio. Toda hora visible es local a la clínica."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from secrets import token_hex
from uuid import UUID
from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from extensions import db
from auth import admin_required, staff_required
import clinic as c
from professional_registry import ProfessionalArchive, archive_professional

bp = Blueprint("panel", __name__)
WEEK = ("lunes","martes","miércoles","jueves","viernes","sábado","domingo")
MONTH = ("enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre")
STATUS = {"confirmed":"Confirmada","cancelled":"Cancelada","pending":"Pendiente","active":"En atención","resolved":"Resuelta","accepted":"Aceptado","sent":"Enviado","delivered":"Entregado","read":"Leído","failed":"Fallido","simulated":"Simulado","processing":"En proceso","uncertain":"Por verificar","retry":"Reintentar","cancelled_notice":"Anulado"}
KIND = {"service":("Servicios","Servicio",c.Service),"plan":("Planes","Plan",c.Plan),"faq":("Preguntas frecuentes","Pregunta frecuente",c.FAQ),"professional":("Profesionales","Profesional",c.Professional),"schedule":("Horarios","Horario",c.Schedule),"block":("Bloqueos","Bloqueo",c.Block),"settings":("Consultorio","Consultorio",c.Settings)}
FIELD = {
    "service":[("name","Nombre del servicio","text",1),("description","Descripción pública","textarea",1),("duration","Duración en minutos","number",1),("price","Precio (COP)","decimal",0),("publish_price","Publicar precio","checkbox",0),("active","Activo","checkbox",0)],
    "plan":[("name","Nombre del plan","text",1),("benefits","Prestaciones","textarea",0),("conditions","Condiciones","textarea",0),("price","Precio (COP)","decimal",0),("publish_price","Publicar precio","checkbox",0),("valid_from","Vigente desde","date",0),("valid_to","Vigente hasta","date",0),("active","Activo","checkbox",0)],
    "faq":[("question","Pregunta","text",1),("answer","Respuesta aprobada","textarea",1),("active","Activa","checkbox",0)],
    "professional":[("name","Nombre","text",1),("specialty","Especialidad","text",1),("google_email","Correo de su cuenta de Google","email",1),("service_ids","Servicios que atiende","multi",0),("active","Activo","checkbox",0)],
    "schedule":[("professional_id","Profesional","professional",1),("weekday","Día de la semana","weekday",1),("start_time","Hora inicial","time",1),("end_time","Hora final","time",1),("active","Activo","checkbox",0)],
    "block":[("professional_id","Profesional","professional",1),("start","Inicio del bloqueo","datetime-local",1),("end","Fin del bloqueo","datetime-local",1),("reason","Motivo administrativo","text",1),("active","Activo","checkbox",0)],
    "settings":[("clinic_name","Nombre del consultorio","text",1),("address","Dirección publicada","text",0),("contact","Contacto publicado","text",0),("opening_text","Horario de atención publicado","textarea",0),("privacy_notice","Aviso de privacidad","textarea",0),("timezone","Zona horaria (IANA)","text",1),("cancel_hours","Anticipación mínima para cancelar (horas)","number",0),("reschedule_hours","Anticipación para reprogramar (horas)","number",0),("reminder_hours","Anticipación del recordatorio (horas)","number",1)]
}
def now_local():
    return datetime.now(ZoneInfo(c.settings().timezone))
def utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)
def date_text(d):
    return f"{WEEK[d.weekday()].capitalize()}, {d.day} de {MONTH[d.month-1]}"
def count(model, *conditions):
    return db.session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
def actor():
    return f"staff:{g.user.id}"
def iso_date(value):
    try: return date.fromisoformat(value)
    except (ValueError, TypeError): raise ValueError("Selecciona una fecha válida.")
def number(value):
    try: return int(value)
    except (TypeError, ValueError): raise ValueError("Selecciona un registro válido.")
def get_obj(model, key):
    return db.session.get(model,key) or abort(404)
def protected_reply(exc):
    db.session.rollback()
    return str(exc) if isinstance(exc, ValueError) else "Hay un registro con esos datos. Revisa los campos."
def local_time(d):
    return d.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(c.settings().timezone)) if d else None
@bp.app_template_filter("localstamp")
def stamp(d): return local_time(d).strftime("%d/%m/%Y · %H:%M") if d else "—"
@bp.app_template_filter("cop")
def money(v): return "$ " + f"{v:,.0f}".replace(",",".") if v is not None else "Sin registrar"
@bp.app_context_processor
def context():
    return {"labels":STATUS,"weekdays":WEEK,"kinds":KIND}

@bp.get("/")
@staff_required
def dashboard():
    from insights import week_strip
    now=now_local(); rows=c.agenda(now.date()); open_rows=[a for a in rows if a.status=="confirmed"]
    upcoming=db.session.scalars(select(c.Appointment).where(c.Appointment.start_at>=utc(),c.Appointment.status=="confirmed").order_by(c.Appointment.start_at).limit(5)).all()
    tickets=db.session.scalars(select(c.Ticket).where(c.Ticket.status.in_(("pending","active"))).order_by(c.Ticket.created_at).limit(3)).all()
    return render_template("dashboard.html",active="inicio",week=week_strip(now.date()),today=now.date().isoformat(),day_label=date_text(now.date()),clinic=c.settings(),visits=len(open_rows),upcoming=upcoming,tickets=tickets,open_cases=count(c.Ticket,c.Ticket.status.in_(("pending","active"))),active_services=count(c.Service,c.Service.active.is_(True)))

@bp.get("/agenda")
@staff_required
def agenda():
    try:
        day=iso_date(request.args.get("fecha") or now_local().date().isoformat())
        pid=number(request.args["profesional"]) if request.args.get("profesional") else None
        state=request.args.get("estado","")
        if state not in ("","confirmed","cancelled"):raise ValueError("Selecciona un estado válido.")
        rows=c.agenda(day,pid,state or None)
        prev=(day-timedelta(days=1)).isoformat(); nxt=(day+timedelta(days=1)).isoformat()
    except (ValueError, OverflowError): abort(400)
    return render_template("agenda.html",active="agenda",rows=rows,clinicians=c.Professional.query.order_by(c.Professional.name).all(),pid=pid,state=state,day=day.isoformat(),prev=prev,nxt=nxt,day_label=date_text(day))

@bp.get("/contactos")
@staff_required
def contacts():
    page=max(request.args.get("pagina",1,type=int),1)
    results=db.paginate(select(c.Patient).order_by(c.Patient.id.desc()),page=page,per_page=25,error_out=False)
    return render_template("contacts.html",active="contactos",items=results)

@bp.get("/atencion")
@staff_required
def cases():
    state=request.args.get("estado","open")
    if state not in ("open","pending","active","resolved","all"):abort(400)
    query=select(c.Ticket)
    if state=="open":query=query.where(c.Ticket.status.in_(("pending","active")))
    elif state!="all":query=query.where(c.Ticket.status==state)
    rows=db.paginate(query.order_by(c.Ticket.created_at.desc()),page=max(1,request.args.get("pagina",1,type=int)),per_page=20,error_out=False)
    return render_template("cases.html",active="atencion",state=state,items=rows)
@bp.get("/atencion/<int:key>")
@staff_required
def case_detail(key):
    from whatsapp import ticket_thread
    item=get_obj(c.Ticket,key)
    return render_template("case_detail.html",active="atencion",item=item,messages=ticket_thread(item.id))

@bp.post("/atencion/<int:key>/estado")
@staff_required
def case_state(key):
    try:
        c.change_ticket(key,request.form.get("status",""),actor()); db.session.commit(); flash("Se actualizó la solicitud.","success")
    except (ValueError,IntegrityError) as exc:flash(protected_reply(exc),"error")
    return redirect(url_for("panel.cases"))
@bp.post("/atencion/<int:key>/responder")
@staff_required
def case_reply(key):
    from whatsapp import queue_staff_reply
    item=get_obj(c.Ticket,key)
    try:
        if item.status!="active":raise ValueError("Primero toma la solicitud para responder.")
        msg=request.form.get("message","").strip()
        if not msg or len(msg)>1200:raise ValueError("Escribe un mensaje de hasta 1200 caracteres.")
        channel={"sim":"demo","web":"web","wa":"whatsapp"}.get(item.patient.channel)
        if not channel:raise ValueError("Este contacto no tiene un canal de conversación.")
        queue_staff_reply(item.patient.phone,msg,channel=channel)
        db.session.commit(); flash("Respuesta registrada para su envío.","success")
    except (ValueError,IntegrityError) as exc:flash(protected_reply(exc),"error")
    return redirect(url_for("panel.case_detail",key=key))

@bp.get("/catalogo")
@bp.get("/catalogo/<kind>")
@staff_required
def config_list(kind="service"):
    if kind not in KIND:abort(404)
    if kind in ("professional","schedule","block","settings") and g.user.role!="admin":abort(403)
    if kind=="settings":return redirect(url_for("panel.config_edit",kind="settings",key=1))
    model=KIND[kind][2]
    query = select(model)
    selected_professional = None
    if kind == "professional":
        query = query.where(~db.exists().where(ProfessionalArchive.professional_id == c.Professional.id))
    elif kind in ("schedule", "block"):
        query = query.where(~model.professional_id.in_(select(ProfessionalArchive.professional_id)))
        if request.args.get("profesional"):
            try:
                selected_professional = get_obj(c.Professional, number(request.args["profesional"]))
            except ValueError:
                abort(400)
            if db.session.get(ProfessionalArchive, selected_professional.id):
                abort(404)
            query = query.where(model.professional_id == selected_professional.id)
    rows = db.session.scalars(query.order_by(model.id)).all()
    connections = {}
    calendar_labels = {}
    calendar_errors = {}
    if kind == "professional":
        from google_calendar_auth import connection_status, sync_error_message
        from google_calendar_sync import GoogleCalendarConnection
        connections = {row.professional_id: row for row in GoogleCalendarConnection.query.all()}
        calendar_labels = {row.id: connection_status(connections.get(row.id)) for row in rows}
        calendar_errors = {key: sync_error_message(connection.last_error) for key, connection in connections.items()}
    return render_template(
        "config_list.html",
        active="catalogo" if kind in ("service", "plan", "faq") else "operacion",
        kind=kind, rows=rows, doctor_names={p.id: p.name for p in c.Professional.query.all()},
        clinic=c.settings(), google_connections=connections, calendar_labels=calendar_labels,
        calendar_errors=calendar_errors, selected_professional=selected_professional,
    )
@bp.route("/configurar/<kind>/nuevo",defaults={"key":None},methods=["GET","POST"])
@bp.route("/configurar/<kind>/<int:key>",methods=["GET","POST"])
@admin_required
def config_edit(kind,key):
    if kind not in KIND:abort(404)
    model=KIND[kind][2]
    obj=c.settings() if kind=="settings" else get_obj(model,key) if key is not None else None
    if obj is not None:
        professional_id = obj.id if kind == "professional" else obj.professional_id if kind in ("schedule", "block") else None
        if professional_id and db.session.get(ProfessionalArchive, professional_id):
            abort(404)
    connection = None
    if kind == "professional" and obj is not None:
        from google_calendar_sync import GoogleCalendarConnection
        connection = db.session.get(GoogleCalendarConnection, obj.id)
    vals={}
    for name,label,typ,required in FIELD[kind]:
        if obj is None:
            vals[name]=name=="active" if typ=="checkbox" else [] if typ=="multi" else ""
        elif name=="google_email":vals[name]=connection.email if connection else ""
        elif name=="service_ids":vals[name]=[str(x.id) for x in obj.services]
        elif name in ("start","end"):vals[name]=getattr(obj,"local_"+name).strftime("%Y-%m-%dT%H:%M")
        else:
            v=getattr(obj,name)
            vals[name]=v.strftime("%H:%M") if typ=="time" else "" if v is None else v
    if obj is None and kind in ("schedule", "block") and request.args.get("profesional"):
        try:
            professional_id = number(request.args["profesional"])
        except ValueError:
            abort(400)
        get_obj(c.Professional, professional_id)
        if db.session.get(ProfessionalArchive, professional_id):
            abort(404)
        vals["professional_id"] = professional_id
    if request.method=="POST":
        for name,label,typ,required in FIELD[kind]:
            vals[name]=request.form.getlist(name) if typ=="multi" else name in request.form if typ=="checkbox" else request.form.get(name,"").strip()
        try:
            for name,label,typ,required in FIELD[kind]:
                if required and vals[name]=="":raise ValueError(f"Completa el campo «{label}».")
            record,warnings=c.configure(kind,dict(vals),actor(),key)
            if kind == "professional":
                from google_calendar_auth import save_email
                save_email(record, vals["google_email"])
            db.session.commit()
            flash("Los cambios quedaron guardados.","success")
            for warning in warnings:flash(warning,"warning")
            return redirect(url_for("panel.config_list",kind=kind))
        except (ValueError,IntegrityError) as exc:flash(protected_reply(exc),"error")
    clinicians = c.Professional.query.filter(
        ~db.exists().where(ProfessionalArchive.professional_id == c.Professional.id)
    ).order_by(c.Professional.name).all()
    return render_template("form.html",active="catalogo" if kind in ("service","plan","faq") else "operacion",kind=kind,fields=FIELD[kind],vals=vals,key=key,clinicians=clinicians,services=c.Service.query.order_by(c.Service.name).all(),google_connection=connection)

@bp.post("/profesionales/<int:key>/eliminar")
@admin_required
def professional_remove(key):
    professional = get_obj(c.Professional, key)
    if request.form.get("confirm") != "1":
        flash("Confirma la eliminación del profesional.", "error")
        return redirect(url_for("panel.config_edit", kind="professional", key=key))
    try:
        upcoming = archive_professional(professional, actor())
        db.session.commit()
        flash("El profesional se retiró del directorio y de la disponibilidad.", "success")
        if upcoming:
            flash(f"Hay {upcoming} {'cita futura' if upcoming == 1 else 'citas futuras'} con este profesional. Reasígnalas desde la agenda.", "warning")
    except (ValueError, IntegrityError) as exc:
        flash(protected_reply(exc), "error")
    return redirect(url_for("panel.config_list", kind="professional"))
@bp.get("/auditoria")
@admin_required
def audit_feed():
    page=max(1,request.args.get("pagina",1,type=int)); rows=db.paginate(select(c.Audit).order_by(c.Audit.id.desc()),page=page,per_page=30,error_out=False)
    return render_template("audit.html",active="auditoria",items=rows)
@bp.get("/recordatorios")
@staff_required
def reminders():
    page=max(1,request.args.get("pagina",1,type=int));rows=db.paginate(select(c.Reminder).order_by(c.Reminder.due_at.desc()),page=page,per_page=30,error_out=False)
    return render_template("reminders.html",active="avisos",items=rows)
def demo_phone():
    if "demo_number" not in session:session["demo_number"]=str(100000000000+int(token_hex(5),16)%899999999999)
    return session["demo_number"]
@bp.get("/simulador")
@staff_required
def simulator():
    demo_phone()
    return render_template("simulator.html",active="simulador")
@bp.post("/simulador/mensaje")
@staff_required
def simulate():
    from conversation import process_message
    data=request.get_json(silent=True)
    if not isinstance(data,dict):return jsonify(error="Mensaje inválido."),400
    message=data.get("text");event=data.get("id")
    if not isinstance(message,str) or not 0<len(message.strip())<=1000:return jsonify(error="El mensaje debe tener entre 1 y 1000 caracteres."),400
    try:
        key=UUID(str(event))
    except ValueError:return jsonify(error="Identificador de mensaje inválido."),400
    phone=demo_phone()
    try:
        answer=process_message(phone,message.strip(),f"demo:{phone}:{key}",channel="demo");db.session.commit()
        return jsonify(reply=answer)
    except (ValueError,IntegrityError) as exc:return jsonify(error=protected_reply(exc)),400
@bp.get("/simulador/respuestas")
@staff_required
def sim_replies():
    from whatsapp import demo_replies
    return jsonify(messages=demo_replies(demo_phone(),after_id=max(0,request.args.get("after",0,type=int))))

def _retire_first_access(username):
    if username!="admin" or current_app.testing:return
    from runtime import LOCAL, private_write
    path=LOCAL/"primer-acceso.txt"
    if path.exists():
        try:private_write(path,"La contraseña inicial ya cambió. Inicia sesión con la contraseña que guardaste al actualizar tu cuenta.\n")
        except OSError:flash("Tu contraseña se actualizó. No fue posible retirar el archivo de acceso inicial; su clave anterior ya no sirve.","warning")

@bp.get("/equipo")
@admin_required
def team():
    from auth import User
    return render_template("team.html",active="equipo",people=User.query.order_by(User.username).all())

@bp.route("/equipo/nuevo",defaults={"key":None},methods=["GET","POST"])
@bp.route("/equipo/<int:key>",methods=["GET","POST"])
@admin_required
def team_edit(key):
    """Serializa cambios de privilegios; la comprobación de último admin es transaccional."""
    import re
    from auth import User
    obj=get_obj(User,key) if key is not None else None
    vals={"username":obj.username if obj else "", "role":obj.role if obj else "recepcion", "enabled":obj.enabled if obj else True}
    if request.method=="POST":
        vals.update(role=request.form.get("role",""),enabled="enabled" in request.form)
        if key is None:vals["username"]=request.form.get("username","").strip().lower()
        try:
            c.lock_rules()
            if key is not None:
                obj=db.session.execute(select(User).where(User.id==key).with_for_update().execution_options(populate_existing=True)).scalar_one()
            if vals["role"] not in ("admin","recepcion"):raise ValueError("Selecciona un rol válido.")
            pw=request.form.get("password","")
            if (pw or key is None) and (pw!=request.form.get("confirm_password","") or not 12<=len(pw)<=200):raise ValueError("Ingresa la misma contraseña de 12 a 200 caracteres en ambos campos.")
            if key==g.user.id:
                if not vals["enabled"] or vals["role"]!="admin":raise ValueError("No puedes desactivar tu propia cuenta ni quitarte el rol de administrador.")
                if pw:raise ValueError("Utiliza Mi cuenta para cambiar tu propia contraseña.")
            if obj and obj.enabled and obj.role=="admin" and (not vals["enabled"] or vals["role"]!="admin") and count(User,User.enabled.is_(True),User.role=="admin")<=1:
                raise ValueError("Debe quedar al menos una cuenta administradora activa.")
            if obj is None:
                if not re.fullmatch(r"[a-z0-9][a-z0-9._@-]{2,79}",vals["username"]):raise ValueError("Usa entre 3 y 80 caracteres en el usuario: letras, números, punto, @, guion o guion bajo.")
                if User.query.filter_by(username=vals["username"]).first():raise ValueError("Ese nombre de usuario ya está en uso.")
                obj=User(username=vals["username"],enabled=vals["enabled"],role=vals["role"]);obj.set_password(pw);db.session.add(obj);db.session.flush()
                c.audit("staff.create",actor(),f"staff:{obj.id}")
            else:
                if obj.enabled!=vals["enabled"] or obj.role!=vals["role"]:
                    obj.role=vals["role"];obj.enabled=vals["enabled"];obj.revision+=1
                    c.audit("staff.permissions",actor(),f"staff:{obj.id}")
                if pw:
                    obj.set_password(pw);c.audit("staff.password.reset",actor(),f"staff:{obj.id}")
            db.session.commit()
            if key is not None and pw:_retire_first_access(obj.username)
            flash("Se guardó la cuenta del equipo.","success")
            return redirect(url_for("panel.team"))
        except (ValueError,IntegrityError) as exc:flash(protected_reply(exc),"error")
    return render_template("team_edit.html",active="equipo",vals=vals,key=key)

@bp.route("/mi-cuenta",methods=["GET","POST"])
@staff_required
def profile():
    from auth import User
    from werkzeug.security import check_password_hash
    if request.method=="POST":
        try:
            c.lock_rules()
            u=db.session.execute(select(User).where(User.id==g.user.id).with_for_update().execution_options(populate_existing=True)).scalar_one()
            old=request.form.get("current_password","")
            if not 1<=len(old)<=200 or not check_password_hash(u.password_hash,old):raise ValueError("La contraseña actual no es correcta.")
            new=request.form.get("password","")
            if new==old:raise ValueError("La nueva contraseña debe ser diferente de la actual.")
            if new!=request.form.get("confirm_password",""):raise ValueError("Las nuevas contraseñas no coinciden.")
            u.set_password(new);c.audit("staff.password.change",actor(),f"staff:{u.id}")
            db.session.commit();session.clear();session.update(uid=u.id,rev=u.revision);session.permanent=True
            _retire_first_access(u.username)
            flash("Contraseña actualizada. Las demás sesiones de esta cuenta han caducado.","success")
            return redirect(url_for("panel.profile"))
        except (ValueError,IntegrityError) as exc:flash(protected_reply(exc),"error")
    return render_template("profile.html",active="perfil")
