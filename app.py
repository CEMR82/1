import json
from datetime import date, datetime, timedelta
from flask import Flask, jsonify, redirect, render_template, request, send_file, url_for
from models import Appointment, RecurrenceRule, Subject, db
from word_export import generate_prontuario_docx
import io

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///prontuario.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.secret_key = "cemr-prontuario-2024"

db.init_app(app)


def _seed():
    if Subject.query.count() == 0:
        for name, color in [
            ("PESSOAL", "#2c5f8a"),
            ("PROJETOS", "#1a6b3c"),
            ("REUNIÕES", "#7a3b00"),
            ("TAREFAS", "#5a1a6b"),
        ]:
            db.session.add(Subject(name=name, color=color))
        db.session.commit()


def _generate_recurrence_instances(parent: Appointment, rule: RecurrenceRule):
    """Create future instances from a recurrence rule, up to 1 year ahead."""
    horizon = date.today() + timedelta(days=365)
    end = rule.end_date if rule.end_date else horizon
    end = min(end, horizon)

    days_of_week = json.loads(rule.days_of_week) if rule.days_of_week else None
    current = parent.date

    while True:
        current = _next_occurrence(current, rule.frequency, rule.interval, days_of_week)
        if current > end:
            break
        child = Appointment(
            date=current,
            time=parent.time,
            title=parent.title,
            notes=parent.notes,
            responsible=parent.responsible,
            subject_id=parent.subject_id,
            status="pendente",
            recurrence_id=rule.id,
            parent_id=parent.id,
        )
        db.session.add(child)


def _next_occurrence(from_date: date, frequency: str, interval: int, days_of_week):
    if frequency == "daily":
        return from_date + timedelta(days=interval)
    if frequency == "weekly":
        next_d = from_date + timedelta(days=1)
        for _ in range(14):
            if days_of_week is None or next_d.weekday() in days_of_week:
                return next_d
            next_d += timedelta(days=1)
        return from_date + timedelta(weeks=interval)
    if frequency == "monthly":
        month = from_date.month + interval
        year = from_date.year + (month - 1) // 12
        month = ((month - 1) % 12) + 1
        day = min(from_date.day, _days_in_month(year, month))
        return date(year, month, day)
    if frequency == "yearly":
        return date(from_date.year + interval, from_date.month, from_date.day)
    return from_date + timedelta(days=interval)


def _days_in_month(year, month):
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - timedelta(days=1)).day


# ── Dashboard ──────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    status_filter = request.args.get("status", "")
    subject_filter = request.args.get("subject_id", "")
    q = Appointment.query.order_by(Appointment.date.desc(), Appointment.time)
    if status_filter:
        q = q.filter(Appointment.status == status_filter)
    if subject_filter:
        q = q.filter(Appointment.subject_id == int(subject_filter))
    appointments = q.all()
    subjects = Subject.query.order_by(Subject.name).all()
    today = date.today().isoformat()
    return render_template(
        "index.html",
        appointments=appointments,
        subjects=subjects,
        status_filter=status_filter,
        subject_filter=subject_filter,
        today=today,
    )


# ── Agenda (calendar) ──────────────────────────────────────────────────────────

@app.route("/agenda")
def agenda():
    subjects = Subject.query.order_by(Subject.name).all()
    return render_template("agenda.html", subjects=subjects)


@app.route("/api/appointments")
def api_appointments():
    start_str = request.args.get("start", "")
    end_str = request.args.get("end", "")
    q = Appointment.query
    if start_str:
        try:
            start_d = datetime.fromisoformat(start_str[:10]).date()
            q = q.filter(Appointment.date >= start_d)
        except ValueError:
            pass
    if end_str:
        try:
            end_d = datetime.fromisoformat(end_str[:10]).date()
            q = q.filter(Appointment.date <= end_d)
        except ValueError:
            pass
    return jsonify([a.to_fullcalendar() for a in q.all()])


# ── Appointments CRUD ──────────────────────────────────────────────────────────

@app.route("/api/appointments", methods=["POST"])
def create_appointment():
    data = request.get_json()
    recurrence_id = None

    if data.get("has_recurrence"):
        rule = RecurrenceRule(
            frequency=data.get("frequency", "weekly"),
            interval=int(data.get("rec_interval", 1)),
            end_date=_parse_date(data.get("rec_end_date")),
            days_of_week=data.get("days_of_week"),
        )
        db.session.add(rule)
        db.session.flush()
        recurrence_id = rule.id

    appt = Appointment(
        date=_parse_date(data["date"]),
        time=_parse_time(data.get("time")),
        title=data["title"],
        notes=data.get("notes"),
        responsible=data.get("responsible"),
        subject_id=data.get("subject_id") or None,
        status=data.get("status", "pendente"),
        recurrence_id=recurrence_id,
    )
    db.session.add(appt)
    db.session.flush()

    if recurrence_id:
        _generate_recurrence_instances(appt, rule)

    db.session.commit()
    return jsonify(appt.to_dict()), 201


@app.route("/api/appointments/<int:appt_id>", methods=["PUT"])
def update_appointment(appt_id):
    appt = Appointment.query.get_or_404(appt_id)
    data = request.get_json()
    scope = data.get("scope", "single")  # single | following | all

    fields = ["title", "notes", "responsible", "status"]
    date_val = _parse_date(data.get("date")) if data.get("date") else None
    time_val = _parse_time(data.get("time"))
    subject_id = data.get("subject_id") or None

    def _apply(a):
        for f in fields:
            if f in data:
                setattr(a, f, data[f])
        if date_val:
            a.date = date_val
        a.time = time_val
        a.subject_id = subject_id

    if scope == "single":
        _apply(appt)
    elif scope == "following":
        siblings = Appointment.query.filter(
            Appointment.parent_id == (appt.parent_id or appt.id),
            Appointment.date >= appt.date,
        ).all()
        for s in siblings:
            _apply(s)
        _apply(appt)
    elif scope == "all":
        root_id = appt.parent_id or appt.id
        root = Appointment.query.get(root_id)
        if root:
            _apply(root)
        for s in Appointment.query.filter_by(parent_id=root_id).all():
            _apply(s)

    db.session.commit()
    return jsonify(appt.to_dict())


@app.route("/api/appointments/<int:appt_id>", methods=["DELETE"])
def delete_appointment(appt_id):
    appt = Appointment.query.get_or_404(appt_id)
    scope = request.args.get("scope", "single")

    if scope == "single":
        db.session.delete(appt)
    elif scope == "following":
        root_id = appt.parent_id or appt.id
        to_del = Appointment.query.filter(
            Appointment.parent_id == root_id,
            Appointment.date >= appt.date,
        ).all()
        for a in to_del:
            db.session.delete(a)
        if not appt.parent_id:
            db.session.delete(appt)
    elif scope == "all":
        root_id = appt.parent_id or appt.id
        for a in Appointment.query.filter_by(parent_id=root_id).all():
            db.session.delete(a)
        root = Appointment.query.get(root_id)
        if root:
            db.session.delete(root)

    db.session.commit()
    return "", 204


@app.route("/api/appointments/<int:appt_id>", methods=["GET"])
def get_appointment(appt_id):
    appt = Appointment.query.get_or_404(appt_id)
    return jsonify(appt.to_dict())


# ── Exportar Word ──────────────────────────────────────────────────────────────

@app.route("/exportar")
def exportar_word():
    status_filter  = request.args.get("status", "")
    subject_filter = request.args.get("subject_id", "")
    q = Appointment.query.order_by(Appointment.date, Appointment.time)
    if status_filter:
        q = q.filter(Appointment.status == status_filter)
    if subject_filter:
        q = q.filter(Appointment.subject_id == int(subject_filter))
    appointments = q.all()
    subjects = Subject.query.order_by(Subject.name).all()

    docx_bytes = generate_prontuario_docx(appointments, subjects)
    filename = f"CEMR-{date.today().strftime('%Y%m%d')}.docx"
    return send_file(
        io.BytesIO(docx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        as_attachment=True,
        download_name=filename,
    )


# ── Subjects CRUD ──────────────────────────────────────────────────────────────

@app.route("/assuntos")
def assuntos():
    subjects = Subject.query.order_by(Subject.name).all()
    return render_template("assuntos.html", subjects=subjects)


@app.route("/assuntos", methods=["POST"])
def create_subject():
    name = request.form.get("name", "").strip()
    color = request.form.get("color", "#2c5f8a")
    description = request.form.get("description", "").strip()
    if name:
        db.session.add(Subject(name=name, color=color, description=description))
        db.session.commit()
    return redirect(url_for("assuntos"))


@app.route("/assuntos/<int:sid>", methods=["POST"])
def update_subject(sid):
    s = Subject.query.get_or_404(sid)
    s.name = request.form.get("name", s.name).strip()
    s.color = request.form.get("color", s.color)
    s.description = request.form.get("description", s.description or "").strip()
    db.session.commit()
    return redirect(url_for("assuntos"))


@app.route("/assuntos/<int:sid>/delete", methods=["POST"])
def delete_subject(sid):
    s = Subject.query.get_or_404(sid)
    db.session.delete(s)
    db.session.commit()
    return redirect(url_for("assuntos"))


@app.route("/api/subjects")
def api_subjects():
    return jsonify([s.to_dict() for s in Subject.query.order_by(Subject.name).all()])


# ── Helpers ────────────────────────────────────────────────────────────────────

def _parse_date(s):
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_time(s):
    if not s:
        return None
    try:
        return datetime.strptime(s[:5], "%H:%M").time()
    except ValueError:
        return None


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        _seed()
    app.run(debug=True)
