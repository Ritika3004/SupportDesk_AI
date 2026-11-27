"""Demo data: a company, staff + customers, mock orders, and the sample help-center docs."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.core.db import system_session
from app.core.security import hash_password
from app.models import Company, Document, DocumentStatus, Order, User
from app.services.ingestion import process_document

DOCS_DIR = Path(__file__).resolve().parents[2] / "eval" / "docs"
DEMO_PASSWORD = "password123"


@dataclass
class SeededCompany:
    company_id: uuid.UUID
    slug: str
    users: dict[str, uuid.UUID] = field(default_factory=dict)
    documents: dict[str, uuid.UUID] = field(default_factory=dict)


def _orders(company_id: uuid.UUID, alice: uuid.UUID, bob: uuid.UUID) -> list[Order]:
    now = datetime.now(UTC)

    def order(num, customer, status, days_ago, delivered_days_ago=None, final=False, **kw):
        return Order(
            company_id=company_id,
            customer_id=customer,
            order_number=num,
            status=status,
            items=kw.get("items", [{"name": "Trail Runner Shoes", "qty": 1, "price": "89.00"}]),
            total_amount=Decimal(kw.get("total", "89.00")),
            carrier=kw.get("carrier", "UPS" if status != "placed" else None),
            tracking_number=kw.get("tracking", f"1Z{num[-5:]}999" if status != "placed" else None),
            placed_at=now - timedelta(days=days_ago),
            delivered_at=now - timedelta(days=delivered_days_ago) if delivered_days_ago else None,
            final_sale=final,
        )

    return [
        order("ORD-10001", alice, "delivered", 14, 10),
        order(
            "ORD-10002",
            alice,
            "shipped",
            2,
            items=[{"name": "Rain Jacket", "qty": 1}],
            total="129.00",
        ),
        order(
            "ORD-10003",
            alice,
            "delivered",
            70,
            64,
            items=[{"name": "Daypack", "qty": 1}],
            total="59.00",
        ),
        order(
            "ORD-10004", alice, "placed", 0, items=[{"name": "Wool Socks", "qty": 3}], total="36.00"
        ),
        order(
            "ORD-10005",
            alice,
            "delivered",
            8,
            5,
            final=True,
            items=[{"name": "Clearance Fleece", "qty": 1}],
            total="25.00",
        ),
        order(
            "ORD-20001",
            bob,
            "delivered",
            6,
            3,
            items=[{"name": "Hiking Boots", "qty": 1}],
            total="149.00",
        ),
    ]


async def seed_company(
    name: str = "Acme Outfitters",
    slug: str = "acme",
    *,
    with_docs: bool = True,
    docs_dir: Path = DOCS_DIR,
) -> SeededCompany:
    async with system_session() as session:
        existing = (
            await session.execute(select(Company).where(Company.slug == slug))
        ).scalar_one_or_none()
        if existing is not None:
            users = (
                await session.execute(select(User).where(User.company_id == existing.id))
            ).scalars()
            docs = (
                await session.execute(
                    select(Document.id, Document.filename).where(Document.company_id == existing.id)
                )
            ).all()
            return SeededCompany(
                existing.id,
                slug,
                {u.email.split("@")[0]: u.id for u in users},
                {f: i for i, f in docs},
            )

        company = Company(name=name, slug=slug)
        session.add(company)
        await session.flush()
        domain = f"{slug}-demo.com"
        pw = hash_password(DEMO_PASSWORD)
        users = {
            key: User(
                company_id=company.id,
                email=f"{key}@{domain}",
                full_name=key.title(),
                hashed_password=pw,
                role=role,
            )
            for key, role in [
                ("admin", "admin"),
                ("agent", "agent"),
                ("alice", "customer"),
                ("bob", "customer"),
            ]
        }
        session.add_all(users.values())
        await session.flush()
        session.add_all(_orders(company.id, users["alice"].id, users["bob"].id))

        seeded = SeededCompany(company.id, slug, {k: u.id for k, u in users.items()})
        if with_docs:
            for path in sorted(docs_dir.glob("*")):
                if path.suffix.lower() not in {".md", ".txt", ".pdf", ".docx"}:
                    continue
                data = path.read_bytes()
                doc = Document(
                    company_id=company.id,
                    filename=path.name,
                    content_type="text/markdown"
                    if path.suffix == ".md"
                    else "application/octet-stream",
                    size_bytes=len(data),
                    status=DocumentStatus.pending,
                    raw=data,
                    uploaded_by=users["admin"].id,
                )
                session.add(doc)
                await session.flush()
                seeded.documents[path.name] = doc.id
        await session.commit()

    for doc_id in seeded.documents.values():
        await process_document(doc_id)
    return seeded
