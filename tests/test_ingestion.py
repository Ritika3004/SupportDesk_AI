import io

import docx

from tests.conftest import auth, register_company, upload


async def test_upload_txt_becomes_ready_with_chunks(client):
    a = await register_company(client)
    body = ("Our store ships worldwide. " * 300).encode()
    r = await upload(client, a["access_token"], "long.txt", body)
    assert r.status_code == 202
    assert r.json()["status"] == "pending"
    doc = (await client.get(f"/documents/{r.json()['id']}", headers=auth(a["access_token"]))).json()
    assert doc["status"] == "ready"
    assert doc["num_chunks"] >= 2  # ~1200 words => multiple ~500-token chunks


async def test_upload_docx(client):
    a = await register_company(client)
    d = docx.Document()
    d.add_paragraph("Warranty: all kettles have a 3-year warranty.")
    buf = io.BytesIO()
    d.save(buf)
    ctype = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    r = await upload(client, a["access_token"], "warranty.docx", buf.getvalue(), ctype)
    doc = (await client.get(f"/documents/{r.json()['id']}", headers=auth(a["access_token"]))).json()
    assert doc["status"] == "ready"
    hits = (
        await client.post(
            "/documents/search", json={"query": "kettle warranty"}, headers=auth(a["access_token"])
        )
    ).json()
    assert "3-year" in hits[0]["content"]


async def test_corrupt_pdf_marked_failed(client):
    a = await register_company(client)
    r = await upload(
        client, a["access_token"], "broken.pdf", b"%PDF-1.4 garbage", "application/pdf"
    )
    assert r.status_code == 202
    doc = (await client.get(f"/documents/{r.json()['id']}", headers=auth(a["access_token"]))).json()
    assert doc["status"] == "failed"
    assert doc["error"]


async def test_unsupported_type_rejected(client):
    a = await register_company(client)
    r = await upload(client, a["access_token"], "image.png", b"\x89PNG", "image/png")
    assert r.status_code == 415


async def test_only_admin_can_upload(client):
    from tests.conftest import create_user, login

    a = await register_company(client)
    await create_user(client, a["access_token"], f"c@{a['slug']}.com")
    tok = await login(client, a["slug"], f"c@{a['slug']}.com")
    r = await upload(client, tok, "x.txt", b"hello")
    assert r.status_code == 403
