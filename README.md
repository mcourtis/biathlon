# Biathlon CLI

A CLI to explore data from the IBU biathlon results API at [biathlonresults.com].

No external dependencies - pure Python standard library.

The IBU data API requires a public API key for data requests. The CLI discovers
the current key from the biathlonresults.com frontend automatically. If the
site changes how that key is published, you can provide it explicitly:

```bash
export BIATHLONRESULTS_API_KEY="your-api-key"
```

## Installation

### From PyPI

```bash
pip install biathlon
```

### From source

```bash
git clone https://github.com/thbtmntgn/biathlon.git
cd biathlon
pip install .
```

### For development

```bash
git clone https://github.com/thbtmntgn/biathlon.git
cd biathlon
pip install -e .
```

## Releases

CI runs on every push and pull request to `main`. PRs test Python 3.9 and 3.13;
the full Python 3.9-3.13 matrix runs weekly and on manual dispatch.
Publishing to PyPI and creating a GitHub release only happen when a version tag is pushed.

Create a release:

```bash
git tag v1.5.0
git push origin v1.5.0
```

Version numbers are derived dynamically from Git tags via `setuptools-scm`.

PyPI publishing uses GitHub Actions trusted publishing (`id-token: write`), so the
project must be configured as a trusted publisher on PyPI.

## Usage

List available seasons:

```bash
biathlon seasons
```

List World Cup events from the current season:

```bash
biathlon events
```

List World Cup events for a specific season:

```bash
biathlon events --season 2425
```

List IBU Cup events for the current season:

```bash
biathlon events --level 2
```

List events with their races for the current season World Cup:

```bash
biathlon events --races
```

List sprint races for a specific season:

```bash
biathlon events --season 2425 --races --discipline sprint
```

Show results for the most recent World Cup race:

```bash
biathlon results
```

Show results for a specific race id:

```bash
biathlon results --race BT2526SWRLCP01SWSP
```

Show detailed split times for a race:

```bash
biathlon results --race BT2526SWRLCP03SMMS --detail
```

Show World Cup total standings (women, current season by default):

```bash
biathlon standings
```

Show men sprint standings for season 2425:

```bash
biathlon standings --season 2425 --men --sort sprint
```

Show country standings (Nations Cup + Relay points):

```bash
biathlon standings --country
biathlon standings --country --sort women-relay
biathlon standings --country --sort women-nations
```

Show athlete information:

```bash
biathlon athlete info --search "boe johannes"
biathlon athlete id --search "boe"
biathlon athlete results --id BTFRA12305199301
```

Show medal standings:

```bash
biathlon ceremony
biathlon ceremony --athlete
```

Show achievements medal tables:

```bash
biathlon achievements
biathlon achievements --men
biathlon achievements --country
biathlon achievements --nationality FRA
biathlon achievements --olympics
biathlon achievements --world --season all
```

Cumulate season statistics:

```bash
biathlon cumulate results
biathlon cumulate ski
biathlon cumulate pursuit
biathlon cumulate course
biathlon cumulate range
biathlon cumulate shooting
biathlon cumulate miss
biathlon cumulate penalty
biathlon cumulate remontada --men
biathlon cumulate cleansheet
biathlon cumulate cleansheet --sort percentage
```

Shooting accuracy:

```bash
biathlon shooting
biathlon shooting --men
biathlon shooting --race BT2526SWRLCP01SWSP
biathlon shooting --season 2425
biathlon shooting --include-relay all
biathlon shooting --sort hit-pct --min 50 --limit 30
```

## Visualisation reports

The dependency-free visualization layer can produce an athlete profile as a
single HTML file. It includes top individual results, latest results,
discipline specialties, a season calendar, placing trends, and optional
head-to-head metrics:

```python
from biathlon.visualization import compare_athletes, profile_from_api, render_html

first = profile_from_api("BTFRA12305199301", season="2526")
second = profile_from_api("BTNOR12305199301", season="2526")
render_html(first, "site/athlete.html", compare_athletes(first, second))
```

The generated file is self-contained and can be opened locally or committed to
GitHub Pages. Ski speed is normalized from course rank and field size to a
0-100 score, with higher scores indicating faster skiing; missing historical
course analytics remain blank rather than being treated as zero. For a richer
application, the same normalized profile objects can later feed a
framework-based renderer without changing API access or metric calculations.

Generate a current-season top-25 ranking demo from the IBU standings and form
calculations. Only published athlete HTML pages are included in its static
search index:

```bash
python3 -m biathlon.visualization.ranking
```

This writes `site/rankings-demo.html` with official standings, result/course/
shooting/combined form views, men/women switching, and search limited to
available static profile pages. The static landing page includes a top-five
standings preview and featured athletes. Athlete HTML pages are stored under
`site/profiles/`; static search does not create profiles for arbitrary athletes.

### Dynamic athlete search

GitHub Pages can host the visualization frontend, but it cannot run the Python
profile service. Run the small backend separately and point generated pages at
it:

```bash
BIATHLON_PUBLIC_BASE_URL=https://profiles.example.com \
BIATHLON_ALLOWED_ORIGIN=https://your-user.github.io \
biathlon-profile-server
```

The service exposes `/api/athletes?q=...`, `/api/profiles/{ibu_id}`, and
`/profile/{ibu_id}`. It reuses the IBU adapter, keeps the API key server-side,
and caches enriched profiles in memory. For local development, run it on
`http://127.0.0.1:8000` and pass `profile_endpoint="http://127.0.0.1:8000/api/athletes"`
to `render_html`.

### GitHub Pages deployment

The static site is built and deployed by `.github/workflows/pages.yml`. It runs
after pushes to `main`, every Monday morning, or manually from GitHub Actions.
The build refreshes the selective standings/profile cache, generates the
rankings page and validates all JSON before publishing `site/` to GitHub Pages.

Set the optional `BIATHLONRESULTS_API_KEY` repository secret if automatic key
discovery is unavailable. To build and validate locally using the existing
cache without making API requests:

```bash
python scripts/build_site.py --skip-refresh
```

Athlete form (course time ranks and shooting across recent races):

```bash
biathlon form
biathlon form --men
biathlon form --startlist
biathlon form --season --top 10
biathlon form --nat FRA,NOR
```

Season, event and race briefs (preevent agenda + standings snapshot, startlist analysis, post-race recap):

```bash
biathlon brief preseason
biathlon brief postseason
biathlon brief preevent
biathlon brief postevent
biathlon brief startlist
biathlon brief postrace
```

Run without installing:

```bash
python -m biathlon.cli seasons
```

Output formats:

```bash
biathlon results --format tsv
biathlon results --format markdown
```

## License

MIT

[biathlonresults.com]: https://biathlonresults.com
