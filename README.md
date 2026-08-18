# resume-post-pipeline

Resume in, LinkedIn post out. Gemini reads the CV, a web search finds a real
photograph of the work it describes, Gemini looks at that photograph alongside
the CV and writes the post, and Gathos optionally renders the final asset.

    .venv/Scripts/python main.py path/to/resume.pdf
    .venv/Scripts/python main.py path/to/resume.pdf --render
    .venv/Scripts/python -m pytest tests/ -q

## Stages

| # | Module | Does |
|---|--------|------|
| 1 | `agents/resume_parser.py` | Gemini -> domain, skills, achievements, **a photographable scene** |
| 2 | `agents/image_searcher.py` | Tavily search, licence filter, download to `assets/downloads/` |
| 3 | `database.py` | four tables, written stage by stage |
| 4 | `agents/post_generator.py` | Gemini multi-modal: photo + CV -> art direction + caption |
| 5 | `agents/image_generator.py` | **redraws the photo** as an original, text-free 4:5 image |

`services/gathos_client.py` is kept for text-to-image but is no longer stage 5's
default: `GATHOS_I2I_API_KEY` is unset and the sibling app records that route as
"flaky across their instances", so the reference path runs on Gemini, which needs
no additional key.

Stages 2 and 5 may fail without ending the run. An image is an enhancement; the
post is the deliverable.

## Known limitation: the photo hit rate

Tavily searches the whole web, so its "images" include product screenshots and
watermarked stock. The first live run of the equivalent path returned a Datadog
screenshot, then an istockphoto preview, then a shutterstock preview — none of
them publishable.

`agents/image_searcher.py` therefore accepts a photo only from a freely-licensed
host and rejects any URL naming a watermarking library. **Measured hit rate on
generic queries: about 2 in 6.** The rest fall through and the post is written
text-only, which is the correct trade — a post that is safe to publish beats a
photograph of unknown provenance.

A direct Pexels or Unsplash API call would hit near 100% under an explicit
commercial licence. The module's shape — search, filter, download, fall through —
is already what that swap needs.

## Why the photo is redrawn rather than published

The searched photo is used as a REFERENCE, never posted directly. A live example:
the Unsplash result for "person typing on a laptop at a desk" is well composed,
but its screen is full of German invoicing UI ("Rechnung bearbeiten", "Kunde",
"Artikel"), there is a visible laptop logo, and it is 4:3 landscape.

Handing it back to Gemini as a reference produced the same composition — over the
shoulder, hands on the keyboard, plant to the left — with the editor abstracted
into colour blocks, no readable text, no logo, at 4:5. Original, publishable, and
the right shape for the feed.

That also removes the licence question entirely: nothing downloaded is published.

## Configuration

`.env`, gitignored:

    GEMINI_API_KEY=
    TAVILY_API_KEY=
    GATHOS_IMAGE_API_KEY=
    GATHOS_BASE_URL=https://gathos.com/api/v1
    DATABASE_URL=sqlite:///pipeline.db
