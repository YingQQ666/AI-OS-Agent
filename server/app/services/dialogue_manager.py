import json
from typing import Dict, List, Optional, Any
from datetime import datetime
from app.models.database import AsyncSessionLocal
from app.models.session import Session
from app.models.message import Message


class DialogueManager:
    """Manage multi-turn dialogue context and history"""

    def __init__(self):
        self.max_history = 50  # Maximum messages to keep in context

    async def get_or_create_session(self, session_id: str, user_id: int) -> Session:
        """Get existing session or create new one"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()

            if not session:
                session = Session(
                    session_id=session_id,
                    user_id=user_id,
                    context="{}"
                )
                db.add(session)
                await db.commit()
                await db.refresh(session)

            return session

    async def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        user_id: int
    ) -> Message:
        """Add a message to the session"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()

            if not session:
                session = await self.get_or_create_session(session_id, user_id)

            message = Message(
                session_id=session.id,
                role=role,
                content=content
            )
            db.add(message)
            await db.commit()
            await db.refresh(message)
            return message

    async def get_history(
        self,
        session_id: str,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Get conversation history for a session"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select, desc
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()

            if not session:
                return []

            result = await db.execute(
                select(Message)
                .where(Message.session_id == session.id)
                .order_by(desc(Message.created_at))
                .limit(limit)
            )
            messages = result.scalars().all()

            # Return in chronological order
            return [
                {
                    "role": m.role,
                    "content": m.content,
                    "created_at": m.created_at.isoformat()
                }
                for m in reversed(messages)
            ]

    async def get_context_summary(self, session_id: str) -> str:
        """Get a text summary of recent conversation"""
        history = await self.get_history(session_id, limit=10)
        if not history:
            return "无历史对话"

        summary_parts = []
        for m in history[-5:]:  # Last 5 messages
            role_zh = {"user": "用户", "assistant": "助手", "system": "系统"}.get(m["role"], m["role"])
            # Truncate long content
            content = m["content"][:100] + "..." if len(m["content"]) > 100 else m["content"]
            summary_parts.append(f"{role_zh}: {content}")

        return "\n".join(summary_parts)

    async def update_session_context(
        self,
        session_id: str,
        context_updates: Dict[str, Any]
    ):
        """Update session context data"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()

            if session:
                current_context = json.loads(session.context or "{}")
                current_context.update(context_updates)
                session.context = json.dumps(current_context)
                await db.commit()

    async def get_session_context(self, session_id: str) -> Dict[str, Any]:
        """Get session context data"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()

            if not session:
                return {}

            return json.loads(session.context or "{}")

    async def clear_history(self, session_id: str):
        """Clear conversation history for a session"""
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select
            result = await db.execute(
                select(Session).where(Session.session_id == session_id)
            )
            session = result.scalar_one_or_none()

            if session:
                await db.delete(session)
                await db.commit()


dialogue_manager = DialogueManager()
