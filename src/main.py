"""Apify Actor entrypoint (supports --local CLI test without apify SDK)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .chunker import crawl_and_chunk


async def main() -> None:
    if "--local" in sys.argv:
        sample = {
            "startUrls": ["https://docs.python.org/3/tutorial/introduction.html"],
            "maxPages": 2,
            "sameDomainOnly": True,
            "chunkSizeChars": 1600,
            "chunkOverlapChars": 150,
        }
        chunks = crawl_and_chunk(sample)
        out = Path(__file__).resolve().parent.parent / "local_test_output.json"
        out.write_text(json.dumps(chunks, indent=2), encoding="utf-8")
        print(f"[local] Saved {len(chunks)} chunks -> {out}")
        if chunks:
            print(f"[local] Sample: '{chunks[0]['title']}' | Chunk 1/{chunks[0]['totalChunks']} | ~{chunks[0]['estTokens']} tokens")
        return

    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        Actor.log.info(f"Starting RAG Docs to Markdown Chunker with input: {actor_input}")
        chunks = crawl_and_chunk(actor_input)
        Actor.log.info(f"Generated {len(chunks)} clean RAG chunks — pushing to dataset.")
        for ch in chunks:
            await Actor.push_data(ch)
            if hasattr(Actor, "charge"):
                try:
                    await Actor.charge(event_name="doc-chunk", count=1)
                except Exception:  # noqa: BLE001
                    pass
