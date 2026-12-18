# Flat Hunt

An automated property search pipeline built on Dagster that searches Rightmove listings and filters them based on commute times using TfL transport data and isochrone analysis. The system extracts property details using LLM models, caches results in SQLite, and sends email notifications for matching properties.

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

The pipeline consists of several connected assets:

- **roads_shapefile** - Loads OSM road network data
- **tfl_network_topology** - Fetches TfL transport network
- **roads & transport** - Processes geographic and transport data
- **roads_and_transport** - Combined transport graph for routing
- **isochrone_intersection** - Calculates reachable areas from your locations
- **candidate_properties** - Searches Rightmove for matching criteria
- **matched_property_ids** - Filters candidates by commute time
- **enriched_properties** - Extracts details using LLM
- **notified_properties** - Sends email notifications for new matches

Runs are triggered daily via schedule, with additional automatic runs when the transport graph is updated.
