# RAG-Ready Docs to Markdown Chunker

Fast, pure-HTTP documentation and webpage crawler built specifically for **AI engineers, RAG pipelines, vector databases (Pinecone, Qdrant, pgvector, OpenAI File Search), and autonomous agents**.

## Why Use This Actor?
- **Clean Markdown output** — automatically strips `<script>`, `<style>`, `<nav>`, `<footer>`, `<header>`, `<aside>`, and `<form>` clutter.
- **Overlapping RAG chunks** — splits cleanly at paragraph/line boundaries with configurable `chunkSizeChars` and `chunkOverlapChars`.
- **Token estimates included** — every chunk ships with `estTokens`, `wordCount`, `headings`, `chunkIndex`, `totalChunks`, and `sourceUrl`.
- **Ultra-low cost** — pure HTTP (no slow browser/Playwright overhead).

## Recommended Apify Store Monetization
- **Pay per event:** `doc-chunk` @ **`$0.002` – `$0.005` per chunk**
