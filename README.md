# Flat Hunt

An automated property search pipeline built on Dagster that finds Rightmove and Zoopla listings and filters them based on commute times using TfL transport data and isochrone analysis. The system extracts property details using LLM models, caches results in SQLite, and sends email notifications for matching properties.

## Features

* **Automated daily searches** - Scheduled Dagster pipeline runs daily to find new properties
* **Commute filtering** - Filters properties by maximum commute duration to your locations using TfL data and isochrone analysis
* **Property details extraction** - Automatically extracts and structures property information from descriptions using Claude
* **Smart caching** - SQLite-based caching to avoid redundant processing and API calls
* **Email notifications** - Sends notifications for newly matched properties
* **Transport analysis** - Integrates TfL Open Data for accurate commute calculations
* **Streamlit dashboard** - Optional web dashboard for viewing and exploring results

## Setup

### Requirements

- Python 3.12+
- A TfL API key (free from [TfL Open Data](https://tfl.gov.uk/info-for-developers/))
- An Anthropic API key (for extracting property details with Claude)
- A mailbox reachable over IMAP that receives Rightmove and Zoopla property alerts, and SMTP credentials for sending notifications
- (Optional) OSM shapefile for London road networks

### Installation

1. Clone the repository and install dependencies:
```bash
uv sync
```

2. Create a `.env` file with your secrets (see `.env.example`):
```bash
FLATHUNT__TFL_API_KEY=your_tfl_api_key
ANTHROPIC_API_KEY=your_anthropic_api_key
```

3. Create `resources.yaml` in the repository root with your search parameters. It is gitignored because it holds personal data, and Dagster will not load without it:
```yaml
cache:
  data_dir: cache
queries:
  queries:
    - lon: -0.1299217
      lat: 51.5194938
      max_duration: 30  # Maximum commute time in minutes
smtp:
  to_addresses:
    - your-email@example.com
search_criteria:
  channel: BUY
  min_budget: 400000
  max_budget: 775000
  has_floorplans: true
  has_images: true
  min_square_meters: 75.0
```
An optional `zoopla:` block (`page_load_timeout_ms`, `data_ready_timeout_ms`) raises the Playwright timeouts on slow hardware.

## Running the Pipeline

### Start Dagster UI for development:
```bash
task dagster
```
Then visit `http://localhost:3000` to view and trigger asset runs.

### Start Streamlit dashboard:
```bash
task streamlit
```

### Run the complete pipeline once:
```bash
dagster job execute -m flathunt.definitions -j flathunt
```

### Deploy to a Raspberry Pi:
```bash
task deploy-pi
```
Builds the image on the Pi and runs Dagster there from `docker-compose.pi.yml`. See `scripts/deploy_pi.sh` for the first-time `--cutover` migration.

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `FLATHUNT__TFL_API_KEY` | Yes | TfL Open Data API key |
| `ANTHROPIC_API_KEY` | Yes | Anthropic API key for Claude extraction |
| `FLATHUNT__IMAP_HOST`, `FLATHUNT__IMAP_USERNAME`, `FLATHUNT__IMAP_PASSWORD` | Yes | Mailbox the property-alert sensors read |
| `FLATHUNT__SMTP_HOST`, `FLATHUNT__SMTP_USERNAME`, `FLATHUNT__SMTP_PASSWORD`, `FLATHUNT__SMTP_FROM` | Yes | SMTP settings for email notifications |
| `FLATHUNT__DAILY_CRON` | No | Cron schedule for pipeline (default: `0 22 * * *` - 10pm daily) |
| `FLATHUNT_ROADS_FILE_PATH` | No | Path to OSM shapefile for road network |
| `FLATHUNT__QUERIES` | No | Commute destinations for the Streamlit dashboard, as JSON `[[lon, lat, max_minutes], ...]` |
| `FLATHUNT__STREAMLIT_*` | No | Streamlit server configuration |

## Architecture

One pipeline finds, filters and emails listings. Sites are interchangeable sources that feed it: whatever a site provides is converted to the same `Listing` model, and the same rules then apply to every listing. In those rules an unknown value never excludes a listing.

### The flow

| Step | What happens | Rightmove search | Rightmove emails | Zoopla emails |
|------|--------------|------------------|------------------|---------------|
| Find | Search the reachable area, or parse the site's alert emails | `candidate_properties` | `rightmove_property_alerts` | `zoopla_property_alerts` |
| Read | Fetch each listing's advert page | `rightmove_property_details`, after Commute | `rightmove_email_property_details` | `zoopla_enriched_properties` |
| Filter | Convert to `Listing` and apply the cheap filters | `candidate_properties` | `rightmove_email_candidate_properties` | `zoopla_candidate_properties` |
| Commute | Keep listings within the TfL journey limits | `matched_property_ids` | `rightmove_email_matched_ids` | `zoopla_matched_ids` |
| Extract | Let Claude read what the page does not state from its floor plans and description | `extracted_attributes` | `rightmove_email_extracted_attributes` | `zoopla_extracted_attributes` |
| Match | Merge everything and filter again | `matched_properties` | `rightmove_email_matched_properties` | `zoopla_matched_properties` |
| Notify | Email the listings nobody has been told about yet | `notified_properties` | `rightmove_notified_properties` | `zoopla_notified_properties` |

The two email columns are one pipeline, built for each site by `flathunt/defs/alert_pipeline.py` from the site's `AlertSource`: its names, its alert-email parser, its conversion to `Listing` and what to extract. Only the Read asset is the site's own. Rightmove also has `rightmove_enriched_properties`, a record of every listing before any filter, which no other asset reads.

The reachable area comes from the `network_data` assets. `roads` and `transport` turn the OSM shapefile (`roads_shapefile`) and the TfL network (`tfl_network_topology`) into graphs, `roads_and_transport` joins them, and `isochrone_intersection` is the area within reach of every destination.

The email jobs (`zoopla`, `rightmove_email`) start when an alert email arrives. The `flathunt` job runs everything daily and after the transport graph is rebuilt. Asset checks on the email pipelines email the owner when a site changes its emails or pages and the parser stops reading them.

### The code

| Package | Contents |
|---------|----------|
| `flathunt.listings` | The `Listing` model, size parsing, the filter rules, the final step and the report on how completely pages were read |
| `flathunt.sources` | One package per site with all that is particular to it: converting to `Listing`, fetching advert pages, what to extract, and Rightmove's map search. Also the alert inbox they share |
| `flathunt.commute` | The transport graph, isochrones, coordinates, TfL journey times and commute matching |
| `flathunt.extraction` | Claude's prompts, batch requests, answers and their caches |
| `flathunt.storage` | The SQLite cache, the record of emailed listings and the parse guard's ledger |
| `flathunt.defs` | The Dagster assets, checks, sensors and resources, which call the packages above. `alert_pipeline.py` holds what all alert-email sites share, `zoopla.py` and `rightmove_email.py` what each adds, and `rightmove_search` the search |
| `flathunt.ui` | The Streamlit dashboard |
| `rightmove`, `zoopla`, `tfl` | Clients and parsers for each site and API, which know nothing about Flathunt |

`flathunt.definitions` is the Dagster entry point. `flathunt/graph.py` only keeps graphs saved by older versions loadable.

### Adding a site

1. Add a top-level package that parses the site's alert emails and fetches its advert pages, and list it under `python-packages` in `pyproject.toml`.
2. Add `flathunt/sources/<site>/` with the conversion to `Listing`, the page fetching and the extraction input. Add the site to `Source` and `SITE_NAMES` in `flathunt/listings/model.py`.
3. Add `flathunt/defs/<site>.py`, using `flathunt/defs/zoopla.py` as the model. It holds the site's `AlertSource`, with a cache prefix of its own for extraction results, and the asset that fetches its advert pages. `build_alert_pipeline` makes the sensor, the other assets and the checks from them.
4. Add the pipeline to `alert_pipelines` in `flathunt/definitions.py`, which also gives it a job, and the job's name to `_PIPELINES` in `scripts/unmark_failed_email_runs.py`.

The filters, commute matching, extraction and notification need no changes.
