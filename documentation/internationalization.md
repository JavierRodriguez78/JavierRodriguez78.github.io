# Internationalization – English Support

Spanish remains the default language at the existing URLs. British English uses
the `/en/` prefix, with the original filename stems retained for stable pairs.
Hugo generates separate HTML, RSS, search indexes and sitemaps. Both languages
share static assets and the same consent decision on the same origin.

## Translation workflow

1. Write or edit the Spanish article in `content/post/`.
2. Create the adjacent `<stem>.en.md`, preserving dates, author, draft status,
   code fences, commands, shortcodes and images; translate the title, summary,
   headings, prose, alt text and taxonomy labels. Do not copy Spanish aliases or
   explicit Spanish `url` fields into English.
3. Link to the corresponding English article where present; if unavailable,
   clearly indicate the linked page is Spanish. Check diagram labels separately.
4. Review the translation for British English, preservation of technical claims,
   example outputs and source attribution. Keep project names and API symbols
   unchanged. Use consistent terminology.
5. Build with Hugo 0.170.0 and run `python3 scripts/check_i18n.py docs`. Submit a
   PR for human review; no automatic merging or deployment.

## Proposed AI-assisted automation (not enabled)

- A manually dispatched workflow or scheduled check compares Git blob hashes
  of Spanish source to the last reviewed source hash stored in a translation
  manifest. A new or stale English translation opens a review PR.
- An optional translation provider receives only the public article text. Treat
  code, shortcode syntax and URLs as immutable, use a glossary and check
  Markdown structure, link targets and preserved code blocks.
- Provider credentials belong in Actions secrets, never in the repository or
  generated site. Restrict token permissions to the minimum needed. Choose a
  provider and budget separately; avoid calls on unrelated edits.
- CI builds both languages and checks generated output. An editor verifies
  terminology, claims, legal/privacy wording and assets before approval.
- Never overwrite a translator's unreviewed changes or auto-merge.

## Initial rollout status

This first draft adds the multilingual infrastructure, standalone pages,
portfolio and four complete 2021 article translations. The six 2020 articles are translated in the follow-up branch for #5.
The homelab article and six xTaskJS articles remain tracked in #6; translations and any diagram localisation must be completed and
reviewed before releasing the complete English blog. Spanish posts without
translations continue to have a language switch to the English homepage.
