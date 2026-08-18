"""SQLAlchemy layer: four tables covering the whole lifecycle.

Each stage writes its own row and returns the id, so a failed run leaves a
partial trail that says exactly how far it got. That matters more than it looks:
the expensive stages here are network calls, and being able to see that the
resume parsed but the image search returned nothing is the difference between a
five-second diagnosis and re-running the whole pipeline blind.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, String, Text, create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship

from config import DATABASE_URL


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Resume(Base):
    __tablename__ = "resumes"

    id = Column(Integer, primary_key=True)
    source_name = Column(String(255))
    raw_text = Column(Text)
    # The structured payload from Gemini, stored verbatim so a prompt change can
    # be replayed against the exact input that produced an earlier result.
    parsed_json = Column(Text)
    created_at = Column(DateTime, default=_now)

    images = relationship("SearchedImage", back_populates="resume")


class SearchedImage(Base):
    __tablename__ = "images"

    id = Column(Integer, primary_key=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"))
    search_query = Column(Text)
    source_url = Column(Text)
    local_path = Column(Text)
    content_type = Column(String(64))
    bytes = Column(Integer)
    created_at = Column(DateTime, default=_now)

    resume = relationship("Resume", back_populates="images")


class GeneratedPrompt(Base):
    __tablename__ = "generated_prompts"

    id = Column(Integer, primary_key=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"))
    image_id = Column(Integer, ForeignKey("images.id"))
    image_prompt = Column(Text)
    post_content = Column(Text)
    created_at = Column(DateTime, default=_now)


class PostOutput(Base):
    __tablename__ = "post_outputs"

    id = Column(Integer, primary_key=True)
    prompt_id = Column(Integer, ForeignKey("generated_prompts.id"))
    status = Column(String(32))
    asset_path = Column(Text)
    response_json = Column(Text)
    error = Column(Text)
    created_at = Column(DateTime, default=_now)


_engine = create_engine(DATABASE_URL, future=True)


def init_db() -> None:
    Base.metadata.create_all(_engine)


def session() -> Session:
    return Session(_engine, future=True)
