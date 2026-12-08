from sqlalchemy import BigInteger, Column, String

from app.database import Base


class DashboardSession(Base):
    __tablename__ = "dashboard_sessions"

    token_digest = Column(String(64), primary_key=True)
    credential_version = Column(String(64), nullable=False)
    expires_at = Column(BigInteger, nullable=False, index=True)
