"""Seed demo data:  python -m scripts.seed

Creates company `acme` (with help-center docs + mock orders) and `globex` (empty KB),
each with admin@, agent@, alice@, bob@<slug>-demo.com / password123.
"""

import asyncio

from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.logging import configure_logging
from app.services.seed import DEMO_PASSWORD, seed_company


async def main() -> None:
    configure_logging(get_settings().log_level)
    try:
        acme = await seed_company("Acme Outfitters", "acme")
        globex = await seed_company("Globex Corp", "globex", with_docs=False)
    finally:
        await dispose_engine()
    for c in (acme, globex):
        print(f"company={c.slug} id={c.company_id} docs={len(c.documents)}")
        for key in c.users:
            print(
                f"  login: company_slug={c.slug} email={key}@{c.slug}-demo.com password={DEMO_PASSWORD}"
            )


if __name__ == "__main__":
    asyncio.run(main())
