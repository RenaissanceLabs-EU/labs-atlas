# Open Labs Atlas

A world map and directory of independent AI labs committed to open source, by [Renaissance Labs](https://renaissancelabs.eu). Live at https://labs.renaissancelabs.eu.

It is a static site: plain HTML, CSS and a little JavaScript, with the map drawn client side (d3 and a world atlas, vendored in `assets/vendor/`). There is no backend.

## Layout

- `data/regions/*.json`: researched lab records, one array per region.
- `data/patches/*.json`: corrections and editorial layers merged on top by id (later layers win: enrichment, editorial, thin-page pass, curation). `{"id": "...", "_remove": true}` hides a lab; `notice` adds a short update banner.
- `tools/build.py`: merges the data and writes `index.html`, `labs/<slug>/index.html`, `about/`, `data/labs.json`, `labs.csv`, `sitemap.xml`, `llms.txt`.
- `tools/fetch_logos.py`: downloads each lab's GitHub or Hugging Face avatar into `assets/logos/` (monogram fallback when there is none).

## Build

```bash
python3 tools/fetch_logos.py   # optional, macOS (uses sips)
python3 tools/build.py
python3 -m http.server 8790    # preview
```

## Inclusion and corrections

A lab is listed when it works on AI models, data, tooling or infrastructure and has a public record of releasing open weights, code or data. Independence from big tech is the default rule, with a clearly labelled exception for large companies that release a lot openly. Only channels the lab publishes itself are shown. To add, correct or remove a lab, open an issue or tell us on [Discord](https://discord.gg/6JUezWZbAm).

## Licence

Code: MIT. Lab data in `data/` and `labs.csv`: CC BY 4.0, please credit "Open Labs Atlas by Renaissance Labs". Logos belong to their respective organisations and are shown to identify them.

## Updates feed

GitHub Pages serves `/stream.xml` (RSS) and `/stream.json` (JSON).
The Pages workflow rebuilds the feed every four hours, on pushes to main,
and after the weekly Atlas refresh. Each item carries the lab's Atlas ID.

Run a local snapshot build with
`python3 tools/feed/build_feed.py --offline --output /tmp/atlas-stream`.
Add explicit lab blog, video, or release sources in `tools/feed/sources.json`.

The iOS Highlights feed uses the editorial entries in `tools/feed/highlights.json`.
Add a source URL, Atlas ID, publication date, headline and an original summary
that explains the concrete change or finding. Read the source first and keep
experimental results scoped to what was measured. Automated items remain
available in All updates. The scheduled refresh publishes the editorial file
alongside the raw feed, and recent highlights stay eligible for 45 days.

For You also draws from Hugging Face Daily Papers. This source adds links to
the original arXiv records, community vote counts and whether a code or
project link was supplied. The app uses those signals to rank candidates.
Editorial summaries still come from the Highlights file.

The Renaissance Labs Briefing also automatically writes short model and data
release notes from public Hugging Face repository metadata. The existing
four-hour workflow checks recent first-party Atlas publications, confirms a
supported license and actual weight or data files in a public repository
revision, and accepts up to two qualifying items per publication day.
Release notes use the task, parameter count or dataset size from verified
metadata. Research claims still go through the reviewed Highlights file.

The engineering feeds in `tools/feed/sources.json` watch vLLM and PyTorch
directly. Reviewed engineering stories should state what changed, what was
measured (with the hardware, workload, or baseline), and any condition
that materially changes how the result should be interpreted.

## Research connections

The source of truth is `data/relationships.json`. One record describes one documented
use of a named work. The upstream ID identifies its source, and the downstream ID
identifies the user or release publisher. For hosted work, name the publisher and
credit the actual team in the claim. Check both identities against the lab profiles.
Shared affiliations, bare citations, dependencies of dependencies and benchmark
comparisons alone do not qualify. Review new entries manually.

Pin a public GitHub or Hugging Face README to a full commit and line range, or
an arXiv PDF to a version and page. Record the SHA-256 of the UTF-8 passage after
collapsing whitespace with Python's `" ".join(text.split())`. PDF pages use Poppler
pdftotext default output, counted from the first PDF page. Extraction changes can
require manual review. A matching fingerprint confirms the passage, not its interpretation.

Run `python3 tools/check_relationships.py` with curl and pdftotext to recheck the
public sources. Run `python3 tools/test_relationships.py` for offline checks and
`python3 tools/build.py` to regenerate the directory and both sides of each claim.
The build validates the schema offline. Commit generated HTML along with the data.

### Discovery and review

The Connections page renders a directed network from the same reviewed rows as the list.
An arrow can represent multiple works. Selecting a lab filters the list and the graph.
Everyone in the Atlas can be selected. A lab with no documented reuse has an empty result.

Run these from the repository root with Python 3, curl, Poppler and authenticated GitHub CLI.

    python3 tools/discover_relationships.py --refresh
    python3 tools/reuse_candidates.py
    python3 tools/test_relationships.py
    python3 tools/check_relationships.py

Omit --refresh to resume from cache. Pass hf, gh or papers to restrict discovery.
The Tuesday GitHub Actions workflow runs on a clean checkout and exports only the
review files. It cannot change the site. Its evidence check fails on missing sources or
changed passages. Investigate extraction differences across Poppler versions manually.

The scanner visits up to 100 models by downloads per Hugging Face account, up to three
highlighted GitHub repositories (or recent public non-forks when highlights are absent),
and the arXiv papers attached to profiles. Non-arXiv papers and unlisted accounts are
outside this scan. Local results are under data/cache/reuse and ignored by Git.

- coverage.json has counts by lab. Zero can mean no public material or failed retrieval.
  Check missing.json for failed fetches. Copy coverage.json to data/reuse-coverage.json
  only after reviewing the run. Papers attached to several profiles count once per profile.
- candidates.json contains possible links. For models the fields are channel, source lab,
  downstream lab, metadata field, referenced work, model, revision. The queue retains one
  example per pair and field. For papers and code the last three fields are source ID,
  page or line, and the surrounding text. These are leads, including false positives.
- confirmed.json contains model card proposals where both account IDs match the Atlas,
  the upstream model ID resolves and the pinned base_model field names that exact work.
  Check for duplicates and misleading account attribution before adding a proposal.
- For GitHub and arXiv, inspect the original passage, the author affiliations, repository
  ownership and forks. Confirm the team actually used the work. Pin the version and
  write the narrowly supported claim. Never infer training from a datasets tag.

Keep cached texts and review files out of the public tree. Only approved records belong
in data/relationships.json. Rebuild after review. Evidence fingerprints verify source
passages, while domain and ownership judgments remain editorial.

### Follow-up on unconnected labs

Run `python3 tools/deep_reuse.py` after the initial scan. It selects only labs missing
from both endpoints of the current reviewed file. Per account it samples up to 500
model records, eight full model cards and ten non-fork public project READMEs from
the most recently pushed 100 repositories. It also checks up to four top repositories
for dependency declarations. Review leads are written to data/cache/reuse/deep/review.json.
The scan reuses local files. CI starts clean and includes this queue in the review artifact.
The original deeper review also inspected linked papers and selected Python imports.

Classify a package listing as Dependency and an illustrative snippet as Usage example.
Use Code for a direct implementation with a cited path or explicit description.
Citations may also point to a pinned GitHub Python file or dependency manifest.
Coverage counts for the follow-up are separate from the initial counts because the
two scans overlap. Preserve the follow_up objects when refreshing the initial counts.

### Open Research Stack

The directory at `/stack/` and lab cards use the same index in
`tools/research_stack.py`. Add curated entries to `data/stack.tsv`. An exact
work name or reviewed alias maps a relationship to its downstream lab.
Model ancestry, project ownership and name similarity do not establish use.

For projects outside the lab graph, add a scoped claim to
`data/stack-evidence.json` with a pinned source, passage locator and SHA-256
using the same normalization as the relationship records. Check each passage
manually for the named project and lab. Keep examples and package requirements
distinct from experiments. The scheduled relationship audit checks both files.
Run `python3 tools/test_relationships.py`, `python3 tools/check_relationships.py`
and `python3 tools/build.py` to validate and publish generated pages locally.

Stack marks are served locally. `data/stack-icons.json` maps each entry to
its project artwork or organization logo and records the source. When there
is no appropriate mark, the renderer uses a monogram. Logos are for
identification only and carry no evidence of use or endorsement.
