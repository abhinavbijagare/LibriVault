from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Book
from app.services.openlibrary import short_description
from scripts.import_trending_catalog import import_books


def test_short_description_uses_unique_subjects():
    description = short_description(
        ["Personal Growth", "personal growth", "Habits"],
        "A Book",
        ["An Author"],
        2020,
    )

    assert description == "A book exploring Personal Growth, Habits."


def test_short_description_has_fallback_without_subjects():
    assert short_description([], "A Book", ["An Author"], 2020) == "A Book is a book by An Author."


def test_trending_import_is_idempotent_and_keeps_rank():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, expire_on_commit=False)
    work = {
        "key": "/works/OL123W",
        "title": "A Book",
        "author_name": ["An Author"],
        "cover_i": 123,
        "subject": ["Fiction"],
        "first_publish_year": 2020,
    }

    assert import_books([work], test_session) == (1, 0)
    with test_session() as db:
        book = db.query(Book).one()
        book.price_paise = 4200
        book.stock = 7
        db.commit()
    assert import_books([work], test_session) == (0, 1)

    with test_session() as db:
        book = db.query(Book).one()
        assert book.trend_rank == 1
        assert book.cover_id == 123
        assert book.description
        assert book.price_paise == 4200
        assert book.stock == 7

    engine.dispose()
