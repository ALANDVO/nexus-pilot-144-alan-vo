import pytest
from sqlalchemy import select
from app.core.database import async_session_maker, engine
from app.main import app
from app.models.course import Base, CourseModule, Lesson, UserProgress
from httpx import ASGITransport, AsyncClient


@pytest.fixture(scope="function", autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_maker() as session:
        module = CourseModule(
            title="Introduction to LLMs",
            description="Fundamentals of Large Language Models",
            order=1
        )
        session.add(module)
        await session.flush()
        lesson = Lesson(
            module_id=module.id,
            title="What are LLMs?",
            content="LLMs are large language models...",
            colab_url="https://colab.research.google.com/...",
            order=1
        )
        session.add(lesson)
        await session.commit()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.mark.asyncio
async def test_list_modules():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/modules")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) >= 1
        assert "title" in data[0]
        assert "lessons" in data[0]


@pytest.mark.asyncio
async def test_get_module():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/modules/1")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == 1
        assert data["title"] == "Introduction to LLMs"
        assert len(data["lessons"]) >= 1


@pytest.mark.asyncio
async def test_get_lesson():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/lessons/1")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == 1
        assert data["title"] == "What are LLMs?"
        assert data["colab_url"] is not None


@pytest.mark.asyncio
async def test_module_not_found():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/modules/999")
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_lesson_not_found():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/lessons/999")
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_list_notebooks():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/notebooks")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) >= 1
        assert data[0]["colab_url"] is not None
        assert data[0]["title"] == "What are LLMs?"


@pytest.mark.asyncio
async def test_list_notebooks_excludes_lessons_without_link():
    async with async_session_maker() as session:
        module = await session.get(CourseModule, 1)
        session.add(Lesson(
            module_id=module.id,
            title="Reading assignment",
            content="Read the chapter.",
            colab_url=None,
            order=2,
        ))
        await session.commit()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/notebooks")
        assert response.status_code == 200
        data = response.json()
        assert all(item["colab_url"] for item in data)
        assert "Reading assignment" not in [item["title"] for item in data]

@pytest.mark.asyncio
async def test_list_notebooks_excludes_lessons_with_empty_colab_url():
    """Test that listing notebooks excludes lessons with empty string colab_url."""
    async with async_session_maker() as session:
        module = await session.get(CourseModule, 1)
        session.add(Lesson(
            module_id=module.id,
            title="Empty URL lesson",
            content="Read the chapter.",
            colab_url="",
            order=2,
        ))
        await session.commit()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/courses/notebooks")
        assert response.status_code == 200
        data = response.json()
        assert all(item["colab_url"] for item in data)
        assert all(item["title"] != "Empty URL lesson" for item in data)


@pytest.mark.asyncio
async def test_update_progress_lesson_not_found():
    """Test that updating progress for a non-existent lesson returns 404."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/courses/progress/999?user_id=1", json={"completed": True})
        assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_progress():
    """Test updating progress for an existing lesson."""
    async with async_session_maker() as session:
        # Get the module and lesson
        module = await session.get(CourseModule, 1)
        lesson = await session.get(Lesson, 1)
        # Create a user progress record
        progress = UserProgress(user_id=1, lesson_id=lesson.id)
        session.add(progress)
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Update progress to completed
        response = await client.post(f"/api/courses/progress/{lesson.id}?user_id=1", json={"completed": True})
        assert response.status_code == 200
        data = response.json()
        assert data["completed"] == True
        assert data["lesson_id"] == lesson.id
        assert data["user_id"] == 1
        assert data["completed_at"] is not None

        # Verify it was persisted
        async with async_session_maker() as session2:
            result = await session2.execute(
                select(UserProgress).where(UserProgress.id == progress.id)
            )
            persisted = result.scalar_one()
            assert persisted.completed == 1
            assert persisted.completed_at is not None


@pytest.mark.asyncio
async def test_update_progress_new_record():
    """Test updating progress creates a new progress record when none exists."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Update progress to completed for user 1, lesson 1
        # No progress record exists yet - API should create one
        response = await client.post("/api/courses/progress/1?user_id=1", json={"completed": True})
        assert response.status_code == 200
        data = response.json()
        assert data["completed"] == True
        assert data["lesson_id"] == 1
        assert data["user_id"] == 1
        assert data["completed_at"] is not None
