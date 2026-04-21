from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base


class Command(Base):
    __tablename__ = "commands"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    command_text = Column(Text, nullable=False)
    natural_language = Column(Text, nullable=True)
    risk_level = Column(String(20), default="low")  # low, medium, high, critical
    risk_approved = Column(Integer, default=0)  # 0=pending, 1=approved, -1=rejected
    execution_status = Column(String(20), default="pending")  # pending, executed, failed, blocked
    execution_result = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    executed_at = Column(DateTime, nullable=True)

    # Relationships
    user = relationship("User", back_populates="commands")
