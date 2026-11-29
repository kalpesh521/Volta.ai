"""`POST /support/contact`: the public contact form. Works signed in or out; a signed-in sender is linked to the account."""
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user_optional
from app.core.rate_limit import limiter
from app.models.user import User
from app.modules.auth.deps import get_mail_port
from app.modules.mail.mailer import MailPort
from app.modules.support.repository import SupportRequestRepository
from app.modules.support.schemas import ContactReceipt, ContactRequest
from app.modules.support.service import SupportService

router = APIRouter(prefix="/support", tags=["support"])


def get_support_service(
    db: AsyncSession = Depends(get_db),
    mailer: MailPort = Depends(get_mail_port),
) -> SupportService:
    return SupportService(SupportRequestRepository(db), mailer, settings)


@router.post(
    "/contact",
    response_model=ContactReceipt,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"description": "Invalid field"}, 429: {"description": "Too many requests"}},
)
@limiter.limit(settings.RATE_LIMIT_CONTACT)
async def submit_contact(
    request: Request,  # required by slowapi to key the rate limit
    data: ContactRequest,
    user: User | None = Depends(get_current_user_optional),
    service: SupportService = Depends(get_support_service),
) -> ContactReceipt:
    """Stores the message and emails the support inbox and the sender. Returns a reference such as `VLT-7K3QX9`."""
    return await service.submit(data, user_id=user.id if user else None)
