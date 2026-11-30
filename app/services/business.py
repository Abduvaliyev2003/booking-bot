from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Business
from app.repositories.business import BusinessRepository
from app.repositories.business_user import BusinessUserRepository
from app.utils.slug import slugify
from app.utils.phone import normalize_uzbek_phone


class OwnerAlreadyRegisteredError(Exception):
    """The Telegram user already owns a business."""


class FreePlanUnavailableError(Exception):
    """The Free plan has not been configured in the database."""


class BusinessService:
    def __init__(self, session: AsyncSession) -> None:
        self.businesses = BusinessRepository(session)
        self.business_users = BusinessUserRepository(session)

    async def register_business(
        self, *, owner_tg_id: int, name: str, phone: str, timezone_name: str,
    ) -> Business:
        clean_name = name.strip()
        try:
            clean_phone = normalize_uzbek_phone(phone)
        except ValueError:
            raise ValueError("invalid_business_details") from None
        if not clean_name or len(clean_name) > 200:
            raise ValueError("invalid_business_details")

        await self.businesses.lock_registration(owner_tg_id)
        if await self.business_users.owner_has_business(owner_tg_id):
            raise OwnerAlreadyRegisteredError

        plan = await self.businesses.get_free_plan()
        if plan is None:
            raise FreePlanUnavailableError

        base_slug = slugify(clean_name)
        suffix = 1
        while True:
            slug = base_slug if suffix == 1 else f"{base_slug[:70 - len(str(suffix)) - 1]}-{suffix}"
            await self.businesses.lock_slug(slug)
            if not await self.businesses.slug_exists(slug):
                break
            suffix += 1

        business = await self.businesses.create(
            name=clean_name,
            owner_tg_id=owner_tg_id,
            phone=clean_phone,
            timezone_name=timezone_name,
            slug=slug,
            plan_id=plan.id,
        )
        await self.business_users.add_owner(business.id, owner_tg_id)
        return business
