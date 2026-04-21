from sqlalchemy import Column, Integer, String, DateTime, Text
from datetime import datetime
from .database import Base


class RiskEvent(Base):
    __tablename__ = "risk_events"

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(50), nullable=False)  # high_risk_command, suspicious_pattern, etc.
    risk_level = Column(String(20), nullable=False)  # low, medium, high, critical
    description = Column(Text, nullable=False)
    command_pattern = Column(Text, nullable=True)
    user_id = Column(Integer, nullable=True)
    session_id = Column(Integer, nullable=True)
    action_taken = Column(String(50), default="logged")  # logged, blocked, confirmed
    created_at = Column(DateTime, default=datetime.utcnow)
