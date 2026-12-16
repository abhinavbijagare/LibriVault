from __future__ import annotations

import httpx
import time
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Book

SEARCH_URL = "https://openlibrary.org/search.json"
FIELDS = "key,title,author_name,first_publish_year,cover_i,subject,isbn,publisher"
_CACHE_TTL_SECONDS = 300
_SEARCH_CACHE: dict[tuple, tuple[float, dict]] = {}
GENRES = {
    "fiction": "fiction",
    "fantasy": "fantasy",
    "science-fiction": "science_fiction",
    "mystery": "mystery",
    "romance": "romance",
    "history": "history",
    "biography": "biography",
    "philosophy": "philosophy",
    "horror": "horror",
    "poetry": "poetry",
    "children": "juvenile_fiction",
    "self-help": "self_help",
}


def short_description(
    subjects: list[str],
    title: str,
    authors: list[str],
    first_publish_year: int | None,
) -> str:
    topics = []
    for subject in subjects:
        if isinstance(subject, str):
            topic = subject.strip().rstrip(".")
            if topic and topic.casefold() not in {item.casefold() for item in topics}:
                topics.append(topic)
        if len(topics) == 2:
            break
    if topics:
        return f"A book exploring {', '.join(topics)}."
    if authors:
        return f"{title} is a book by {authors[0]}."
    if first_publish_year:
        return f"A book first published in {first_publish_year}."
    return f"Discover {title}."


async def search_openlibrary(
    db: Session,
    query: str = "",
    genre: str = "",
    sort: str = "relevance",
    page: int = 1,
    limit: int = 24,
) -> dict:
    parts = []
    genre_value = GENRES.get(genre)
    if genre_value:
        parts.append(f"subject:{genre_value}")
    if query.strip():
        # Keep the user's query as plain search terms; Open Library performs the matching.
        parts.append(query.strip())
    search_term = " AND ".join(parts) if parts else "*:*"

    cache_key = (search_term, sort, page, limit)
    cache_entry = _SEARCH_CACHE.get(cache_key)
    if cache_entry and (time.monotonic() - cache_entry[0]) < _CACHE_TTL_SECONDS:
        payload = cache_entry[1]
    else:
        params = {"q": search_term, "fields": FIELDS, "limit": limit, "page": page}
        if sort == "newest":
            params["sort"] = "new"
        elif sort == "oldest":
            params["sort"] = "old"

        headers = {"User-Agent": settings.openlibrary_user_agent}
        async with httpx.AsyncClient(timeout=12.0, headers=headers, follow_redirects=True) as client:
            response = await client.get(SEARCH_URL, params=params)
            response.raise_for_status()
            payload = response.json()
        _SEARCH_CACHE[cache_key] = (time.monotonic(), payload)

    result_books = []
    for doc in payload.get("docs", []):
        key = doc.get("key")
        title = (doc.get("title") or "").strip()
        if not key or not title or not key.startswith("/works/"):
            continue
        ol_key = key.rsplit("/", 1)[-1]
        book = db.query(Book).filter(Book.openlibrary_key == ol_key).one_or_none()
        authors = doc.get("author_name") or []
        subjects = (doc.get("subject") or [])[:12]
        isbns = (doc.get("isbn") or [])[:5]
        publishers = (doc.get("publisher") or [])[:3]
        if book is None:
            book = Book(
                openlibrary_key=ol_key,
                title=title[:500],
                authors=authors[:8],
                description=short_description(subjects, title, authors, doc.get("first_publish_year")),
                first_publish_year=doc.get("first_publish_year"),
                cover_id=doc.get("cover_i"),
                subjects=subjects,
                isbn=isbns,
                publishers=publishers,
                price_paise=settings.default_book_price_inr * 100,
                stock=settings.default_book_stock,
            )
            db.add(book)
        else:
            # Refresh public bibliographic fields while preserving merchant-managed price and stock.
            book.title = title[:500]
            book.authors = authors[:8]
            if not book.description:
                book.description = short_description(subjects, title, authors, doc.get("first_publish_year"))
            book.first_publish_year = doc.get("first_publish_year")
            book.cover_id = doc.get("cover_i")
            book.subjects = subjects
            book.isbn = isbns
            book.publishers = publishers
        result_books.append(book)

    db.commit()
    for book in result_books:
        db.refresh(book)
    return {"books": result_books, "total": int(payload.get("num_found", payload.get("numFound", 0))), "page": page, "limit": limit}
