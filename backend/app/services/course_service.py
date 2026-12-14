from datetime import UTC, datetime

from app.models.course import CourseModule, Lesson, User, UserProgress, UserRole
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload


class CourseService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_modules(self) -> list[CourseModule]:
        result = await self.db.execute(
            select(CourseModule)
            .options(selectinload(CourseModule.lessons))
            .order_by(CourseModule.order)
        )
        return result.scalars().all()

    async def get_module(self, module_id: int) -> CourseModule | None:
        result = await self.db.execute(
            select(CourseModule)
            .options(selectinload(CourseModule.lessons))
            .where(CourseModule.id == module_id)
        )
        return result.scalar_one_or_none()

    async def get_lessons_with_notebooks(self) -> list[Lesson]:
        result = await self.db.execute(
            select(Lesson)
            .where(Lesson.colab_url.is_not(None) & (Lesson.colab_url != ""))
            .order_by(Lesson.order)
        )
        return result.scalars().all()

    async def get_lesson(self, lesson_id: int) -> Lesson | None:
        result = await self.db.execute(
            select(Lesson).where(Lesson.id == lesson_id)
        )
        return result.scalar_one_or_none()

    async def get_user_progress(self, user_id: int) -> list[UserProgress]:
        result = await self.db.execute(
            select(UserProgress)
            .options(selectinload(UserProgress.lesson))
            .where(UserProgress.user_id == user_id)
        )
        return result.scalars().all()

    async def update_progress(self, user_id: int, lesson_id: int, completed: bool) -> UserProgress:
        result = await self.db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user_id,
                UserProgress.lesson_id == lesson_id
            )
        )
        progress = result.scalar_one_or_none()
        if not progress:
            progress = UserProgress(user_id=user_id, lesson_id=lesson_id)
            self.db.add(progress)
        progress.completed = 1 if completed else 0
        progress.completed_at = datetime.now(UTC) if completed else None
        await self.db.commit()
        await self.db.refresh(progress)
        return progress

    async def get_or_create_user(
        self,
        keycloak_id: str,
        email: str,
        username: str,
        roles: list[str],
    ) -> User:
        result = await self.db.execute(
            select(User).where(User.keycloak_id == keycloak_id)
        )
        user = result.scalar_one_or_none()
        if not user:
            role = UserRole.VIEWER
            if "admin" in roles:
                role = UserRole.ADMIN
            elif "operator" in roles:
                role = UserRole.OPERATOR
            user = User(
                keycloak_id=keycloak_id,
                email=email,
                username=username,
                role=role
            )
            self.db.add(user)
            await self.db.commit()
            await self.db.refresh(user)
        return user
