"""Evaluate retrieval and answer quality against the golden set.

    python -m eval.run_eval                       # retrieval metrics only (no API key)
    python -m eval.run_eval --answers             # + answer correctness & citations (uses LLM_PROVIDER)
    python -m eval.run_eval --answers --limit 10  # quick smoke run

Each "config" is one retrieval variant, so the output table shows the effect of each
change, e.g. vector-only -> hybrid -> hybrid + re-rank.
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings
from app.core.db import dispose_engine, tenant_session
from app.services.llm import ResilientLLM, build_llm
from app.services.prompts import build_user_turn, extract_citations, is_idk, system_prompt
from app.services.rerank import build_reranker
from app.services.retrieval import retrieve
from app.services.seed import seed_company
from app.services.text import content_words

HERE = Path(__file__).parent
GOLDEN = HERE / "golden_set.jsonl"
RESULTS = HERE / "results"

CONFIGS = {
    "v1-vector": {"hybrid": False, "reranker": "none"},
    "v2-hybrid": {"hybrid": True, "reranker": "none"},
    "v3-hybrid-rerank": {"hybrid": True, "reranker": None},  # None => settings.reranker
}

JUDGE_SYSTEM = """You grade a customer-support bot's answer against a reference answer.
Mark it correct if it states the same key facts as the reference (numbers, yes/no, conditions) and does not contradict it. Extra correct detail is fine. Wording does not matter.
If the reference is "I don't know", the answer is correct only if the bot declines to answer because the information isn't available.
Reply with only a JSON object: {"correct": true|false, "reason": "<one sentence>"}"""


@dataclass
class Row:
    id: str
    question: str
    answerable: bool
    sources: list[str]
    retrieved: list[str] = field(default_factory=list)
    hit: bool | None = None
    hit1: bool | None = None
    rr: float | None = None
    answer: str | None = None
    cited: list[str] = field(default_factory=list)
    correct: bool | None = None
    citation_ok: bool | None = None
    judge_reason: str | None = None


def load_golden(limit: int | None) -> list[dict]:
    rows = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    return rows[:limit] if limit else rows


def heuristic_judge(expected: str, answer: str, answerable: bool) -> tuple[bool, str]:
    if not answerable:
        return is_idk(answer), "idk check"
    if is_idk(answer):
        return False, "bot said I don't know"
    exp, got = content_words(expected), content_words(answer)
    nums = set(re.findall(r"\d+(?:\.\d+)?", expected))
    nums_ok = nums <= set(re.findall(r"\d+(?:\.\d+)?", answer))
    overlap = len(exp & got) / max(len(exp), 1)
    return (nums_ok and overlap >= 0.4), f"overlap={overlap:.2f} nums_ok={nums_ok}"


async def llm_judge(judge: ResilientLLM, q: str, expected: str, answer: str) -> tuple[bool, str]:
    prompt = (
        f"<question>{q}</question>\n<reference>{expected}</reference>\n"
        f"<bot_answer>{answer}</bot_answer>"
    )
    resp = await judge.complete(
        system=JUDGE_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=1024,
        model=get_settings().judge_model or get_settings().llm_model,
    )
    m = re.search(r"\{.*\}", resp.text, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
        return bool(data.get("correct")), str(data.get("reason", ""))
    except json.JSONDecodeError:
        return False, f"unparseable judge output: {resp.text[:100]}"


async def evaluate_config(
    name: str,
    cfg: dict,
    golden: list[dict],
    company_id: uuid.UUID,
    company_name: str,
    llm: ResilientLLM | None,
    judge: ResilientLLM | None,
    k: int,
) -> list[Row]:
    reranker = build_reranker(cfg["reranker"] or get_settings().reranker)
    rows: list[Row] = []
    sem = asyncio.Semaphore(4)

    async def one(item: dict) -> Row:
        row = Row(item["id"], item["question"], item.get("answerable", True), item["sources"])
        async with sem, tenant_session(company_id) as s:
            chunks = await retrieve(
                s, company_id, row.question, top_k=k, hybrid=cfg["hybrid"], reranker=reranker
            )
        row.retrieved = [c.filename for c in chunks]
        if row.answerable:
            ranks = [i for i, f in enumerate(row.retrieved, 1) if f in row.sources]
            row.hit = bool(ranks)
            row.hit1 = bool(ranks) and ranks[0] == 1
            row.rr = 1 / ranks[0] if ranks else 0.0
        if llm is None:
            return row
        async with sem:
            resp = await llm.complete(
                system=system_prompt(company_name),
                messages=[
                    {"role": "user", "content": build_user_turn(row.question, chunks, False)}
                ],
            )
        row.answer = resp.text
        row.cited = sorted({c["filename"] for c in extract_citations(resp.text, chunks)})
        if judge is None:
            row.correct, row.judge_reason = heuristic_judge(
                item["expected_answer"], resp.text, row.answerable
            )
        else:
            async with sem:
                row.correct, row.judge_reason = await llm_judge(
                    judge, row.question, item["expected_answer"], resp.text
                )
        if row.answerable:
            row.citation_ok = bool(row.cited) and set(row.cited) <= set(row.sources)
        else:
            row.citation_ok = is_idk(resp.text) and not row.cited
        return row

    rows = await asyncio.gather(*(one(item) for item in golden))
    print(f"  {name}: done", file=sys.stderr)
    return list(rows)


def summarize(rows: list[Row]) -> dict:
    ans = [r for r in rows if r.answerable]
    out = {
        "n": len(rows),
        "hit@1": sum(r.hit1 for r in ans) / len(ans) if ans else None,
        "retrieval_hit_rate": sum(r.hit for r in ans) / len(ans) if ans else None,
        "mrr": sum(r.rr for r in ans) / len(ans) if ans else None,
    }
    if rows and rows[0].answer is not None:
        out["answer_correct"] = sum(bool(r.correct) for r in rows) / len(rows)
        out["citation_accuracy"] = sum(bool(r.citation_ok) for r in rows) / len(rows)
        unans = [r for r in rows if not r.answerable]
        out["idk_accuracy"] = (sum(bool(r.correct) for r in unans) / len(unans)) if unans else None
    return out


def to_markdown(summary: dict[str, dict], meta: dict) -> str:
    pct = lambda v: "-" if v is None else f"{v * 100:.1f}%"  # noqa: E731
    cols = [
        "hit@1",
        "retrieval_hit_rate",
        "mrr",
        "answer_correct",
        "citation_accuracy",
        "idk_accuracy",
    ]
    lines = [
        f"### SupportDesk eval - {meta['timestamp']}",
        f"LLM: `{meta['llm']}` | judge: `{meta['judge']}` | embeddings: `{meta['embeddings']}` "
        f"| retrieval_hit_rate = hit@{meta['k']} | questions: {meta['n']}",
        "",
        "| config | " + " | ".join(cols) + " |",
        "|---|" + "---|" * len(cols),
    ]
    for name, s in summary.items():
        vals = [
            pct(s.get(c)) if c != "mrr" else ("-" if s.get(c) is None else f"{s[c]:.3f}")
            for c in cols
        ]
        lines.append(f"| {name} | " + " | ".join(vals) + " |")
    return "\n".join(lines)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", action="store_true", help="also generate + judge answers")
    ap.add_argument("--configs", nargs="*", default=list(CONFIGS))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--min-hit-rate", type=float, default=0.0, help="fail if best config is below")
    args = ap.parse_args()

    s = get_settings()
    golden = load_golden(args.limit)
    slug = f"eval-{uuid.uuid4().hex[:8]}"
    print(f"Seeding eval company {slug} ...", file=sys.stderr)
    t0 = time.time()
    try:
        seeded = await seed_company("Acme Outfitters", slug)
        llm = build_llm() if args.answers else None
        judge = build_llm() if (args.answers and s.llm_provider != "fake") else None
        results: dict[str, list[Row]] = {}
        for name in args.configs:
            results[name] = await evaluate_config(
                name,
                CONFIGS[name],
                golden,
                seeded.company_id,
                "Acme Outfitters",
                llm,
                judge,
                args.k,
            )
    finally:
        await dispose_engine()

    summary = {name: summarize(rows) for name, rows in results.items()}
    meta = {
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "llm": (s.llm_provider if s.llm_provider == "fake" else s.llm_model)
        if args.answers
        else "n/a",
        "judge": ("heuristic" if judge is None else (s.judge_model or s.llm_model))
        if args.answers
        else "n/a",
        "embeddings": s.embedding_provider,
        "k": args.k,
        "n": len(golden),
        "seconds": round(time.time() - t0, 1),
    }
    md = to_markdown(summary, meta)
    print(md)

    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    (RESULTS / f"eval-{stamp}.json").write_text(
        json.dumps(
            {
                "meta": meta,
                "summary": summary,
                "rows": {n: [r.__dict__ for r in rows] for n, rows in results.items()},
            },
            indent=2,
        )
    )
    (RESULTS / f"eval-{stamp}.md").write_text(md + "\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(md + "\n")

    best = max((v["retrieval_hit_rate"] or 0) for v in summary.values())
    if best < args.min_hit_rate:
        print(f"FAIL: best retrieval hit rate {best:.2f} < {args.min_hit_rate}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
