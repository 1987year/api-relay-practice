import datetime
import secrets
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text, Boolean
from sqlalchemy.orm import declarative_base, sessionmaker

from src.config import config

Base = declarative_base()


class Channel(Base):
    __tablename__ = "channels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), default="")
    type = Column(String(50), nullable=False)
    base_url = Column(String(500), nullable=False)
    api_key = Column(String(500), nullable=False)
    models = Column(Text, default="")
    weight = Column(Integer, default=1)
    status = Column(Boolean, default=True)
    group = Column(String(100), default="default")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "base_url": self.base_url,
            "api_key": self.api_key[:8] + "****" if self.api_key else "",
            "models": self.models,
            "weight": self.weight,
            "status": self.status,
            "group": self.group,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Token(Base):
    __tablename__ = "tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(255), unique=True, nullable=False)
    name = Column(String(255), default="")
    quota = Column(Float, default=0)
    used = Column(Float, default=0)
    status = Column(Boolean, default=True)
    group = Column(String(100), default="default")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "key": self.key[:12] + "****" if self.key else "",
            "name": self.name,
            "quota": self.quota,
            "used": self.used,
            "status": self.status,
            "group": self.group,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Log(Base):
    __tablename__ = "logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    token_id = Column(Integer, nullable=True)
    channel_id = Column(Integer, nullable=True)
    model = Column(String(255), default="")
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    amount = Column(Float, default=0)
    ip = Column(String(50), default="")
    success = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "token_id": self.token_id,
            "channel_id": self.channel_id,
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "amount": self.amount,
            "ip": self.ip,
            "success": self.success,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


engine = create_engine(f"sqlite:///{config.db_path}", echo=False)
SessionLocal = sessionmaker(bind=engine)


def init_db():
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        if not session.query(Channel).first():
            for ch in config.preset_channels:
                if "api_key" in ch:
                    ch["api_key"] = ch["api_key"]
                session.add(Channel(**ch))
        if not session.query(Token).first():
            for tk in config.preset_tokens:
                session.add(Token(**tk))
        session.commit()
    finally:
        session.close()


def get_session():
    return SessionLocal()
