from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class Subject(db.Model):
    __tablename__ = "subjects"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False)
    color = db.Column(db.Text, default="#2c5f8a")
    description = db.Column(db.Text)
    appointments = db.relationship("Appointment", backref="subject", lazy=True)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "color": self.color, "description": self.description}


class RecurrenceRule(db.Model):
    __tablename__ = "recurrence_rules"
    id = db.Column(db.Integer, primary_key=True)
    # daily / weekly / monthly / yearly
    frequency = db.Column(db.Text, nullable=False)
    interval = db.Column(db.Integer, default=1)
    end_date = db.Column(db.Date, nullable=True)
    # JSON list of weekday ints [0=Mon..6=Sun], used when frequency=weekly
    days_of_week = db.Column(db.Text, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "frequency": self.frequency,
            "interval": self.interval,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "days_of_week": self.days_of_week,
        }


class Appointment(db.Model):
    __tablename__ = "appointments"
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False)
    time = db.Column(db.Time, nullable=True)
    title = db.Column(db.Text, nullable=False)
    notes = db.Column(db.Text)
    responsible = db.Column(db.Text)
    subject_id = db.Column(db.Integer, db.ForeignKey("subjects.id"), nullable=True)
    # pendente / em_andamento / concluido / cancelado
    status = db.Column(db.Text, default="pendente")
    recurrence_id = db.Column(db.Integer, db.ForeignKey("recurrence_rules.id"), nullable=True)
    parent_id = db.Column(db.Integer, db.ForeignKey("appointments.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    recurrence = db.relationship("RecurrenceRule", foreign_keys=[recurrence_id])
    children = db.relationship("Appointment", backref=db.backref("parent", remote_side=[id]))

    def to_dict(self):
        subject = self.subject
        color = subject.color if subject else "#6c757d"
        return {
            "id": self.id,
            "date": self.date.isoformat(),
            "time": self.time.strftime("%H:%M") if self.time else None,
            "title": self.title,
            "notes": self.notes,
            "responsible": self.responsible,
            "subject_id": self.subject_id,
            "subject_name": subject.name if subject else None,
            "subject_color": color,
            "status": self.status,
            "recurrence_id": self.recurrence_id,
            "parent_id": self.parent_id,
        }

    def to_fullcalendar(self):
        d = self.to_dict()
        start = d["date"]
        if d["time"]:
            start = f"{d['date']}T{d['time']}"
        return {
            "id": self.id,
            "title": self.title,
            "start": start,
            "color": d["subject_color"],
            "extendedProps": d,
        }
