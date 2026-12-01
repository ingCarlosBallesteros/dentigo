"""Cuentas de cobro por cita y conciliación de pagos ya realizados al consultorio."""
from decimal import Decimal
import re
from uuid import uuid4

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import CheckConstraint, select
from sqlalchemy.orm import joinedload, selectinload

import clinic
from auth import staff_required
from datos_consultorio import faqs_por_tema
from extensions import db
from vinculos_paciente import condicion_propiedad
from privacy import fingerprint, open_text, seal

bp = Blueprint("pagos", __name__)
METODOS = {"transferencia": "Transferencia", "efectivo": "Efectivo", "tarjeta": "Tarjeta en el consultorio"}
ESTADOS = {"pending": "En revisión", "confirmed": "Confirmado", "rejected": "Rechazado"}
CERO = Decimal("0")


class CargoCita(db.Model):
    __tablename__ = "cargo_cita"
    cita_id = db.Column(db.Integer, db.ForeignKey("appointment.id"), primary_key=True)
    monto = db.Column(db.Numeric(12, 2), nullable=False)
    creado = db.Column(db.DateTime, nullable=False, default=clinic.utcnow)
    cita = db.relationship(clinic.Appointment)
    movimientos = db.relationship("MovimientoPago", back_populates="cargo", order_by="MovimientoPago.id.desc()")
    __table_args__ = (CheckConstraint("monto > 0"),)

    def total(self, estado):
        return sum((m.monto for m in self.movimientos if m.estado == estado), CERO)

    @property
    def confirmado(self):
        return self.total("confirmed")

    @property
    def en_revision(self):
        return self.total("pending")

    @property
    def saldo(self):
        return self.monto - self.confirmado if self.cita.status != "cancelled" else CERO

    @property
    def disponible(self):
        return max(CERO, self.saldo - self.en_revision)


class MovimientoPago(db.Model):
    __tablename__ = "movimiento_pago"
    id = db.Column(db.Integer, primary_key=True)
    cita_id = db.Column(db.Integer, db.ForeignKey("cargo_cita.cita_id"), nullable=False, index=True)
    operacion = db.Column(db.String(32), nullable=False)
    codigo = db.Column(db.String(24), nullable=False, unique=True)
    monto = db.Column(db.Numeric(12, 2), nullable=False)
    metodo = db.Column(db.String(20), nullable=False)
    referencia_cifrada = db.Column(db.Text)
    referencia_hash = db.Column(db.String(64))
    origen = db.Column(db.String(12), nullable=False)
    estado = db.Column(db.String(16), nullable=False, index=True)
    creado = db.Column(db.DateTime, nullable=False, default=clinic.utcnow)
    revisado = db.Column(db.DateTime)
    revisor_id = db.Column(db.Integer, db.ForeignKey("staff_users.id"))
    cargo = db.relationship(CargoCita, back_populates="movimientos")
    __table_args__ = (
        db.UniqueConstraint("cita_id", "operacion"),
        CheckConstraint("monto > 0"),
        CheckConstraint("estado IN ('pending','confirmed','rejected')"),
    )

    @property
    def referencia(self):
        return open_text(self.referencia_cifrada) if self.referencia_cifrada else ""


# Filtro de presentación para COP. Los cálculos se hacen con Decimal.
@bp.app_template_filter("cop_paciente")
def cop(valor):
    numero = f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return "$ " + numero.removesuffix(",00") + " COP"


def importe(raw):
    s = (raw or "").strip()
    if not re.fullmatch(r"[0-9]{1,10}(?:[.,][0-9]{1,2})?", s):
        raise ValueError("Escribe un valor en pesos, sin separadores de miles.")
    monto = Decimal(s.replace(",", "."))
    if monto <= CERO:
        raise ValueError("El valor debe ser mayor que cero.")
    return monto


def cuenta_actual():
    from cuenta_paciente import current_account
    return current_account()


def ingreso():
    return redirect(url_for("cuenta.ingresar"))


def cita_por_codigo(code, bloquear=False, cuenta=None):
    consulta = select(clinic.Appointment).where(clinic.Appointment.code == code)
    if cuenta is not None:
        consulta = consulta.join(clinic.Patient).where(
            condicion_propiedad("web:" + cuenta.space_id)
        )
    if bloquear:
        consulta = consulta.with_for_update().execution_options(populate_existing=True)
    cita = db.session.scalar(consulta)
    if cita is None:
        abort(404)
    return cita


def contexto():
    return {"metodos": METODOS, "estados": ESTADOS, "operacion": lambda: uuid4().hex}


@bp.get("/pacientes/mis-pagos")
def mis_pagos():
    cuenta = cuenta_actual()
    if cuenta is None:
        return redirect(url_for("cuenta.ingresar", seccion="pagos"))
    consulta = (select(CargoCita).join(CargoCita.cita).join(clinic.Patient)
                .where(condicion_propiedad("web:" + cuenta.space_id))
                .options(joinedload(CargoCita.cita).joinedload(clinic.Appointment.service),
                         selectinload(CargoCita.movimientos))
                .order_by(clinic.Appointment.start_at.desc()))
    cargos = db.session.scalars(consulta).all()
    return render_template("paciente_pagos.html", cuenta=cuenta, cargos=cargos,
                           guia=faqs_por_tema("payments", "reported_payment", "receipt", "invoice"),
                           por_pagar=sum((c.saldo for c in cargos), CERO),
                           en_revision=sum((c.en_revision for c in cargos), CERO),
                           pagado=sum((c.confirmado for c in cargos), CERO), **contexto())


@bp.get("/agenda/cita/<code>/pagos")
@staff_required
def gestion(code):
    cita = cita_por_codigo(code)
    return render_template("ops_pagos.html", active="agenda", a=cita,
                           cargo=db.session.get(CargoCita, cita.id), **contexto())


def volver(cita, personal):
    destino = url_for("pagos.gestion", code=cita.code) if personal else url_for("pagos.mis_pagos")
    return redirect(destino, code=303)


@bp.post("/agenda/cita/<code>/pagos/cargo")
@staff_required
def emitir(code):
    cita = cita_por_codigo(code, bloquear=True)
    try:
        monto = importe(request.form.get("monto"))
        if cita.status == "cancelled":
            raise ValueError("Esta cita está cancelada y no admite cobros.")
        cargo = db.session.get(CargoCita, cita.id, populate_existing=True)
        if cargo is None:
            db.session.add(CargoCita(cita_id=cita.id, monto=monto))
            clinic.audit("payment.charge", "staff:" + str(g.user.id), cita.code)
        elif cargo.monto != monto:
            anterior = request.form.get("anterior")
            if not anterior or importe(anterior) != cargo.monto:
                raise ValueError("Ya se registró otro importe. Recarga la cuenta antes de corregirla.")
            if cargo.confirmado or cargo.en_revision:
                raise ValueError("Hay pagos confirmados o en revisión. El importe original se conserva.")
            cargo.monto = monto
            clinic.audit("payment.charge.correct", "staff:" + str(g.user.id), cita.code)
        db.session.commit()
        flash("Cuenta de cobro registrada.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return volver(cita, True)


def registrar_movimiento(cita, personal, actor):
    cargo = db.session.get(CargoCita, cita.id, populate_existing=True)
    if cargo is None:
        abort(404)
    monto = importe(request.form.get("monto"))
    metodo = request.form.get("metodo")
    referencia = request.form.get("referencia", "").strip()
    operacion = request.form.get("operacion", "")
    if metodo not in METODOS or not re.fullmatch(r"[a-f0-9]{32}", operacion):
        raise ValueError("Vuelve al formulario y selecciona un medio de pago.")
    if len(referencia) > 80 or any(ord(letra) < 32 for letra in referencia):
        raise ValueError("La referencia debe tener menos de 81 caracteres y ocupar una sola línea.")
    if metodo != "efectivo" and not referencia:
        raise ValueError("Indica la referencia del comprobante para que recepción identifique el pago.")
    huella = fingerprint("pago:" + metodo + ":" + referencia.casefold()) if referencia else None
    origen = "recepcion" if personal else "paciente"
    previo = MovimientoPago.query.filter_by(cita_id=cita.id, operacion=operacion).one_or_none()
    if previo:
        if (previo.monto, previo.metodo, previo.referencia_hash, previo.origen) != (monto, metodo, huella, origen):
            raise ValueError("Ya se utilizó este formulario. Actualiza la página para otro pago.")
        return
    if cita.status == "cancelled":
        raise ValueError("Esta cita está cancelada y no admite nuevos pagos.")
    if huella and any(m.referencia_hash == huella and m.estado != "rejected" for m in cargo.movimientos):
        raise ValueError("Ya hay un pago con esa referencia en esta cita. Revisa los movimientos.")
    if monto > cargo.disponible:
        raise ValueError("El valor supera el saldo disponible después de los pagos en revisión.")
    movimiento = MovimientoPago(
        cargo=cargo, operacion=operacion, codigo="DP-" + uuid4().hex[:20].upper(),
        monto=monto, metodo=metodo, referencia_cifrada=seal(referencia) if referencia else None,
        referencia_hash=huella, origen=origen, estado="confirmed" if personal else "pending",
        revisor_id=g.user.id if personal else None, revisado=clinic.utcnow() if personal else None,
    )
    db.session.add(movimiento)
    clinic.audit("payment.record" if personal else "payment.report", actor, movimiento.codigo)


def guardar_movimiento(cita, personal, actor):
    try:
        registrar_movimiento(cita, personal, actor)
        db.session.commit()
        msg = "Pago registrado en caja." if personal else "Pago reportado. Recepción revisará el comprobante antes de actualizar tu saldo."
        flash(msg, "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return volver(cita, personal)


@bp.post("/pacientes/mis-pagos/<code>/reportar")
def reportar(code):
    cuenta = cuenta_actual()
    if cuenta is None:
        return ingreso()
    cita = cita_por_codigo(code, bloquear=True, cuenta=cuenta)
    return guardar_movimiento(cita, False, "web:" + cuenta.space_id)


@bp.post("/agenda/cita/<code>/pagos/caja")
@staff_required
def registrar_caja(code):
    return guardar_movimiento(cita_por_codigo(code, bloquear=True), True, "staff:" + str(g.user.id))


@bp.post("/agenda/cita/<code>/pagos/movimientos/<int:mid>/revisar")
@staff_required
def revisar(code, mid):
    cita = cita_por_codigo(code, bloquear=True)
    mov = MovimientoPago.query.filter_by(cita_id=cita.id, id=mid).one_or_none()
    if mov is None:
        abort(404)
    decision = request.form.get("decision", "")
    if decision not in ("confirmar", "rechazar"):
        abort(400)
    estado = "confirmed" if decision == "confirmar" else "rejected"
    if estado != mov.estado:
        if mov.estado != "pending":
            flash("Este movimiento ya tiene una decisión registrada.", "error")
            return volver(cita, True)
        if estado == "confirmed" and (cita.status == "cancelled" or mov.monto > mov.cargo.saldo):
            flash("La cita está cancelada o el monto excede su saldo. Revisa el movimiento.", "error")
            return volver(cita, True)
        mov.estado = estado
        mov.revisor_id = g.user.id
        mov.revisado = clinic.utcnow()
        clinic.audit("payment." + estado, "staff:" + str(g.user.id), mov.codigo)
    db.session.commit()
    flash("Pago confirmado." if estado == "confirmed" else "Reporte rechazado.", "success")
    return volver(cita, True)


@bp.get("/agenda/pagos-pendientes")
@staff_required
def pendientes():
    consulta = (select(MovimientoPago).where(MovimientoPago.estado == "pending")
                .options(joinedload(MovimientoPago.cargo).joinedload(CargoCita.cita).joinedload(clinic.Appointment.service))
                .order_by(MovimientoPago.creado, MovimientoPago.id))
    pagina = db.paginate(consulta, per_page=30, max_per_page=30, error_out=False)
    return render_template("ops_pagos_pendientes.html", active="agenda", pagina=pagina, **contexto())


def mostrar_recibo(codigo, cuenta=None):
    consulta = (select(MovimientoPago).join(MovimientoPago.cargo).join(CargoCita.cita)
                .where(MovimientoPago.codigo == codigo, MovimientoPago.estado == "confirmed"))
    if cuenta is not None:
        consulta = consulta.join(clinic.Patient).where(
            condicion_propiedad("web:" + cuenta.space_id)
        )
    mov = db.session.scalar(consulta)
    if mov is None:
        abort(404)
    return render_template("paciente_recibo.html", mov=mov, a=mov.cargo.cita, metodos=METODOS,
                           consultorio=clinic.settings(), personal=cuenta is None)


@bp.get("/pacientes/mis-pagos/recibo/<codigo>")
def recibo(codigo):
    cuenta = cuenta_actual()
    return mostrar_recibo(codigo, cuenta) if cuenta else ingreso()


@bp.get("/agenda/pagos/recibo/<codigo>")
@staff_required
def recibo_recepcion(codigo):
    return mostrar_recibo(codigo)
