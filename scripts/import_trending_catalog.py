from __future__ import annotations

import argparse
from collections.abc import Sequence
from typing import Callable

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import Book
from app.services.openlibrary import short_description

TRENDING_PERIODS = ("daily", "weekly", "monthly")
TRENDING_URL = "https://openlibrary.org/trending/{period}.json"


def collect_trending_books(target: int) -> list[dict]:
    feeds = []
    headers = {"User-Agent": settings.openlibrary_user_agent}
    with httpx.Client(timeout=30.0, headers=headers, follow_redirects=True) as client:
        for period in TRENDING_PERIODS:
            response = client.get(TRENDING_URL.format(period=period), params={"limit": 1000})
            response.raise_for_status()
            feeds.append(response.json().get("works", []))

    books = []
    seen = set()
    max_feed_length = max((len(feed) for feed in feeds), default=0)
    for rank in range(max_feed_length):
        for feed in feeds:
            if rank >= len(feed):
                continue
            work = feed[rank]
            key = work.get("key")
            title = (work.get("title") or "").strip()
            authors = [author.strip() for author in work.get("author_name", []) if isinstance(author, str) and author.strip()]
            cover_id = work.get("cover_i")
            if (
                not isinstance(key, str)
                or not key.startswith("/works/")
                or key in seen
                or not title
                or not authors
                or not isinstance(cover_id, int)
            ):
                continue
            seen.add(key)
            books.append(work)
            if len(books) == target:
                return books

    raise RuntimeError(f"Open Library returned only {len(books)} eligible books; {target} were requested.")


def import_books(
    works: Sequence[dict],
    session_factory: Callable[[], Session] = SessionLocal,
) -> tuple[int, int]:
    keys = [work["key"].rsplit("/", 1)[-1] for work in works]
    with session_factory() as db:
        existing_books = {
            book.openlibrary_key: book
            for book in db.query(Book).filter(Book.openlibrary_key.in_(keys)).all()
        }
        db.query(Book).filter(Book.trend_rank.is_not(None)).update(
            {Book.trend_rank: None},
            synchronize_session="fetch",
        )
        inserted = 0
        for rank, work in enumerate(works, start=1):
            key = work["key"].rsplit("/", 1)[-1]
            title = work["title"].strip()[:500]
            authors = [author.strip() for author in work.get("author_name", []) if isinstance(author, str) and author.strip()][:8]
            subjects = [subject.strip() for subject in work.get("subject", []) if isinstance(subject, str) and subject.strip()][:12]
            isbns = [isbn for isbn in work.get("isbn", []) if isinstance(isbn, str)][:5]
            publishers = [publisher for publisher in work.get("publisher", []) if isinstance(publisher, str)][:3]
            year = work.get("first_publish_year")
            if not isinstance(year, int):
                year = None
            book = existing_books.get(key)
            if book is None:
                book = Book(
                    openlibrary_key=key,
                    title=title,
                    authors=authors,
                    price_paise=settings.default_book_price_inr * 100,
                    stock=settings.default_book_stock,
                )
                db.add(book)
                inserted += 1
            book.title = title
            book.authors = authors
            book.description = short_description(subjects, title, authors, year)
            book.first_publish_year = year
            book.cover_id = work["cover_i"]
            book.subjects = subjects
            book.isbn = isbns
            book.publishers = publishers
            book.trend_rank = rank
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise
        return inserted, len(works) - inserted


def main() -> None:
    parser = argparse.ArgumentParser(description="Import popular current books from Open Library trend feeds.")
    parser.add_argument("--target", type=int, default=450, help="Number of covered, attributed books to import (400-500).")
    args = parser.parse_args()
    if not 400 <= args.target <= 500:
        parser.error("--target must be between 400 and 500.")

    works = collect_trending_books(args.target)
    inserted, updated = import_books(works)
    print(f"Imported {len(works)} trending books: {inserted} new, {updated} updated.")
    print("Every imported record has a cover ID; cover images load from Open Library.")


if __name__ == "__main__":
    main()
