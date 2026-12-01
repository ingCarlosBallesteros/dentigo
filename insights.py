"""Consultas agregadas para el equipo. Los reportes no incluyen identidades."""
import csv,io
from collections import Counter
from datetime import datetime,time,timedelta,timezone
from flask import Blueprint,Response,abort,render_template,request
from sqlalchemy import select
from auth import staff_required
from extensions import db
import clinic as c

bp=Blueprint("insights",__name__)
DAY=("Lu","Ma","Mi","Ju","Vi","Sá","Do")
MONTH=("ene","feb","mar","abr","may","jun","jul","ago","sep","oct","nov","dic")
CHANNEL={"sim":"Simulador","wa":"WhatsApp","web":"Portal web","desk":"Recepción"}
def local_label(d):return f"{d.day} {MONTH[d.month-1]}"
def bounds(day):
    return datetime.combine(day,time.min,tzinfo=c.zone()).astimezone(timezone.utc).replace(tzinfo=None)
def series(begin,end):
    stmt=(select(c.Appointment.start_at,c.Appointment.status,c.Service.name,c.Patient.channel)
          .join(c.Service,c.Service.id==c.Appointment.service_id).join(c.Patient,c.Patient.id==c.Appointment.patient_id)
          .where(c.Appointment.start_at>=bounds(begin),c.Appointment.start_at<bounds(end+timedelta(days=1))))
    dates={begin+timedelta(days=i):Counter() for i in range((end-begin).days+1)}
    services=Counter();channels=Counter();total=Counter()
    tz=c.zone()
    for ts,status,name,channel in db.session.execute(stmt):
        local=ts.replace(tzinfo=timezone.utc).astimezone(tz).date()
        dates[local][status]+=1;total[status]+=1;services[name]+=1;channels[CHANNEL.get(channel,'Otro')]+=1
    return dates,services,channels,total
def week_strip(today):
    first=today-timedelta(days=today.weekday())
    days,*_=series(first,first+timedelta(days=6))
    return [{"date":d,"label":DAY[d.weekday()],"count":v['confirmed'],"today":d==today} for d,v in days.items()]
def period():
    n=request.args.get("dias","30")
    if n not in ("7","30","90"):abort(400,"Usa un periodo de 7, 30 o 90 días.")
    end=c.local_today();begin=end-timedelta(days=int(n)-1)
    return int(n),begin,end
@bp.get("/informes")
@staff_required
def reports():
    n,begin,end=period();days,services,channels,total=series(begin,end)
    # A partir de 30 días, agrupar el gráfico en tramos y conservar los datos diarios en CSV.
    step=1 if n==7 else (3 if n==30 else 7)
    buckets=[]
    for i in range(0,n,step):
        a=begin+timedelta(days=i);b=min(end,a+timedelta(days=step-1));cnt=Counter()
        for j in range((b-a).days+1):cnt.update(days[a+timedelta(days=j)])
        buckets.append({'label':local_label(a),'end':local_label(b),'confirmed':cnt['confirmed'],'cancelled':cnt['cancelled']})
    peak=max(1,*[r['confirmed']+r['cancelled'] for r in buckets])
    return render_template('reports.html',active='informes',period=n,begin=local_label(begin),end=local_label(end),days=buckets,peak=peak,
                           total=sum(total.values()),confirmed=total['confirmed'],cancelled=total['cancelled'],services=services.most_common(),channels=channels.most_common())
@bp.get("/informes/diario.csv")
@staff_required
def export():
    _,begin,end=period();days,_,_,_=series(begin,end)
    buf=io.StringIO(newline='');w=csv.writer(buf,delimiter=';');w.writerow(('Fecha local','Confirmadas','Canceladas','Total'))
    for d,s in days.items():w.writerow((d.isoformat(),s['confirmed'],s['cancelled'],sum(s.values())))
    return Response('\ufeff'+buf.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename="DentiGO-{begin}-{end}.csv"'})
