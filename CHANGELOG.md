# CHANGELOG

<!-- version list -->

## v0.22.1 (2026-12-19)

### Bug Fixes

- Name only what an unread advert left unchecked
  ([#40](https://github.com/cemlyn007/flathunt/pull/40),
  [`bf00cbd`](https://github.com/cemlyn007/flathunt/commit/bf00cbd2e5e1a51c2c9c88970b68c916c7c603e1))

### Refactoring

- Group the code by purpose ([#41](https://github.com/cemlyn007/flathunt/pull/41),
  [`ad80068`](https://github.com/cemlyn007/flathunt/commit/ad80068df7bac39ce57f1381df6a52694d32f3e1))


## v0.22.0 (2026-12-19)

### Features

- Treat Rightmove and Zoopla listings by the same rules
  ([#38](https://github.com/cemlyn007/flathunt/pull/38),
  [`c5639c3`](https://github.com/cemlyn007/flathunt/commit/c5639c33424b5fbb122e628ee160343ea21ecd4c))


## v0.21.2 (2026-12-19)

### Bug Fixes

- Tolerate new fields in Rightmove responses ([#39](https://github.com/cemlyn007/flathunt/pull/39),
  [`a7e8c5a`](https://github.com/cemlyn007/flathunt/commit/a7e8c5a00607b0a197ac141e89e7027ee2d374fa))

### Build System

- Upgrade Python dependencies ([#31](https://github.com/cemlyn007/flathunt/pull/31),
  [`57c2bfa`](https://github.com/cemlyn007/flathunt/commit/57c2bfa49f63f48a7931f736d1eeada5084e05ca))

- Upgrade the Rust toolchain to 1.100.1 ([#32](https://github.com/cemlyn007/flathunt/pull/32),
  [`1bca6b0`](https://github.com/cemlyn007/flathunt/commit/1bca6b01cfc415f827563dabd3c18d1f0472cc2b))

### Continuous Integration

- Upgrade GitHub Actions to their latest majors
  ([#33](https://github.com/cemlyn007/flathunt/pull/33),
  [`0e5c4ad`](https://github.com/cemlyn007/flathunt/commit/0e5c4ad6b86c9ef984054f711706a82ff3868100))

### Refactoring

- Share one commute-matching stage across the three pipelines
  ([#35](https://github.com/cemlyn007/flathunt/pull/35),
  [`1c7e268`](https://github.com/cemlyn007/flathunt/commit/1c7e268a32f6b9799fa0c3cd06cdbee64c5f2780))

- Share one notification stage between the three pipelines
  ([#34](https://github.com/cemlyn007/flathunt/pull/34),
  [`0c6c7e5`](https://github.com/cemlyn007/flathunt/commit/0c6c7e54667e35f467ad08a36da9332f2e905685))

- Share the alert-email stage between Rightmove and Zoopla
  ([#37](https://github.com/cemlyn007/flathunt/pull/37),
  [`fcad03f`](https://github.com/cemlyn007/flathunt/commit/fcad03f43eff80c30c4fed7810d33cc7e6f33445))

- Share the Rightmove detail-page and extraction stages
  ([#36](https://github.com/cemlyn007/flathunt/pull/36),
  [`f1b5185`](https://github.com/cemlyn007/flathunt/commit/f1b51850e29ef4b27d2e39171a8534ca4809a968))


## v0.21.1 (2026-12-19)

### Bug Fixes

- Apply the detail-page and floor-plan sizes in the size filter
  ([#30](https://github.com/cemlyn007/flathunt/pull/30),
  [`110f1b5`](https://github.com/cemlyn007/flathunt/commit/110f1b5647b9fbe6e4dd009f62d02d7bcb73da1b))

* fix: apply the detail-page and floor-plan sizes in the size filter

The Rightmove search filter kept flats it knew were too small. It ignored the size on the listing's
  detail page, and it ignored the floor-plan size whenever display_size was present but could not be
  parsed.

FinalProperty.size_sqm now holds the one precedence rule (parseable display_size, then detail page,
  then floor plan) and is used by both Rightmove filters and the notification email. Unknown sizes
  are still kept.

Also remove rightmove_email_matches.db and rightmove_search_matches.db, which were written but never
  read.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>

* test: cover the notified assets and the notification email

---------

Co-authored-by: Claude Opus 5.5 <noreply@anthropic.com>

### Refactoring

- Remove unused TfL endpoints and models ([#28](https://github.com/cemlyn007/flathunt/pull/28),
  [`63cb1ab`](https://github.com/cemlyn007/flathunt/commit/63cb1ab33cf122a31e5db01bbeeb4801feb54ea7))

* refactor: remove unused TfL endpoints and models

The app only calls get_all_lines_routes, get_stop_points_by_line and get_journey_results. Drop the
  station facilities, stop points by mode, lines by mode and timetable calls, with the models and
  tests that only they needed, plus the StopPointSearch models that no endpoint used.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>

* build: drop pydantic-xml and make vulture a dev dependency

Nothing imports pydantic-xml now the TfL XML models are gone, and vulture is only run by pre-commit
  and the Taskfile.

---------

Co-authored-by: Claude Opus 5.5 <noreply@anthropic.com>

- Split the Zoopla parser and share one IMAP checker
  ([#29](https://github.com/cemlyn007/flathunt/pull/29),
  [`6cbf880`](https://github.com/cemlyn007/flathunt/commit/6cbf880f957458d474258e3513a20d1cf0e394a8))

* refactor: split the Zoopla parser and share one IMAP checker

src/zoopla/parser.py becomes alert_parser.py (alert emails) and listing_parser.py (listing pages),
  with the listing-ID helper both use in listing_id.py. The Zoopla parser fingerprint now covers the
  alert parser, that helper and the models, and no longer the listing-page parser.

The Rightmove and Zoopla IMAP modules differed only in class names and the sender searched for, so
  flathunt.alert_inbox replaces both and takes the sender as an argument. It now has direct tests
  against a fake connection.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>

* test: follow every import form when checking the Zoopla fingerprint

---------

Co-authored-by: Claude Opus 5.5 <noreply@anthropic.com>


## v0.21.0 (2026-12-19)

### Features

- Guard against silent parsing failures ([#27](https://github.com/cemlyn007/flathunt/pull/27),
  [`6a07e16`](https://github.com/cemlyn007/flathunt/commit/6a07e16fefb8d0943d1f32f321b52ce8ef8886c9))

* fix: parse every Zoopla alert email layout

Zoopla began sending a second alert-email layout in mid-November. The parser located listing cards
  by one exact inline style, found none in the new layout, and returned an empty alert while the run
  still succeeded, so about half of all alert listings were dropped unnoticed.

Cards are now located from the listing links they contain rather than from their markup, which
  covers both layouts and the weekly digest, and keeps working if the styling changes again.
  "Similar properties nearby" suggestions are still left out. The agent phone number is read from
  the tel: link itself, whose visible text is an icon in the older layout.

Each alert now records the count its subject announces and the number of listing IDs it links, and a
  new asset check on zoopla_property_alerts fails when fewer listings parse than the email reports.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

* feat: guard against silent parsing failures

Zoopla changed its alert emails and the parser returned nothing for five weeks while every run
  succeeded. The one check added since is only visible in the Dagster UI. These guards make a repeat
  hard to miss and stop it costing the emails involved.

Failed checks now email the owner through the existing SMTP path, at most once a day per check. A
  send that fails is logged and tried again on the next failing run, and never fails the run itself.

Alert emails are tracked from the moment a sensor queues them until a run reports them fully parsed.
  One that is incompletely parsed is kept against a fingerprint of the parser's source and queued
  again only when that fingerprint changes, so a broken parser is never retried against the same
  email, and a fixed one picks its backlog up unprompted, 25 emails every 25 minutes. An email whose
  run never reported back is queued again after a day, three times at most. An email the parser
  raises on no longer fails the whole batch.

Rightmove alert emails get the completeness measure Zoopla's have, based on the distinct listing IDs
  linked in the email rather than its layout.

New checks, for both sites: detail pages that could not be fetched or parsed, or that lost a core
  field, across more than a quarter of a batch and at least three listings; and ten alert emails in
  a row that produced no listings at all.

* fix: read the announced Zoopla count only from its phrase

A subject carrying another number, such as a postcode or bedroom count, could be mistaken for the
  announced listing count and fail the completeness check for no reason.

* fix: run one Dagster run at a time on the Pi

Overlapping runs of a job share the filesystem IO manager's paths, so a later run could overwrite an
  asset an earlier run had yet to read.

* fix: release abandoned emails on a parser change, drop deleted ones quietly

An email whose runs all died stayed on the ledger for good; it is now queued once more when the
  parser changes. An email deleted from the mailbox no longer raises a parsing alarm.

---------

Co-authored-by: Claude Fable 5.2 <noreply@anthropic.com>


## v0.20.3 (2026-12-19)

### Bug Fixes

- Parse every Zoopla alert email layout ([#26](https://github.com/cemlyn007/flathunt/pull/26),
  [`ac7744a`](https://github.com/cemlyn007/flathunt/commit/ac7744a3444e8ff5a6071ca8a11338cb6a9c1772))

Zoopla began sending a second alert-email layout in mid-November. The parser located listing cards
  by one exact inline style, found none in the new layout, and returned an empty alert while the run
  still succeeded, so about half of all alert listings were dropped unnoticed.

Cards are now located from the listing links they contain rather than from their markup, which
  covers both layouts and the weekly digest, and keeps working if the styling changes again.
  "Similar properties nearby" suggestions are still left out. The agent phone number is read from
  the tel: link itself, whose visible text is an icon in the older layout.

Each alert now records the count its subject announces and the number of listing IDs it links, and a
  new asset check on zoopla_property_alerts fails when fewer listings parse than the email reports.

Co-authored-by: Claude Fable 5.2 <noreply@anthropic.com>


## v0.20.2 (2026-12-19)

### Bug Fixes

- Bump uv.lock in the release commit ([#25](https://github.com/cemlyn007/flathunt/pull/25),
  [`3a25340`](https://github.com/cemlyn007/flathunt/commit/3a25340294f3ee12126dd8a62e04a075fce36a9a))

* fix: bump uv.lock in the release commit

semantic-release bumped the version in pyproject.toml but left the flathunt entry in uv.lock at the
  old version, so the lock was stale after every release. Re-lock in build_command (which runs after
  the version is written and before the commit) and stage uv.lock via assets. Also bring uv.lock up
  to 0.20.1.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

* ci: fail the test job on a stale uv.lock

* ci: sync the publish job with --locked

---------

Co-authored-by: Claude Fable 5.2 <noreply@anthropic.com>


## v0.20.1 (2026-12-18)

### Performance Improvements

- Cut idle Dagster CPU on the Pi ([#24](https://github.com/cemlyn007/flathunt/pull/24),
  [`30b2fe6`](https://github.com/cemlyn007/flathunt/commit/30b2fe60ecd6bfb92e97d957dddfb8198b0c2be2))

* perf: tick the graph-update sensors every 15 minutes

flathunt_automation_sensor and flathunt_on_graph_update ran on Dagster's default 30-second interval,
  5,760 ticks a day between them, yet they only react to a network graph rebuild, whose source
  sensors tick every 15 minutes. Match that interval to cut the daemon's idle CPU on the Pi.

Also records the 0.20.0 version in uv.lock, which the release left stale.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

* perf: run Dagster on the Pi as separate services, not dagster dev

dagster dev puts a proxy code server in front of the real one so it can hot-reload code. The Pi runs
  code baked into the image, so the proxy only added idle CPU (about 3.5% of a core) by relaying
  every sensor tick.

docker-compose.pi.yml now runs three services from the same image: code (dagster api grpc), daemon
  and webserver. The workspace file pins the code location name to flathunt.definitions, the name
  dagster dev used, because Dagster keys sensor cursors by it.

* fix: retry queued runs while the code server is unreachable

With the daemon in its own container it can now be up while the code server is not: when `code`
  restarts alone, or after a host reboot. The daemon still dequeues runs then, and with Dagster's
  default of zero user-code retries it marks them FAILED.

Ship a dagster.yaml (mounted into DAGSTER_HOME for all three services) that retries such launches
  ten times, 30 seconds apart, so the run goes back in the queue instead.

* ci: retry the Rust toolchain install after clearing a partial one

The test (3.12) job failed in 8s with rustup reporting "detected conflict: 'bin/cargo-clippy'" while
  the 3.13 job, on the same step, passed. The old step ran `rustup show active-toolchain`, which
  auto-installs, and then `rustup toolchain install` on top of whatever that left behind. Use the
  one install command, and clear the toolchain directory and retry once if it fails.

Also notes the Docker version the compose health check needs.

---------

Co-authored-by: Claude Fable 5.2 <noreply@anthropic.com>


## v0.20.0 (2026-12-18)

### Bug Fixes

- Build Dagster definitions in definitions.py, not the defs package init
  ([`096039a`](https://github.com/cemlyn007/flathunt/commit/096039a5ddff66c6556ee14c518b3502b7e9cc82))

flathunt/defs/__init__.py read resources.yaml at import time, so importing any flathunt.defs
  submodule needed that gitignored file. CI has no resources.yaml, so test collection failed there.
  The wiring now lives in flathunt/definitions.py, its only consumer, and the package init is empty.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

- Drop redundant channel cast flagged by ty
  ([`25377f8`](https://github.com/cemlyn007/flathunt/commit/25377f812166e32ac63637f8d702609ee5a0cf69))

The `channel != "RENT" and channel != "BUY"` guard above it already narrows the type, so ty reports
  the cast as redundant and fails pre-commit on main. `cast` is now unused, so drop the import too.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

Claude-Session: https://claude.ai/code/session_01VExmD1KN4nz2QSa9c3DkJr

- Extract coordinates from Zoopla new-homes listings
  ([`9f2a765`](https://github.com/cemlyn007/flathunt/commit/9f2a7653d3095fd60e4ff1af7316000f026450f9))

Anchor _parse_coordinates on the `outcode` key instead of `uprn`. New-build (/new-homes/) units have
  no UPRN yet, so the uprn-only anchor returned (None, None) for every new-homes listing. Those
  listings became commute-unknown and rendered "—" for commute duration in the notification email.

`outcode` accompanies the listing's coordinates on both /for-sale/ and /new-homes/ pages and is
  absent from the nearby-POI coordinate objects (stations, schools, EV points, locality markers), so
  it resolves new-builds with no regression on resale listings.

Evaluated against 37 previously-failing new-homes pages (35 with a live payload, all recovered) and
  25 resale control pages (identical results). Updates the coordinate tests to the outcode contract
  and adds a new-build regression guard.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

Claude-Session: https://claude.ai/code/session_01HQEafkXJ5bojj2VicUQumU

- Extract full Zoopla photo gallery from listingId-keyed RSC array
  ([`d550f9e`](https://github.com/cemlyn007/flathunt/commit/d550f9eb445de22d3770822332af85b393ff525d))

Replace the regex scrape of zoocdn URLs with a walk of the RSC tree's propertyImage arrays,
  selecting the gallery whose listingId matches the listing so "similar properties" galleries are
  ignored. Filenames are expanded to full-size URLs, falling back to the JSON-LD hero image when no
  gallery is found.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Extract Zoopla listing coordinates via uprn-keyed RSC objects
  ([`a20ed91`](https://github.com/cemlyn007/flathunt/commit/a20ed917843d8761662c4c7f1a027bd071d65176))

Walk the RSC payload for objects carrying a uprn key, handling both the nested-coordinates and flat
  lat/lng shapes Zoopla currently emits, so the nearby EV-charging-station coordinate objects are no
  longer picked up. Surface a missing_coords_count warning and metadata for listings that parse but
  still lack coordinates, to catch future payload-shape regressions.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Hold Anthropic client alive for the full batch-results stream
  ([`3e917f1`](https://github.com/cemlyn007/flathunt/commit/3e917f15fa215d146f4a49cc4801ff5138d9c9d7))

_stream_batch_results created the Anthropic client as a function-local, then returned the SDK
  iterator and let the local fall out of scope. The SDK's JSONLDecoder holds only the streaming
  httpx.Response — NOT the Anthropic client. When the client was GC'd,
  SyncHttpxClientWrapper.__del__ closed the underlying transport (and its socket); subsequent reads
  on the still-active stream then raised httpx.ReadError: [Errno 9] Bad file descriptor, killing the
  *_extracted_attributes step and the whole run with it. ~7% of zoopla runs were failing this way
  since c644194 (the SDK-boundary refactor) went live on 2026-05-25.

Fix: convert _stream_batch_results into a generator (yield from) so the client local is captured in
  the generator's frame and stays alive for the full iteration. The frame (and the client with it)
  is released only when the iterator is exhausted or closed.

Regression test (TestStreamBatchResultsKeepsClientAlive) uses a plain stand-in client whose
  lifecycle is tracked via weakref: it asserts the client is still alive mid-stream (after the first
  yield) and is correctly released once the iterator is gone. The previous mock-the-seam tests
  bypassed the buggy function entirely and could not catch this class of bug.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>

- Repair pre-existing main breakage in sensor tests and map table types
  ([`f683b28`](https://github.com/cemlyn007/flathunt/commit/f683b28d852bffb3065c98c46057064f50280906))

Two failures predating this work:

- test_rightmove_sensor / test_zoopla_sensor monkeypatched load_job_run_config, removed in e6df2fb
  when the sensors moved to inline RunConfig. Drop the stub fixtures, retarget the Rightmove test at
  the inline message_ids it now emits, and remove the Zoopla resource-override test (message-id
  batching is already covered). - _convert_properties_to_dicts feeds None-able values (e.g.
  property_url) into its display dicts, so widen the return type to allow None.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Run dagster container with an init process to reap zombie Chrome
  ([`2e74319`](https://github.com/cemlyn007/flathunt/commit/2e74319eedfa86130551d0b1968eee1c2abc0bd4))

Headless Chrome helper processes are orphaned when a browser closes and get reparented to PID 1.
  dagster dev never reaps them, so they accumulated as zombies (1,252 on the Pi) and would
  eventually hit the process limit.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

- Tolerate array-shaped JSON-LD and isolate per-listing parse errors
  ([`bb23cd1`](https://github.com/cemlyn007/flathunt/commit/bb23cd1ac2330617adc991dd2cb3ecc0e8c30895))

_parse_real_estate_ld assumed each <script type="application/ld+json"> block was a JSON object and
  called .get() on it. JSON-LD may also be a top-level array -- a delisted listing redirects to a
  search page that emits the array form -- which raised "AttributeError: 'list' object has no
  attribute 'get'" and failed the entire zoopla_enriched_properties run.

Iterate the array's entities and skip non-dicts. Separately, wrap each listing's fetch/parse in the
  enrichment loop so one malformed page is logged and skipped rather than failing the whole run; it
  is not cached, so the next run retries it.

Add regression tests for both JSON-LD shapes and the full-page path.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

- Ttl-aware cache reads in extract_attributes (get not peek)
  ([`fe65a8f`](https://github.com/cemlyn007/flathunt/commit/fe65a8fddbd8a86b120195855e2689261b6a0f59))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

### Build System

- Add Rust extension scaffolding (maturin + PyO3)
  ([#21](https://github.com/cemlyn007/flathunt/pull/21),
  [`ac8ed23`](https://github.com/cemlyn007/flathunt/commit/ac8ed23f22dfcb27bdbce5d336e424bc84677ab0))

Sets up a Cargo workspace so CPU-intensive routines can be moved to Rust and called from the
  existing Dagster assets:

- crates/flathunt-core: pure Rust, unit-tested with cargo test - crates/flathunt-py: thin PyO3
  binding, importable as flathunt._core - maturin replaces setuptools as the build backend; uv
  rebuilds the extension when Rust sources change - Dockerfile borrows the toolchain from a rust
  stage for the build step only, so it adds nothing to the final image - deploy_pi.sh ships the Rust
  sources; cargo fmt, clippy and test run in pre-commit, the Taskfile and CI

The only function so far is a sum_f64 smoke test proving a numpy buffer reaches Rust without a copy.
  Verified on the Pi (aarch64).

Co-authored-by: Claude Fable 5.2 <noreply@anthropic.com>

### Chores

- Drop type-ignore comments ty no longer needs
  ([`5eb19e7`](https://github.com/cemlyn007/flathunt/commit/5eb19e751712d1d2babf65b667f337b1198e9330))

Current ty flags these three suppressions as unused, which fails the pre-commit hook.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

- Gitignore docs/superpowers
  ([`7c1d65a`](https://github.com/cemlyn007/flathunt/commit/7c1d65a3f7ad16f39327f841e4a24a8e69841f06))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

### Continuous Integration

- Build releases with uv build ([#23](https://github.com/cemlyn007/flathunt/pull/23),
  [`a7c6799`](https://github.com/cemlyn007/flathunt/commit/a7c679943962bb3d90ff1a84fa8bd9116c4fead4))

The publish job has failed on every main commit since v0.19.0. The release build command was `pip
  install build && python -m build`, run by semantic-release under `uv run`: pip installed into the
  system Python while python resolved to the project venv, so the build ended with "No module named
  build".

Co-authored-by: Claude Fable 5.2 <noreply@anthropic.com>

- Review pull requests with Claude
  ([`638f134`](https://github.com/cemlyn007/flathunt/commit/638f1341aa82856f35a96511465439d456832321))

Port the review workflow used in the wedding repo. It reviews non-draft pull requests when opened
  and on each push, and any pull request on an `@claude review` comment from the owner, a member or
  a collaborator.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>

### Documentation

- Describe resources.yaml and current env vars in the README
  ([`84525cb`](https://github.com/cemlyn007/flathunt/commit/84525cbaf2891e8e410f2480b2705518a37d7466))

The README still told readers to configure flathunt_run_config.yaml, which was dropped in e6df2fb,
  and to set GITHUB_TOKEN, which nothing reads. It now documents resources.yaml, ANTHROPIC_API_KEY,
  the IMAP and SMTP variables, the task commands that exist, and the Pi deploy. .env.example is
  brought in line.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

### Features

- Containerised Raspberry Pi deployment for Dagster
  ([`5ab157d`](https://github.com/cemlyn007/flathunt/commit/5ab157d58e9430745ffbe858460ed80d29ba2560))

Adds a Dagster-only Pi deployment, verified building on the target Pi 4B (aarch64): all scientific
  wheels resolve prebuilt for arm64 (no source compiles), the Playwright arm64 headless shell
  installs, and the image's dagster CLI runs.

docker-compose.pi.yml is standalone, not an override -- compose can add mounts in an override but
  cannot remove the ./src bind mount we drop. It differs from the dev compose deliberately: - runs
  the code baked into the image (no ./src or ./scripts bind mount), so the container is exactly the
  built image; - keeps mutable state (cache/, .dagster/) in named volumes, not host dirs; - road
  data and resources.yaml stay read-only binds (inputs, not code).

Dockerfile now bakes scripts/ in, since the boot command runs /app/scripts/fail_orphaned_runs.py and
  the ./scripts bind mount is gone on the Pi. The dev compose still mounts identical content over
  it, so dev is unchanged.

scripts/deploy_pi.sh (task deploy-pi) rsyncs the build context, builds natively on the Pi, and runs
  Dagster. `--cutover` does the one-time migration: it stops the local stack, then loads cache/ into
  the flathunt_cache volume via a throwaway container (a named volume is not a host path, so it
  cannot be rsynced into directly). A plain redeploy refuses unless that volume already holds
  notified_properties.db, so a fresh Pi cannot start Dagster against an empty de-dupe ledger and
  re-email every matched property.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

- Dagster pipeline architecture, Zoopla integration, and full codebase refactor
  ([#17](https://github.com/cemlyn007/flathunt/pull/17),
  [`55a4e46`](https://github.com/cemlyn007/flathunt/commit/55a4e46c4658a9689523722cba5e7e93c1d4f612))

* feat: wip

* feat: poc

* featL async rightmove api

* feat: end to end notebook

* feat: downgrade to 3.12 for dagster & streamlit

* feat: streamlit app

* feat: streamlit mvp

* feat: expose streamlit app on lan

* feat: subdivide polys if rightmove results cap is met

* refactor: spacing

* refactor: disentangle

* refactor: geo dataframe

* feat: cache geo dataframe

* feat: more caching

* feat: further filter on time

* feat: cache isochrone data & show commute durations

* feat: add buy option

* feat: cache plot

* feat: use streamlit secrets for tfl api key

* refactor: isochrones

* feat: do not retry tfl api error

* perf: optimize isochrones

* perf: tile based cache

* refactor: clean up

* feat: add lock

* dev: gitignore .streamlit

* feat: cache invalidation

* feat: second filter based on tfl commute time

* feat: cli commands

* fix: skip stop points with missing lon/lat in transport graph

* fix: use cast instead of pyright suppress comment in isochrone

* fix: suppress ty false positive for pydantic TypeAdapter generic

* refactor: split rightmove search into listing and map endpoints

- Rename Property -> ListingProperty and PropertyLocation -> MapProperty - Split
  _RawRightmove.search into listing_search and map_search, each hitting the dedicated API endpoint -
  Remove search_by_ids and view_type parameter from SearchQuery - Increase
  number_of_properties_per_page limit to 95 - Filter properties by isochrone polygon in WGS84 before
  commute check - Update ui and search_utils to use MapProperty throughout - Delete obsolete
  fixtures, conftest, test_app and test_models - Rewrite test_api as async tests using
  pytest-asyncio

* feat: add semaphore-backed rate limiter for tfl client

* chore: add ty-check pre-commit hook and pytest-asyncio dependency

* refactor: remove deprecated scripts for postcode boundaries and rightmove search

* feat: remove unused scripts, packages, and notebook

The following code was removed as it is no longer used by any production code path. It is preserved
  in git history for reference.

src/rightmove/app.py Interactive terminal/browser property browser (App class). Was the core of the
  old CLI-driven workflow, opening each new property in a browser tab and prompting the user to step
  through results one by one.

src/rightmove/scripts/search.py (removed prior to this commit) Entry-point CLI that drove
  App.search(), reading search locations from a JSON file and iterating through Rightmove results
  interactively.

src/rightmove/scripts/update_search_locations.py CLI utility to resolve human-readable location
  names to Rightmove location IDs (e.g. "Hackney" -> "REGION^345") and persist them to a
  search_locations.json file.

src/ons/ (pd.py, voronoi.py, __init__.py) + tests/ons/test_pd.py ONS Postcode Directory helpers:
  reading/validating London postcode centroids and building Voronoi postcode boundary polygons. Was
  used exclusively by the now-removed build_postcode_boundaries.py script.

src/ons/scripts/build_postcode_boundaries.py One-off build script that read the ONSPD dataset,
  deduplicated coordinates, computed a Voronoi tessellation, and wrote the result to
  assets/postcode_boundaries.json.

src/london/ (__init__.py, roads.py) Road network graph builder: loaded OSM road shapefiles into a
  NetworkX graph with geodesic edge weights, using a ThreadPoolExecutor for parallel processing. Was
  only referenced by notebooks/tfl.ipynb.

notebooks/tfl.ipynb Exploratory notebook for building and querying the London road graph via the
  now-removed london.roads.RoadGraphLoader.

pyproject.toml [project.scripts] Removed stale entry points: `search` and `update-search-locations`.

* refactor: split rightmove models into sub-modules

Move src/rightmove/models.py into a models/ package: - models/base.py: CamelCaseModel shared base -
  models/lookup.py: Highlight, LookupMatch, LookupMatches - models/property.py: all property-related
  models - models/__init__.py: re-exports all public names, preserving the existing public API so no
  callers need to change

* refactor: split tfl api module into sub-modules

Move src/tfl/api.py into an api/ package: - api/_transport.py: _SemaphoreRateLimiter,
  get_ratelimited_client, retry/error helpers, and core get() function - api/journey.py:
  get_journey_results, build_journey_url, build_journey_parameters - api/lines.py:
  get_all_lines_routes, get_lines_by_mode, get_stop_points_by_line - api/stop_points.py:
  get_stop_points_by_mode - api/stations.py: get_stations_facilities - api/timetable.py: Direction,
  get_timetable, get_timetable_between_stops - api/utils.py: get_next_datetime - api/client.py: Tfl
  class - api/__init__.py: re-exports all public names, preserving the existing public API so no
  callers need to change

* fix: decouple ListingProperty from MapProperty and add missing API fields

Replace ListingProperty(MapProperty) inheritance with a shared private _PropertyBase, since the two
  models are responses from independent endpoints (/listing/search and /map/search) and should not
  be coupled.

Also add the fields that Rightmove's listing endpoint now returns but were missing from the model,
  causing ValidationErrors: tenure, letAvailableDate, commercialSearchProminenceSelected,
  productLabel, commercial, development, residential, students, feesApply, feesApplyText, showOnMap,
  contactUrl, staticMapUrl, firstVisibleDate, keywords, tags, keywordMatchType, hidden, streetView,
  enquiredTimestamp, updateDate, enquiryAddedTimestamp, enquiryCalledTimestamp, reviews,
  keyFeatures, enhancedListing, formattedBranchName, addedOrReduced, formattedDistance, heading,
  propertyTypeFullDescription, displayStatus, isRecent, hasBrandPlus, isRdlProperty,
  additionalProperties, numberOfAdditionalProperties

All three regression tests now pass.

* feat(tfl): add extra=forbid to models, tests for get_journey_results

- Add extra="forbid" to all TfL pydantic models: - journey_results.py: introduce _TflBase with
  extra=forbid, populate_by_name=True; all 24 model classes inherit from it - timetable.py: same
  pattern; all 17 model classes inherit from _TflBase - line.py: add extra=forbid to all 9 existing
  ConfigDicts - stop_point.py: add extra=forbid to all 8 existing ConfigDicts

- Fix model gaps exposed by extra=forbid against the live API: - StopPoint: add platformName,
  placeType, additionalProperties, lat, lon - RouteOption: add direction - SearchCriteria: add
  timeAdjustments

- Add tests/tfl/test_journey.py with unit tests for build_journey_url and build_journey_parameters,
  plus regression tests for get_journey_results that run automatically when FLATHUNT__TFL_API_KEY is
  available (loaded from .env via conftest.py)

* refactor: migrate TFL models to TflModel base with camelCase aliases and default_factory

- Add src/tfl/models/base.py with TflModel (alias_generator=to_camel, populate_by_name=True,
  extra="forbid", serialize_by_alias=True) - Rewrite journey_results.py, line.py, stop_point.py,
  timetable.py to inherit from TflModel, dropping explicit camelCase aliases where auto-generated
  aliases suffice - Replace mutable list defaults (= []) with pydantic.Field(default_factory=list) -
  Export TflModel from tfl.models.__init__

* refactor(rightmove): remove unused PropertyCache class

* fix: handle missing 'geoms' attribute in MultiPolygon intersections in split_polygon

* Add regression tests for all TFL API endpoints and fix models

- Add tests/tfl/test_lines.py: get_all_lines_routes, get_lines_by_mode, get_stop_points_by_line -
  Add tests/tfl/test_stop_points.py: get_stop_points_by_mode (all ModeIds) - Add
  tests/tfl/test_timetable.py: get_timetable, get_timetable_between_stops - Add
  tests/tfl/test_stations.py: get_stations_facilities

- Implement pagination in get_stop_points_by_mode (bus mode requires it) - StopPointLine: add
  line_type/route_type fields; narrow status to Literal["Unknown"] - timetable models: add tfl_type
  field (alias="$type") to all classes since TFL annotates every object in timetable responses

* refactor(ui): extract property search logic into standalone module

Move tile fetching, property caching, journey duration caching, and commute filtering out of ui.py
  into property_search.py. Dependencies (caches, TFL API key, queries) are now injected as
  parameters rather than pulled from Streamlit session state / cache_resource, keeping the new
  module free of any Streamlit coupling.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>

* refactor(ui): split filter_properties_by_criteria into two focused functions

Extract static predicate filtering (budget, size, images, floorplans) into
  filter_properties_by_budget_and_features in property_search.py, keeping it free of Streamlit.
  ui.py now calls the two functions in sequence, making the cheap/pure pass explicit before the
  expensive async TFL commute check.

* refactor(property_search): separate commute duration fetch from filtering

Add get_commute_durations returning a 2D list[list[int | None]] indexed by [property][query], and
  replace filter_properties_by_commute with a pure filter_by_commute that takes pre-fetched
  durations and returns (property, durations) pairs. render_property_table now accepts those pairs
  directly, eliminating the per-property async fetch loop. Add strict=True to all zips, use Sequence
  for filter_by_commute parameters, and add unit tests covering all three functions.

* refactor(ui): improve property search rendering and data handling

* refactor(cache): streamline cache retrieval for property IDs and journeys

* refactor(query): simplify query addition and update logic in render_query_section

* refactor(ui): extract property fetch logic into fetch_properties_within_optimal_regions

* refactor: split geometry and filter logic into dedicated modules

- geometry.py: CRS conversion helpers (poly_bng_to_wgs84_coords, poly_bng_to_wgs84) - filters.py:
  fetch_properties_within_optimal_regions, filter_by_commute,
  filter_properties_by_budget_and_features - property_search.py: retains only fetching and journey
  duration logic

* refactor: UI components for property search and isochrone processing

* refactor: replace project_to_meters function with wgs84_to_bng for coordinate conversion

* docs: enhance docstrings for clarity and detail across multiple modules

* refactor: update find_min_simplify_tolerance to use LinearRing and improve type checks; add unit
  tests for validation

* fix: correct ModelCache.update early return bug and refactor models

- Fix `return` → `continue` in ModelCache.update so all items are processed and _save() is always
  called - Fix fetch_journey_results return type annotation: float | None → int | None - Fix
  polyline_identifier call to convert LatLon to (lat, lon) tuples - Move shared fields (keywords,
  keyword_match_type, hidden, has_brand_plus, display_status) up to _PropertyBase - Add naptan_id
  and individual_stop_id fields to StopPoint TfL model - Update tests to use CommuteDest and fix
  property_url type hint

* refactor: replace JSON file cache with SQLite-backed ModelCache

- Rewrite ModelCache to use SQLite instead of an in-memory dict + JSON file; writes are now atomic
  and safe against mid-write crashes - Add timestamp index for efficient TTL-based purging - Add
  migration script to copy legacy JSON caches to SQLite - Update component cache paths to .db and
  raise journey cache TTL to 100 days - Accept Any for model_cls to support union types without
  type: ignore - Add tests for get, update, expiry, and no-overwrite behaviour - Run ty-check before
  pytest in pre-commit; exclude regression tests from pre-commit pytest run

* feat: add FloorPlanSizeExtractor to extract floor area from floor plan images

Uses the GitHub Models API (gpt-4o) with vision to extract the floor area size printed on a floor
  plan image, returning a structured FloorPlanSize with value, units, and a to_sqm() conversion
  method. Includes regression tests with three floor plan image fixtures.

* feat: add property details scraping to rightmove package

- Add LivingCosts and PropertyDetails Pydantic models - Add parse_property_details to extract
  window.PAGE_MODEL from HTML - Add get_property_details to Rightmove API client - Add tests using
  fixture HTML for property details parsing - Move example HTML to
  tests/rightmove/fixtures/property_details.html

* feat: extend Dagster pipeline with isochrone, commute, and property detail assets

- Add isochrone_intersection, candidate_properties, matched_property_ids, and
  size_filtered_property_ids assets mirroring the Streamlit workflow - Move shared logic (cache,
  isochrone, filters, property_search, search_utils) from flathunt.ui to flathunt and update all
  import sites - Add FinalProperty and MatchedProperty models with full enrichment fields (commute
  durations, living costs, tenure, lease term, floor plan size) - Cache property details in SQLite
  (7-day TTL) and floor plan sizes (30-day TTL) - Add Streamlit results viewer (dag_results.py) with
  standardised sqm display and lease remaining column - Fix LivingCosts
  annual_ground_rent/annual_service_charge types to float - Fix tenure_type and
  years_remaining_on_lease parsing from nested tenure object - Add flathunt_run_config.yaml to
  .gitignore to prevent committing private config

* dag_results: add max commute column, numeric sorting, units in headers

* feat: extract structured property info from description using LLM

- Add PropertyDescriptionExtractor (description_extractor.py) that calls the GitHub Models API to
  extract tenure type, lease years remaining, annual service charge, annual ground rent, and council
  tax band as a structured JSON response via ExtractedPropertyInfo pydantic model - Add description
  field to PropertyDetails by parsing text.description from the Rightmove page model - Coerce
  yearsRemainingOnLease=0 to None in the Tenure model (Rightmove uses 0 as a sentinel for unknown;
  the LLM extractor is used instead) - Rename size_filtered_property_ids -> enriched_properties
  (file, asset) to reflect the broader enrichment responsibility - Add extracted_tenure_type,
  extracted_years_remaining_on_lease, extracted_annual_service_charge, extracted_annual_ground_rent,
  and extracted_council_tax_band fields to FinalProperty; dag_results.py falls back to extracted
  values when API fields are absent - Add regression tests and fixtures for properties 166537826 and
  133551089 covering description extraction and the zero-years edge case

* fix: increase LLM call interval to prevent rate limiting

* feat: add daily automation schedule to Dagster pipeline

candidate_properties triggers at 22:00 via FLATHUNT__DAILY_CRON env var; isochrone_intersection,
  matched_property_ids, and enriched_properties cascade eagerly so they only re-run when their
  upstream output changes.

* fix: add missing TfL disruption fields to journey results models

ValidityPeriod was missing fromDate/toDate/isNow and LineStatus was missing lineId/reason/disruption
  — fields returned by the API during line disruptions (e.g. Piccadilly weekend closures). Also adds
  typed Disruption and RouteSection models to replace the previous dict field.

* feat: add source asset specs and sensor to trigger downstream assets on change

Introduce roads_shapefile and tfl_network_topology as external AssetSpecs, wired as deps to roads
  and transport assets with eager automation conditions. A new sensor monitors the shapefile for
  mtime/size changes and polls TfL for topology changes (at most every 6 hours), emitting
  materializations to trigger the pipeline automatically.

* docs: add CLAUDE.md with project guidance for Claude Code

* fix: parse all TfL HTTP error responses into TflApiError; demote EntityNotFoundException to DEBUG

Previously only 404s were parsed into typed exceptions, and non-404 errors leaked as raw
  httpx.HTTPStatusError. Now all HTTP error bodies are parsed into TflApiError subclasses so callers
  only need to handle the domain exception type.

EntityNotFoundException ("no journey found") is a normal operational outcome, not a fault — logging
  it at ERROR was noise that obscured real failures.

* refactor: stream tile/journey results as async generators with progress logging

Convert `get_property_ids_in_area_cached`, `get_properties_journey_duration_cached`, and
  `fetch_properties_within_optimal_regions` from collecting all results into lists to async
  generators that yield per-tile/per-journey results as they complete. Update Dagster asset
  executors to log progress counters via `context.log.info`.

* fix: add missing automation conditions and set sensors to auto-start

- Add AutomationCondition.eager() to roads_and_transport so it reruns when roads or transport are
  updated - Set both sensors to DefaultSensorStatus.RUNNING so they start automatically after code
  reloads without manual intervention

* feat: add notified_properties asset and fix pipeline run config delivery

- Add notified_properties asset: sends HTML email via SMTP for newly seen enriched properties,
  persisting notified IDs in SQLite to avoid duplicates - Fix pipeline assets
  (isochrone_intersection, candidate_properties, matched_property_ids, enriched_properties) to run
  exclusively via flathunt_job, which carries config_from_files(flathunt_run_config.yaml);
  previously AutomationConditionSensor ran them with default/missing config - Replace
  candidate_properties on_cron automation condition with a ScheduleDefinition targeting flathunt_job
  so YAML config is always applied - Add flathunt_on_graph_update asset_sensor: triggers
  flathunt_job when roads_and_transport is rematerialised after an OSM/TfL topology change - Narrow
  AutomationConditionSensor target to upstream graph assets only (roads, transport,
  roads_and_transport), which need no explicit config - Switch description and floor plan extractors
  from gpt-4o to gpt-4o-mini - Improve floor plan LLM response parsing: tolerate NOT_FOUND in longer
  responses, strip markdown fences, log and re-raise on parse failure - Document SMTP env vars in
  CLAUDE.md

* refactor: modernise codebase for professional quality

- Replace print() with logger in transport.py and migrate_journey_cache.py - Extract shared
  euclidean() into geometry.py, remove duplicates - Use _SQFT_TO_SQM constant from floor_plan.py in
  search_utils.py - Add 30s/60s timeouts to all Rightmove and TfL HTTP clients - Broaden LLM retry
  predicate to cover 503 and network/timeout errors - Add task test/lint/format/type-check/ci
  targets to Taskfile.yml - Add ruff target-version and lint rule selection (E/W/F/I/UP/B/C4/SIM) -
  Fix GitHub Actions: Python 3.12/3.13, use uv, add type-check step - Create .env.example template
  for new contributors - Add return type annotation to build_journey_parameters() - Auto-apply
  pyupgrade rules: Optional[X]→X|None, StrEnum, Generic[T]→T - Fix duplicate Line/LineStatus imports
  in tfl/models/__init__.py - Fix pre-existing test mocks to use async generators for async iterator

* feat: apply filters early and use listing search with incremental early-exit

Switch get_property_ids_in_area from map search to listing search (sortType=MOST_RECENT) so
  pagination can stop as soon as a full page consists entirely of previously-seen property IDs,
  minimising Rightmove requests on repeat pipeline runs.

- _get_map_params now forwards minPrice/maxPrice to the map endpoint - _RawRightmove.listing_search
  accepts seen_ids for early-exit; returns (dict, stopped_early) - Rightmove.search_incremental:
  paginated listing search with early-exit, returning MapProperty - get_property_ids_in_area threads
  min_price, max_price, seen_ids, predicate; subdivision threshold raised from 499 to
  SEARCH_LIST_MAX_RESULTS (1000); skipped when stopped_early - get_property_ids_in_area_cached
  includes price params in cache key; applies predicate to both cache hits and fresh fetches -
  fetch_properties_within_optimal_regions threads new params - candidate_properties builds a
  predicate from config, loads/saves seen_property_ids.db, passes price params to the API, removes
  post-fetch filter_properties_by_budget_and_features call

* lint: enable RUF, PERF, FURB, PTH, T20, G ruff rules and fix all violations

Adds six high-signal ruff rule sets recommended for production Python: pathlib over os, no print(),
  lazy logging format strings, mutable class attribute guards, sorted __all__, and unused unpacked
  variable prefixing.

Also marks test_get_journey_results_500_for_problematic_stop_pair as regression since TfL has fixed
  the underlying HTTP 500 bug; the error propagation logic is covered by the adjacent mock-based
  test.

* fix: retry TflApiError on HTTP 5xx responses

_is_retryable_error was unconditionally returning False for TflApiError, so transient 500s from
  TfL's journey planner crashed the transport asset immediately. Now checks http_status_code on
  TflApiError and retries on 5xx/429, while still short-circuiting on JourneyNotFoundError (404).

Also enables ruff preview mode (required for PLC0415) and fixes all resulting violations: FURB140
  (starmap), FURB103 (write_text), RUF052 (misnaming), RUF069 (float-zero comparisons), script T201
  exclusion.

* fix: remove output_config parameter that SDK doesn't support

Removed output_config/output_format parameters that were causing all 50 batch requests to fail with
  invalid_request_error. The Anthropic SDK in this project doesn't support structured output
  parameters. The prompts already ask Claude for JSON output, which is sufficient for the batch API
  to work correctly.

Results: all 50 batch requests now succeed instead of failing.

Co-Authored-By: Claude Haiku 4.5 <noreply@anthropic.com>

* fix: update Haiku model to current version

Changed from deprecated claude-haiku-4-5-20241022 to claude-haiku-4-5-20251001 to fix 404 errors in
  fallback extract() calls.

* fix: extract JSON from markdown-wrapped responses

Claude sometimes returns JSON wrapped in markdown code blocks (```json ...```), especially in batch
  responses. Added _extract_json_from_response() helper to strip markdown formatting before parsing
  JSON with pydantic validators.

This fixes 11 remaining batch extraction failures that had valid data wrapped in markdown
  formatting.

* refactor: use GA structured outputs for batch extraction

Update batch request builders and fallback extract methods to use Anthropic's GA structured output
  format instead of relying on prompt-based JSON extraction with markdown parsing. This provides
  better type safety and validation at the API level.

Key changes: - Add build_output_config() helper function that generates output_config with proper GA
  schema format - Update MODEL to claude-opus-4-7 for better structured output support - Add
  output_config to both batch request builders (floor_plan, description) - Add output_config to
  fallback extract() methods for non-batch API calls - Keep _extract_json_from_response() helpers as
  backup for markdown handling - All 74 unit tests pass

The output_config follows the correct GA format: { 'format': { 'type': 'json_schema', 'schema':
  model.model_json_schema() } }

* fix: add additionalProperties: false to GA structured output schemas

GA structured output format requires that all object schemas explicitly set additionalProperties:
  false. Update build_output_config() to recursively add this constraint to all objects in the
  schema.

This fixes the 'invalid_request_error' batch API errors: output_config.format.schema: For 'object'
  type, 'additionalProperties' must be explicitly set to false

* fix: auto-detect image format for floor plan extraction

Add detect_image_format() function that inspects image magic bytes (file signatures) to determine
  the correct MIME type (JPEG, PNG, GIF, WebP).

Previously hardcoded media_type='image/jpeg' which caused invalid_request_error when Rightmove
  served PNG or other formats. Now automatically detects format from image data, eliminating the 11
  floor plan extraction failures.

Changes: - Add detect_image_format() with magic byte detection for JPEG, PNG, GIF, WebP - Update
  build_floor_plan_batch_request() to auto-detect if media_type not provided - Update
  FloorPlanSizeExtractor methods to support auto-detection - All 74 tests pass

* feat: restore cache reads in Phase 1 batch collection

Check floor_plan_cache and description_info_cache before building batch requests in Phase 1. This
  restores the existing behavior of skipping cached properties, reducing API calls and batch size on
  repeated runs.

Changes: - Check floor_plan_cache.peek() before collecting floor plan requests - Check
  description_info_cache.peek() before collecting description requests - Only build batch requests
  for properties with cache misses - Log cache hits at debug level

On repeat runs, this will skip already-extracted properties and only batch new ones, reducing costs
  and latency.

All 74 tests pass

* fix: populate extracted_sqm in Phase 3 and parse display_size 'sq. m.' format

Two fixes for blank floor sizes in emails:

1. Phase 3 must call _get_floor_plan_sqm even when batch results are cached. Always set
  needs_extraction=True so _get_floor_plan_sqm() is called, which checks the cache first before
  attempting extraction. Previously, Phase 3 set needs_extraction=False for cached items, skipping
  the extraction entirely and leaving extracted_sqm as None.

2. _parse_display_size() now handles the ' sq. m.' format in addition to ' sq. ft.' and ' sqm'.
  Properties from Rightmove use ' sq. m.' which was not being parsed, causing fallback to None
  values.

Fixes #25 (blank floor sizes in email)

* fix: make FloorPlanExtraction units field optional and add validation

- Make units optional in FloorPlanExtraction to honor prompt instruction (return null when no data)
  - Add is_empty() method to distinguish between "no data found" and valid extractions - Enhance
  get_total_sqm() with safety check for malformed extractions - Update batch processing to check
  is_empty() before caching - Update real-time extraction to return None for empty extractions -
  Clarify extraction prompt that units field can be null - Add 8 comprehensive unit tests covering
  all scenarios including breakdown-only edge cases - Fix type checking issues with proper cast()
  usage and TextBlock typing

* chore: remove CLAUDE.md documentation file

* docs: update README with current architecture and setup instructions

Replace outdated documentation referencing non-existent location files with comprehensive guide
  covering the modern Dagster pipeline, TfL integration, LLM property extraction, caching, and email
  notifications. Added setup instructions, environment variables reference, and architecture
  overview.

* test: mark TfL API test as regression to skip during pre-commit

The test_get_stop_points_by_mode_returns_stop_points test makes real network requests to the TfL API
  and is prone to rate limiting. Mark it as a regression test so it's skipped during pre-commit
  hooks.

* refactor: remove unused dead code detected by vulture

Remove get_isochrone_polys() function which was never called anywhere in the codebase. Remove Cache
  class from tfl.cache which was replaced by ModelCache and is no longer used.

* chore: update dependencies and configuration

* refactor: use isinstance for geometry type checks in split_polygon

Replace string-based geom_type comparisons with isinstance checks for better type narrowing and
  Pylance compatibility. Add explicit logging for unexpected geometry types (degenerate
  intersections like Point, LineString) to aid debugging.

* refactor: organize code structure across all src/flathunt files

Reorganize classes, functions, and methods into logical order across 24 files: - Core modules:
  geometry, models, filters, property_search, cache, search_utils, isochrone, coords - Definition
  modules: definitions, config, sources, candidate_properties, enriched_properties,
  isochrone_intersection, matched_property_ids, notified_properties, roads, roads_and_transport,
  transport - Scripts: flathunter, dag_results, dagster_dev, migrate_journey_cache - UI components

Changes follow consistent conventions: - Imports and constants first - Public APIs before private
  helpers - Simple/utility functions before complex operations - Logical grouping by functionality -
  Section headers for clarity - Enhanced docstrings and type hints where appropriate

All functionality preserved; no behavioral changes.

* refactor: restructure module organization and eliminate duplication

Key changes: 1. Move find_nearest_node from isochrone.py → geometry.py (pure geometry utility) 2.
  Eliminate duplicate euclidean definitions in defs/roads.py and defs/roads_and_transport.py 3.
  Create parse_display_size_sqm(display_size: str | None) → float | None in models.py 4. Move
  check_property_size from search_utils.py → filters.py (it's a filter predicate) 5. Move
  fetch_properties_within_optimal_regions from filters.py → property_search.py (search
  orchestration) 6. Expose SQL constants (CREATE_TABLE, CREATE_INDEX) in cache.py and import in
  migrate_journey_cache.py

Eliminates three copies of _parse_display_size across enriched_properties, notified_properties, and
  dag_results. Fixes dag_results.py's problematic import of private symbol from enriched_properties.
  Reduces overall duplication and improves module cohesion.

No behavioral changes; all 61 tests pass.

* refactor: split tfl models into individual files per class

Each class in src/tfl/models now has its own file for improved modularity and maintainability. This
  includes splitting the large monolithic files (journey_results.py, timetable.py,
  stations_facitilities.py, line.py, stop_point.py) into individual class files.

* refactor: move TypeAdapters to be with their corresponding classes

Moved StopPointList to stop_point_detail.py and LineList, LinesRoutesResponse to line_model.py where
  their classes are defined. Deleted the empty wrapper files stop_point.py and line.py.

* refactor: restructure Dagster layout with groups, resources, and split sensors

- Add group_name to all assets: network_data, property_search, notification - Create
  defs/resources.py with TflResource, CacheResource, QueriesResource, SmtpResource using
  dg.ConfigurableResource and dg.EnvVar - Eliminate config duplication: cache_data_dir (4 files),
  tfl_api_key (2 files), SMTP credentials (5 fields), and queries (2 files via QueriesResource) -
  Split monitor_map_file_and_tfl_lines into monitor_roads_shapefile and monitor_tfl_topology with
  independent cursor state - Populate defs/__init__.py with all_assets, all_resources, all_sensors
  lists - Simplify definitions.py from 85 to 50 lines - Update job selection to use
  dg.AssetSelection.groups() instead of asset list

* refactor: split rightmove models into individual files per class

Restructure src/rightmove/models from 3 bundled files (property.py, lookup.py, property_details.py)
  into 28 individual class files, one per class. Each file now contains a single model class with
  its own imports, improving maintainability and consistency with the flathunt/defs pattern.

New files organized by source: - From lookup.py: highlight.py, lookup_match.py, lookup_matches.py -
  From property.py: location.py, property_image.py, property_images.py, listing_update.py,
  display_price.py, price.py, build_to_rent_benefits.py, development_content.py, customer.py,
  product_label.py, matching_lozenges.py, lozenge_model.py, tenure.py, key_feature.py,
  street_view.py, _property_base.py, map_property.py, listing_property.py - From
  property_details.py: living_costs.py, floorplan.py, _detail_tenure.py, property_text.py

The public API in __init__.py is unchanged — all re-exports remain identical so external consumers
  are unaffected.

* refactor: reorganise src/tfl/models into domain subfolders

Group 75 flat model files into semantic subdirectories: - json/common: base, mode, mode_id -
  json/journey: disambiguation, journey planning and instruction models - json/line: line info,
  status, disruption models - json/stop_point: stop point detail and search models - json/timetable:
  timetable, schedule, and crowding models - xml/kml: KML and station definition models -
  xml/accessibility: accessibility and facility models

All imports updated to new paths. Top-level tfl.models package API unchanged - all public symbols
  remain importable from tfl.models. Subpackage __init__.py files are empty to avoid circular
  imports.

* refactor: split tfl/api into _http and endpoints sub-packages

* chore: remove unused dead code and add ImapResource

- Remove FloorPlanSize class (replaced by FloorPlanExtraction) - Remove get_next_weekday_datetimes
  (unused utility function) - Update regression test to use FloorPlanExtraction instead of
  FloorPlanSize - Add ImapResource Dagster resource for IMAP credentials

* feat: add zoopla library (models, imap client, email parser)

- Add ZooplaProperty, ZooplaPropertyAlert, AlertType Pydantic models - Add ZooplaImapChecker for
  fetching unseen alert emails via IMAP - Add parse_zoopla_alert_email / parse_zoopla_alert_html
  using BeautifulSoup - Add beautifulsoup4 dependency - Include exploratory script used to develop
  the HTML parser

* feat: add zoopla Dagster sensor, asset, and job

- Add zoopla_property_alerts asset: parses a cached .eml file into a ZooplaPropertyAlert - Add
  zoopla_alerts_job: asset job scoped to the zoopla_alerts group - Add zoopla_email_sensor: polls
  IMAP for unseen Zoopla alerts, caches .eml files, and enqueues a run per email using run_key for
  idempotency - Wire asset, sensor, job, and ImapResource into all_assets / all_sensors / all_jobs

* chore: remove obsolete scripts

dag_results.py, dagster_dev.py, and migrate_journey_cache.py are no longer used.

* test: add Zoopla parser tests for price-reduced alert

26 tests covering: full email parsing, per-property field integrity, AlertType classification,
  missing header errors, HTML edge cases, and parametrized unit tests for _parse_price and
  _extract_listing_id.

* test: add Zoopla parser tests for new-listings alert

15 tests covering: NEW_LISTING alert type, 10 properties parsed (8 for-sale + 2 new-homes), no
  reductions, no agent phone, and per-property spot-check.

* fix: correct IMAP search and UID extraction in ZooplaImapChecker

Split UNSEEN and FROM into separate search arguments (imaplib requires each criterion as its own
  arg, not one combined string). Narrow FROM filter from "zoopla.co.uk" to "propertyalerts" to
  exclude newsletter emails. Strip leading "(" before comparing tokens in _extract_uid so the UID is
  correctly parsed from the IMAP fetch response header.

* fix: bind dagster dev to 0.0.0.0 for LAN access and handle missing roads shapefile

* refactor: use contextlib.suppress in TFL retry-after parsing

* feat: add Zoopla listing detail scraper with Playwright client

Adds ZooplaListingDetail model, HTML parser, and an async Playwright-based client for fetching full
  property listing pages from Zoopla.

* feat: add full Zoopla pipeline with isochrone/commute filtering and notifications

Adds zoopla_enriched_properties, zoopla_matched_properties, and zoopla_notified_properties assets
  that mirror the Rightmove pipeline. Reorganises asset groups (rightmove, zoopla, network_data),
  namespaces the notified-IDs DB by source, and refactors the Zoopla sensor to pass message_id
  instead of writing .eml files. Also fixes TFL retry-after propagation and adds fetch_by_message_id
  to ZooplaImapChecker.

* refactor: improve Dagster observability, correctness and structure

- Add output metadata to all assets (counts, types) for UI visibility - Split enriched_properties
  into rightmove_property_details + enriched_properties so detail fetches and LLM batch phases can
  be retried independently - Move zoopla_notified_properties to notification group for consistency;
  switch zoopla_job to explicit asset selection instead of group selection - Anchor
  CacheResource.data_dir and FilesystemIOManager base_dir to package location rather than CWD - Fix
  monitor_tfl_topology sensor to use TflResource instead of os.environ - Cap zoopla_email_sensor
  cursor to 500 most recent message IDs - Guard flathunt_on_graph_update sensor against concurrent
  runs with the schedule

* feat: make IMAP mailbox configurable with provider-agnostic default

Adds a `mailbox` parameter to `ZooplaImapChecker` and `ImapResource` (defaulting to `INBOX`) so
  non-Gmail providers work out of the box. Gmail's `[Gmail]/All Mail` is set explicitly in
  `zoopla_run_config.yaml` so archived Zoopla alert emails are detected by the sensor.

* chore: remove explore_zoopla_email.py script

* chore: untrack zoopla_run_config.yaml and add to .gitignore

* fix: apply ruff auto-fixes to geometry.py and test_parser.py

Fixes 2 lint errors that were auto-corrected by ruff in CI, causing the pre-commit hook to fail due
  to file modifications.

* feat: Rightmove email pipeline with dual-pipeline comparison (#18)

* feat: add Rightmove email pipeline with dual-pipeline comparison architecture

Adds a complete email-driven Rightmove pipeline alongside the existing API search pipeline, enabling
  hypothesis testing that email alerts deliver a superset of search results (as is already the case
  for Zoopla).

Rightmove email parsing: - email_models.py: RightmoveProperty / RightmovePropertyAlert Pydantic
  models - email_parser.py: HTML traversal parser (no regex beyond listing ID and price) extracts
  listing ID, price, qualifier, reduced badge, photo/floorplan counts, address, agent phone from
  alert emails - imap.py: RightmoveImapChecker polling FROM alert.rightmove.co.uk

Dagster pipeline: - rightmove_alerts.py: sensor (300s) + asset to fetch and parse alert emails -
  rightmove_enriched_properties.py: fetches PropertyDetails via API, populates lat/lon from the
  detail page location field (new _DetailLocation on PropertyDetails) -
  rightmove_email_matched_properties.py: applies equivalent filters to the search pipeline (price,
  floorplans, photos, isochrone, TfL commute); writes matched IDs to rightmove_email_matches.db for
  comparison tracking - rightmove_notified_properties.py: deduplication + HTML email notification

Comparison infrastructure: - notified_properties.py: search pipeline now writes matched Rightmove
  IDs to rightmove_search_matches.db alongside normal notifications - rightmove_search_job wires the
  existing search-pipeline assets as a runnable job

Model changes: - PropertyDetails gains location: _DetailLocation | None (extra="ignore" to absorb
  zoomLevel / pinType fields present in the page JSON) - FinalProperty gains latitude / longitude
  populated for email-pipeline properties

* feat: batch multiple emails per asset run in alert pipelines

Switch rightmove/zoopla alert assets from single message_id to a list of message_ids so a sensor
  tick emits one batched RunRequest covering every unseen email, rather than one run per email.
  Enriched-properties assets dedupe properties by listing_id across the batched alerts.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

* feat: add Docker setup for Dagster and Streamlit services

* fix: load Dagster run-config YAMLs via absolute paths

The four `dg.config_from_files([...])` calls used relative paths, which silently resolved to empty
  when `dagster dev` was launched from a cwd other than the repo root (e.g. inside the container).
  The launchpad served bare schema defaults instead of the YAML overrides, and runs persisted with
  `run_config: {}`.

Resolve paths via `REPO_ROOT` (already used for `resources.yaml`), and mount a new
  `rightmove_search_run_config.yaml` into the container so `rightmove_search_job` no longer collides
  with `flathunt_run_config.yaml` schema. Also migrate `notified_properties.db` from the legacy
  `property_id INTEGER PRIMARY KEY` schema to `TEXT PRIMARY KEY`, prefixing existing rows with
  `rightmove:` to match the new key format.

* fix: handle list of Rightmove property alerts in email matcher

Update rightmove_email_matched_properties to accept multiple alerts per run and merge their
  properties into a single lookup map.

* feat: merge YAML run-config presets into Rightmove and Zoopla sensors

Sensors previously emitted a fresh RunConfig containing only message_ids, which dropped any preset
  (resource overrides, op filters) defined in the provider's run-config YAML. They now load the YAML
  and overlay message_ids onto the ops block, so YAML-driven settings reach the launched run.

* fix: quote IMAP mailbox name on SELECT

Mailbox names containing spaces or brackets (e.g. "[Gmail]/All Mail") were rejected by some servers
  when passed unquoted to IMAP SELECT.

* fix: refetch Zoopla listings whose cached detail looks unparsed

Pages served behind a bot wall or that fail to settle yield a detail record with no address and no
  coordinates. Previously these were cached and reused indefinitely. Now such records are detected,
  refetched on the next run, and excluded from the cache write.

* fix: require explicit config for rightmove_email_matched_properties

Permissive defaults (min_budget=0, max_budget=2_000_000, has_floorplans=False, has_images=False,
  min_square_meters=0) silently widened filtering when the config block was missing from a launched
  run. Drop them so Dagster fails validation up front, surfacing misconfiguration immediately
  instead of producing low-quality matches.

* refactor: drop sensor cursor, rely on IMAP \Seen flag for dedup

Both Rightmove and Zoopla email sensors tracked seen_message_ids in the sensor cursor in addition to
  the IMAP \Seen flag. The cursor was redundant (fetch_unseen_alerts already filters on UNSEEN, and
  mark_seen runs in the same tick) and made re-triggering a run awkward: marking an email unread in
  Gmail wasn't enough — the cursor also had to be reset.

Drop the cursor entirely so "Mark as unread" in Gmail is the single, intuitive way to replay an
  alert.

* fix: fresh BrowserContext per Zoopla fetch, wait for RSC payload

Reusing one context across fetches caused Zoopla/Cloudflare to stall the RSC payload after the first
  request, yielding unparsed listings. Replace the fixed settle delay with an explicit wait for the
  script chunk containing uprn + coordinates.

* chore: log per-listing parse outcome in zoopla_enriched_properties

Surface which listing IDs failed to parse so cache misses are debuggable from the asset run logs.

* refactor: reorganise defs/ into per-pipeline subpackages

Group Dagster assets and sensors by pipeline (network, notification, rightmove_search,
  rightmove_email, zoopla) so the boundary between the three jobs is visible from the folder tree.
  Asset keys are unchanged so materialisation history is preserved; the `rightmove` group is split
  into `rightmove_search` and `rightmove_email`. Shared notify helpers (HTML email rendering, dedup
  DB) move to `defs/notification/email.py` with public names, replacing the underscore-prefixed
  cross-package imports the three notify assets used to share.

* fix: scan [Gmail]/All Mail instead of INBOX by default

Property alert emails are filtered/archived in Gmail, so they never appear in INBOX. The sensors
  were therefore missing every alert.

* docs: correct CommuteDestConfig.max_duration units (minutes, not seconds)

* fix: harden Zoopla fetches against rate-limiting and bot walls

Add jittered delays plus a single retry on unparsed listings, detect Cloudflare/bot-wall
  interstitials by page title to skip the data-ready wait, and bump the data-ready timeout to 25s.

* feat: add price, photos, and size filters to zoopla_matched_properties

Apply budget, image-count, and floor-area filters (driven by a new Config) before the isochrone
  check, mirroring the search pipeline so matched results respect the same constraints. Output
  metadata now reports per-filter survivor counts.

* chore: add docker-up and docker-down tasks

* feat: add floor plan extraction to zoopla pipeline using anthropic batches

- Extract floor plan sizes from Zoopla listings using vision API - Implement shared batch
  infrastructure for submitting/polling Anthropic batches - Add zoopla_floor_plans asset between
  enriched and matched properties - Update parser to extract floor plan URLs and dimensions - Add
  comprehensive tests for batch processing and floor plan extraction

* feat: support new rightmove page model format with flattened json

- Add support for window.__PAGE_MODEL format with flattened JSON array - Implement _resolve() to
  reconstruct nested objects from flat array - Maintain backward compatibility with legacy
  window.PAGE_MODEL format - Add comprehensive tests for new format parsing and deduplication

---------

Co-authored-by: Claude Haiku 4.5 <noreply@anthropic.com>

Co-authored-by: Claude Sonnet 4.6 <noreply@anthropic.com>

- Drop python 3.9
  ([`9fad369`](https://github.com/cemlyn007/flathunt/commit/9fad3695bec0fb89b502cbf9833bed09a7eefc13))

- Enrich Rightmove email properties with beds, baths, and size
  ([`6b52e36`](https://github.com/cemlyn007/flathunt/commit/6b52e3601e46b2e136e3e29c85337b73452ca786))

Parse bedrooms, bathrooms, and sqm floor area from the Rightmove detail page (new _Sizing model and
  size_sqm property) and populate them on FinalProperty. When the detail page reports no sqm size,
  fall back to the cached floor-plan LLM extraction; emit size_from_api / size_from_floorplan /
  size_missing counts as asset metadata.

Promote the floor-plan extraction helpers (_extract_all_floor_plans and get_floor_plan_sqm) into the
  shared flathunt.floor_plan_batch module so both the email and search enrichment assets reuse them.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Exclude below-ground properties in rightmove_email pipeline
  ([`cd5b949`](https://github.com/cemlyn007/flathunt/commit/cd5b9492de70f29659a97db870ce84965ed2a1c8))

- Exclude below-ground properties in rightmove_search pipeline
  ([`504be18`](https://github.com/cemlyn007/flathunt/commit/504be1856d2314191ee279241891b70d017624f1))

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>

- Exclude below-ground properties in zoopla pipeline
  ([`d3847f9`](https://github.com/cemlyn007/flathunt/commit/d3847f98cfc59a504be6a08d43c86326f2e3011c))

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>

- Exclude listings Rightmove confirms are delisted
  ([`67b2188`](https://github.com/cemlyn007/flathunt/commit/67b218810ea32fa5ec1ff707867dd035ccb12bbf))

Detail fetches previously mapped a listing to `PropertyDetails | None`, conflating "Rightmove says
  this listing is gone" with "we could not fetch the page". Introduce `PropertyDetailsFetchResult`,
  which carries the details alongside an explicit `is_delisted` flag set only on HTTP 404/410.

Both the email and search pipelines now drop confirmed-delisted listings before their other filters.
  Unlike every other filter in those assets, this one is deliberately not null-safe: a delisting is
  a positive fact so it excludes, while a transient fetch failure stays unknown and passes through.
  Detail assets also emit a `delisted_count` metric.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

Claude-Session: https://claude.ai/code/session_01VExmD1KN4nz2QSa9c3DkJr

- Extract below_ground signal from floor plans and descriptions
  ([`8d93a2b`](https://github.com/cemlyn007/flathunt/commit/8d93a2b31b4c39090ab29aa7062dc748cd56034f))

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>

- Extract_attributes entry point (cache, batch, merge)
  ([`76f40d0`](https://github.com/cemlyn007/flathunt/commit/76f40d05b6a52d113496d9f185fadc23ab6ba14e))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Merge ExtractedAttributes into zoopla_matched_properties
  ([`108f285`](https://github.com/cemlyn007/flathunt/commit/108f285874018be6eb9ea6cb886bcb3c1852af6d))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Null-safe size, commute, and image/floorplan filters (rightmove_search)
  ([`b0bd12e`](https://github.com/cemlyn007/flathunt/commit/b0bd12e875d1b0617b1ed835100f796b246d2ec9))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Null-safe Zoopla candidate and commute filters
  ([`763008c`](https://github.com/cemlyn007/flathunt/commit/763008c758c08d3939e2033d3398d1bd676a483e))

A filter must never reject a property because a needed value is null. Price filter now keeps
  listings with price_gbp=None (unknown -> keep). Isochrone filter now keeps listings with no
  coordinates (commute-unknown path) instead of excluding them. Matched-ids asset splits candidates
  into with/without-coords, emits MatchedProperty(commute_durations=[]) for the no-coords group, and
  rejects with-coords listings only when a known duration exceeds its destination max (None duration
  = unknown = keep).

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Reconcile below_ground signals via conservative agreement
  ([`1da36ee`](https://github.com/cemlyn007/flathunt/commit/1da36ee2b807bbb3fd64f6b6097478f335cee93c))

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>

- Revamp tfl API and drop python 3.10 & 3.11
  ([`34cd323`](https://github.com/cemlyn007/flathunt/commit/34cd3235f5b15de96555fa1ca5f461e59890ab64))

- Rightmove_email_candidate_properties null-safe filters
  ([`6775a26`](https://github.com/cemlyn007/flathunt/commit/6775a2640cc2ffdbeded1e8d28e40d391a661f6f))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Rightmove_email_extracted_attributes via shared layer
  ([`17365ce`](https://github.com/cemlyn007/flathunt/commit/17365ce13dce72d33c936f35e885f4668599dfc1))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Rightmove_email_matched_ids null-safe commute
  ([`c9df42c`](https://github.com/cemlyn007/flathunt/commit/c9df42c18df484d0aab9a3489b7720f2f0ce0e2e))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Rightmove_email_property_details asset (detail fetch split)
  ([`463d08f`](https://github.com/cemlyn007/flathunt/commit/463d08fd00ace0b15e328ae8b17a9d67294f137b))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Rightmove_search extracted_attributes asset via shared layer
  ([`c321fa7`](https://github.com/cemlyn007/flathunt/commit/c321fa7e4b6cc2806fb8b5195b5546945a0a7adc))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Single-sourced prompts and typed request builders (multi-image floor plan)
  ([`3a5ee7c`](https://github.com/cemlyn007/flathunt/commit/3a5ee7c5059c6e476705759c6302cde5e038cf20))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for rightmove_email candidate_properties
  ([`0c327b4`](https://github.com/cemlyn007/flathunt/commit/0c327b4a16696bb5981cf6604e7502fed3bc89a9))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for rightmove_email matched_ids
  ([`cb8a0c7`](https://github.com/cemlyn007/flathunt/commit/cb8a0c7b3e6c583fef388e5514ea224979eaafac))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for rightmove_email matched_properties
  ([`a1c91f7`](https://github.com/cemlyn007/flathunt/commit/a1c91f74906bbfc81f5d4bf737ef6a79c55a75f5))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for rightmove_search candidate_properties
  ([`f86105b`](https://github.com/cemlyn007/flathunt/commit/f86105bc6d6649b6cc1d87b731b649ea7f6469f0))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for rightmove_search matched_properties
  ([`58a87ec`](https://github.com/cemlyn007/flathunt/commit/58a87ecc236bd5561610db4837c0ea587d2bf4cf))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for rightmove_search matched_property_ids
  ([`e7cd719`](https://github.com/cemlyn007/flathunt/commit/e7cd71947baff41147e789246664524ab67df9d0))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for zoopla candidate_properties
  ([`02adba6`](https://github.com/cemlyn007/flathunt/commit/02adba6a9554c52a5898343afc8eeec42ba9d67a))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for zoopla matched_ids
  ([`ca690a7`](https://github.com/cemlyn007/flathunt/commit/ca690a7fff8f6474c6f3a76e3bab7d6b6359bb97))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Skip-frontier for zoopla matched_properties
  ([`3adf25b`](https://github.com/cemlyn007/flathunt/commit/3adf25b9cc073b7af7fd6a80065ecae659345686))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Tfl get stations facilities
  ([`db84c38`](https://github.com/cemlyn007/flathunt/commit/db84c3804c62d9625685cc93bbf2b15e644808f8))

- Typed batch-result parsing with isolated SDK boundary
  ([`c644194`](https://github.com/cemlyn007/flathunt/commit/c644194c20d18c94566a4cb0404ce7e46d5f7d59))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Wire rightmove_email aligned assets into defs and job
  ([`7d17ec8`](https://github.com/cemlyn007/flathunt/commit/7d17ec8d6cc319ca2fb1079b4555798dbbda1b8c))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Zoopla_extracted_attributes via shared layer (all-images + descriptions)
  ([`b5cad4f`](https://github.com/cemlyn007/flathunt/commit/b5cad4f170ced7723c71e85d6c61767a358be136))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

### Performance Improvements

- Cut Dagster start-up cost of the email-alert jobs
  ([#22](https://github.com/cemlyn007/flathunt/pull/22),
  [`8d7227f`](https://github.com/cemlyn007/flathunt/commit/8d7227f42b483070ac103903c347791535a86e2b))

* perf: cut Dagster start-up cost of the email-alert jobs

The zoopla and rightmove_email jobs run about 57 times a day on the Pi. A median zoopla run takes
  48s, of which about 9s is step work; the rest is process start-up, because the default
  multiprocess executor starts an interpreter per step and each re-imports flathunt.definitions
  (about 11s of CPU on the Pi).

- Run both jobs with the in-process executor, so a run imports once. Both are linear chains, so no
  parallelism is lost. - Keep pandas and geopandas out of that import: geometry.py now calls pyproj
  directly, and the roads asset reads geometry through pyogrio's array API, imported inside the
  asset. Outputs are bit-identical, checked against the previous implementations on random points, a
  polygon with a hole, and the full Greater London road dataset.

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>

* perf: defer the Anthropic SDK import until a client is needed

Every Dagster process imported the SDK through anthropic_extraction, but only runs that reach an
  extraction step use it. The request types are TypedDicts, so they move under TYPE_CHECKING and
  requests are built as plain dicts (identical to what the TypedDict constructors returned). The
  client import moves into get_client.

---------

Co-authored-by: Claude Fable 5.2 <noreply@anthropic.com>

- Install only the Chromium headless shell
  ([`0683f4a`](https://github.com/cemlyn007/flathunt/commit/0683f4a2e8d9a8723e896272449391f9241291b7))

ZooplaClient launches with headless=True, which Playwright resolves to the chromium-headless-shell
  binary. `playwright install chromium` also downloads the full browser, so the image carried a
  179MB binary nothing ever launches. --only-shell drops it: 3.89GB -> 3.51GB.

Verified on the target Raspberry Pi (4B, aarch64): the install resolves Debian trixie arm64 deps,
  fetches chromium-headless-shell-linux-arm64, launches and renders. Its fingerprint is identical to
  the x86 container that fetches Zoopla at a 98% parse rate today -- navigator.platform "Linux
  x86_64" and userAgentData.architecture "x86" on both, since Chromium freezes those values on Linux
  -- so ARM adds no new bot-detection surface.

The two Playwright timeouts move to a ZooplaResource so slower hardware can raise them from its own
  resources.yaml without a code change. The `zoopla:` key is optional, so existing configs keep
  loading. page_load_timeout gains an _ms suffix to match its sibling.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

- Resolve Zoopla new-homes fetch wait without uprn
  ([`805067a`](https://github.com/cemlyn007/flathunt/commit/805067a9f9312122c52637901e61dbbcfdedc578))

The fetch client's data-ready predicate waited for a script containing both `coordinates` and
  `uprn`. New-build (/new-homes/) listings carry no uprn, so the wait never resolved and always ran
  to the full 25s timeout before parsing whatever was present. Anchor the wait on `outcode` instead
  — matching the coordinate parser — so it resolves as soon as the listing payload lands for both
  /for-sale/ and /new-homes/ pages, removing ~25s of dead wait per new-homes fetch.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

Claude-Session: https://claude.ai/code/session_01HQEafkXJ5bojj2VicUQumU

- Store the transport network as arrays instead of networkx
  ([`ca12d55`](https://github.com/cemlyn007/flathunt/commit/ca12d553cefac58522058d35a930ab208867dac9))

The road-and-transport graph was a networkx.Graph, which carries roughly 65x the overhead of the
  data it holds. Storing nodes and edges as NumPy arrays with a scipy.sparse CSR adjacency drops the
  network from ~3.9GB to ~246MB and lets scipy.sparse.csgraph run the traversal in C.

Nodes are now identified by their index into `xy`, so subgraph set operations (intersection
  especially) become boolean mask arithmetic. Edge geometry is not stored: every edge is a straight
  line between endpoints, reconstructed on demand.

Drops networkx, geonetworkx, osmnx and scikit-learn; adds shapely.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>

### Refactoring

- Cheap size reject in email candidates; harden matched_ids reshape
  ([`f87cbdb`](https://github.com/cemlyn007/flathunt/commit/f87cbdb61ceed92b9d2e36717f6fbfb58b7c9f42))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Delete legacy realtime extractors and repoint SQFT_TO_SQM
  ([`7509534`](https://github.com/cemlyn007/flathunt/commit/7509534d08471fecc38abe495bbfcfd5e5d398cb))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Drop run-config YAML loading in favour of inline RunConfig
  ([`e6df2fb`](https://github.com/cemlyn007/flathunt/commit/e6df2fb4e89f6110784a17857fc1e03f9095039a))

Sensors now build RunConfig directly from the typed AlertsConfig classes instead of loading per-job
  YAML files, removing the load_job_run_config helper and the associated docker-compose mounts and
  gitignore entries.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Move journey results models
  ([`5bf5a39`](https://github.com/cemlyn007/flathunt/commit/5bf5a391976d9232ad22a36f73151c708b2c5241))

- Rename floor_plan_batch to anthropic_extraction with typed models
  ([`5552fe0`](https://github.com/cemlyn007/flathunt/commit/5552fe0b547a041356f55e58eedbda6df5ab511f))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Replace per-asset Config classes with shared SearchCriteriaResource
  ([`4fa0b91`](https://github.com/cemlyn007/flathunt/commit/4fa0b9112b913116ec9bcacc0b14577cd78ece5a))

Consolidates search criteria (budget, size, images, floorplans, channel) into a single
  SearchCriteriaResource, and removes hardcoded config_from_files calls from all job definitions.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>

- Replace production asserts with explicit raises
  ([`145e672`](https://github.com/cemlyn007/flathunt/commit/145e672205a04d007997b57c65adcd2ef1a88059))

Per user preference (no assert in non-test code): convert the two pre-existing src asserts to
  explicit guards — RuntimeError for an unstarted browser and ValueError for missing coordinates in
  the with-coords partition.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Rightmove_email_matched_properties = merge + size filter + matches DB
  ([`3c121c3`](https://github.com/cemlyn007/flathunt/commit/3c121c350e8df0029b6c30a0fedac9a9c831ff73))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Rightmove_enriched_properties assembles FinalProperty from details (no Anthropic)
  ([`4592899`](https://github.com/cemlyn007/flathunt/commit/45928999c256a8246ae4891492c347dd470caf5a))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Rightmove_search matched_properties = merge + size filter
  ([`c0c489f`](https://github.com/cemlyn007/flathunt/commit/c0c489fd0b1805f6e90ec441cb2a59fda3afcd38))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Split Zoopla matched_properties into candidate and commute-filter stages
  ([`a486912`](https://github.com/cemlyn007/flathunt/commit/a486912559745efd5d259cfeeff56567eb7c07ea))

Introduces zoopla_candidate_properties (cheap filters: price, photos, isochrone, structured size)
  and zoopla_matched_ids (TfL commute check) as separate assets, mirroring the Rightmove pipeline
  structure. The floor-plan extraction and final matched_properties assets now depend on these two
  upstream assets instead of zoopla_enriched_properties directly.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>

- Widen drain_gate param to Any so callers need no cast
  ([`fc3c96b`](https://github.com/cemlyn007/flathunt/commit/fc3c96b74ac83a85f9d1dbb68ecc7dcab8bef0cb))

@dg.asset erases the decorated function return type to object; typing the param Any lets test
  helpers pass an asset call directly to drain_gate.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

### Testing

- Add gate drain helper and conditional-materialization mechanism lock
  ([`b9c5eee`](https://github.com/cemlyn007/flathunt/commit/b9c5eee65919b390039d2350e1aa17f1c60df243))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Drift-guard skip contract for email and zoopla gates
  ([`c4f1871`](https://github.com/cemlyn007/flathunt/commit/c4f187122c462850483e806acc0b391f821d5453))

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>

- Harden drain_gate to enforce the single-Output gate contract
  ([`1f9c1d5`](https://github.com/cemlyn007/flathunt/commit/1f9c1d512dcdca12bfab32af4c97395e3d20da07))

Per final code review: a gate yielding two Outputs (a Dagster contract violation) would have slipped
  through the skip-contract suite. Assert <=1 Output and exactly one observation on the skip path.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>


## v0.19.0 (2025-05-05)

### Features

- Return empty journeys if not found
  ([`deaee1d`](https://github.com/cemlyn007/flathunt/commit/deaee1d829a8d8fc640cdb6c21e39cb18627d98c))


## v0.18.0 (2025-05-04)

### Features

- Do not fetch if already let agreed
  ([`db1bba4`](https://github.com/cemlyn007/flathunt/commit/db1bba4aa44527fa4bfccbb2dd6dc40f1b8db1b9))

- Filter on displayed floor size
  ([`a806964`](https://github.com/cemlyn007/flathunt/commit/a806964cef8ecc903d53dba58af91d0c7cb14f5d))


## v0.17.0 (2025-05-03)

### Bug Fixes

- Rightmove app
  ([`471ad7e`](https://github.com/cemlyn007/flathunt/commit/471ad7e7f620d99d98e32c48befc92d835cfe5aa))

### Features

- Multi-threaded property filtering & viewer
  ([`50c2505`](https://github.com/cemlyn007/flathunt/commit/50c250508f7e8a26b932f55bd1c65ddc7bb84e28))

### Refactoring

- Typing
  ([`ae1c5d3`](https://github.com/cemlyn007/flathunt/commit/ae1c5d33745b27a1695290717fc9c9ff0d2ae2a2))


## v0.16.0 (2025-04-30)

### Features

- Cached search app
  ([`3e23594`](https://github.com/cemlyn007/flathunt/commit/3e23594c6d19edc84989aa8c916a11f9071261de))

- Rate limit
  ([`cf79dca`](https://github.com/cemlyn007/flathunt/commit/cf79dcad97c135d1af49d2eb4ce85772e9a24c0d))


## v0.15.0 (2025-04-28)

### Features

- Price on picker
  ([`e402b79`](https://github.com/cemlyn007/flathunt/commit/e402b79ecf339477b0cc1f5de507b84e8b16fe72))

### Refactoring

- Remove incorrect comment
  ([`e8960cc`](https://github.com/cemlyn007/flathunt/commit/e8960cc3ba45c85e4930a5fabd5c40ba325981f8))


## v0.14.0 (2025-04-28)

### Features

- Display historical property data from disk ([#15](https://github.com/cemlyn007/flathunt/pull/15),
  [`ea48e6e`](https://github.com/cemlyn007/flathunt/commit/ea48e6e224f7352e7f5282ac900bcf4f7b3a55fa))


## v0.13.1 (2025-04-27)

### Bug Fixes

- Postcode sub district code
  ([`80f9189`](https://github.com/cemlyn007/flathunt/commit/80f91893fab79169092be9187f061bbffb521b0a))

### Testing

- Add postcode tests
  ([`19eff7e`](https://github.com/cemlyn007/flathunt/commit/19eff7e1ad5301495402bc6bf4a43201214f072e))


## v0.13.0 (2025-04-27)

### Bug Fixes

- Postcode parsing
  ([`bbf58b4`](https://github.com/cemlyn007/flathunt/commit/bbf58b46f4b4335931eab98f6efa2e97986464a6))

### Continuous Integration

- Relax pre-commit python minor
  ([`f9e041d`](https://github.com/cemlyn007/flathunt/commit/f9e041d6de4df4aa0cf09aaf07b869bc23f29707))

### Features

- Make search boundaries more generic to polylines
  ([`64f549e`](https://github.com/cemlyn007/flathunt/commit/64f549e579a6c769daabb784eefde3bfd9e61f9e))

- Support retry via tenacity
  ([`470e41a`](https://github.com/cemlyn007/flathunt/commit/470e41afc873b27f6b0eb7654d32b30402b3d0d4))


## v0.12.0 (2025-04-17)

### Features

- Store historical property data to disk ([#14](https://github.com/cemlyn007/flathunt/pull/14),
  [`ac10b0a`](https://github.com/cemlyn007/flathunt/commit/ac10b0a2ac25c48b5d863c4819db5260c3afa45e))

* feat: fetch script

* fix: fetch

* feat: search boundaries script


## v0.11.0 (2025-04-13)

### Features

- Support polyline rightmove search
  ([`44e693c`](https://github.com/cemlyn007/flathunt/commit/44e693c983d323b9895ebb8b5e4ab50e4d3066b3))


## v0.10.0 (2025-04-13)

### Features

- Generate postcode boundaries
  ([`f96f088`](https://github.com/cemlyn007/flathunt/commit/f96f08853c0bebbc7f201ac8e116c78bc084b06f))


## v0.9.2 (2025-04-13)

### Bug Fixes

- Update model attribute type signatures
  ([`c0a7081`](https://github.com/cemlyn007/flathunt/commit/c0a7081b6a1bbd9fefafe603aa550f2aa504d36c))

### Continuous Integration

- Ruff include jupyter notebooks
  ([`3f57ed0`](https://github.com/cemlyn007/flathunt/commit/3f57ed00df1eceb201cc6884ccabcd2fd492faa5))

### Refactoring

- Rightmove api
  ([`f76d927`](https://github.com/cemlyn007/flathunt/commit/f76d9272b275bb509075e4419eba27414a26bdd3))

- Test fix typing
  ([`19d58a5`](https://github.com/cemlyn007/flathunt/commit/19d58a59622f409e314f991eee7c0ce9c4d5f088))


## v0.9.1 (2025-04-12)

### Bug Fixes

- Cache model dump
  ([`4bbbce1`](https://github.com/cemlyn007/flathunt/commit/4bbbce1257f3dafa791644a2c649866cfa42449f))


## v0.9.0 (2025-04-12)

### Documentation

- Update readme
  ([`30bd898`](https://github.com/cemlyn007/flathunt/commit/30bd8986dc83ce90dc3b0206c42e32660c002d92))

### Features

- Rightmove search historical properties ([#10](https://github.com/cemlyn007/flathunt/pull/10),
  [`16d7a47`](https://github.com/cemlyn007/flathunt/commit/16d7a478eb4c3ab7b8bcf810ee54fc8fe4c3f2ee))

### Testing

- Refactor and fix tests
  ([`da869f5`](https://github.com/cemlyn007/flathunt/commit/da869f5da5c568327e2ccc1d8a3a4cfb75e23f48))

- Refactor and fix tests
  ([`97a1cfa`](https://github.com/cemlyn007/flathunt/commit/97a1cfaa0f12a3df48776afc485e203cac8b5f72))

- Serialization of property models
  ([`439ce02`](https://github.com/cemlyn007/flathunt/commit/439ce025fd24769d47dbb3c7f84714dc95f9cd19))


## v0.8.0 (2025-04-06)

### Features

- Rename repository to flathunt
  ([`fee2622`](https://github.com/cemlyn007/flathunt/commit/fee2622ef8fb8be4fcdf028fbe9d83155ba63328))


## v0.7.0 (2025-04-06)

### Bug Fixes

- Handling of timezone with tfl api
  ([`7aff023`](https://github.com/cemlyn007/flathunt/commit/7aff023e73e7965e9e41f1af9c2928f44755b1d6))

### Features

- Add lookup models
  ([`1b905e8`](https://github.com/cemlyn007/flathunt/commit/1b905e8f171d3d119f8388634a10661af14855df))

- Add rightmove pydantic models
  ([`126ecbf`](https://github.com/cemlyn007/flathunt/commit/126ecbf46112389177a10e0015574e3509ee756e))

- Flathunt search with tfl journey
  ([`3140924`](https://github.com/cemlyn007/flathunt/commit/3140924cd8f3339e2b0d63d8e32cb680d66178cf))

- Stronger typing
  ([`44be0de`](https://github.com/cemlyn007/flathunt/commit/44be0de7a7e39d6caf97701d473623280f82917c))

- Support python 3.9
  ([`44f4a27`](https://github.com/cemlyn007/flathunt/commit/44f4a271f5729888dcc18f24c434031601b237ed))

- Support python 3.9
  ([`3f94e06`](https://github.com/cemlyn007/flathunt/commit/3f94e06b8f04bfa92e91b236db3007dfc72fa47a))

- Support python 3.9
  ([`68ffb7d`](https://github.com/cemlyn007/flathunt/commit/68ffb7d66891747c028ead3ef79ea212de21269d))

- Support python 3.9
  ([`8040845`](https://github.com/cemlyn007/flathunt/commit/80408452113bca113567c2cd10917c38bdc950c6))


## v0.6.0 (2025-03-31)

### Bug Fixes

- `get_journey_options` when arrival datetime is not None
  ([`0d93ab7`](https://github.com/cemlyn007/flathunt/commit/0d93ab724e0d67bccb4436f394d329a411b701c2))

- Rightmove api search when 1000 or more results
  ([`ed83658`](https://github.com/cemlyn007/flathunt/commit/ed8365844fed052a80b26e847047f7edfe4762f7))

### Features

- Improve types for `get_journey`
  ([`6c05eb6`](https://github.com/cemlyn007/flathunt/commit/6c05eb63fde2687ec60f2b286233697cca47ae7c))

- Make tfl api more generic
  ([`97bd6bc`](https://github.com/cemlyn007/flathunt/commit/97bd6bcc1b00d1490588700950f56c920d50f037))

- Tfl api
  ([`9e8cc54`](https://github.com/cemlyn007/flathunt/commit/9e8cc544ec2b90f89a2ca8f29a00a369f6f47204))

### Refactoring

- Clean up signature
  ([`32bb34d`](https://github.com/cemlyn007/flathunt/commit/32bb34da5e228f92d034278f35bb7b11122f0b71))

- Move rightmove into src
  ([`fc2692c`](https://github.com/cemlyn007/flathunt/commit/fc2692c320627efc20f702c2ef22f124209b89fc))


## v0.5.0 (2025-03-30)

### Continuous Integration

- Remove pytest as it is run by pre-commit
  ([`8690bdf`](https://github.com/cemlyn007/flathunt/commit/8690bdf08fbf0c2983e63d06ddac61bad89c227c))

### Features

- `update-search-locations` script
  ([`f0543a6`](https://github.com/cemlyn007/flathunt/commit/f0543a640c7f25e25774c6c4fd716005517858e3))

- Make cache optional
  ([`5f14cd9`](https://github.com/cemlyn007/flathunt/commit/5f14cd9aaf45268d6fcb8b81c142ac4dd86317b6))

- Search script uses search locations JSON file
  ([`4cceb7f`](https://github.com/cemlyn007/flathunt/commit/4cceb7fd7c56c049c630c8c694fd88f161a7b984))

- Update search locations preserves order of original file
  ([`4d59bde`](https://github.com/cemlyn007/flathunt/commit/4d59bdeaec33e621f753c869ad6e73acd6ed346a))


## v0.4.1 (2025-03-30)

### Bug Fixes

- Release with correct version
  ([`4c8b669`](https://github.com/cemlyn007/flathunt/commit/4c8b6695d86fa6a58df77c1b04c2cbe736d66498))

### Continuous Integration

- Pre-commit hook to run pytest
  ([`a60f07b`](https://github.com/cemlyn007/flathunt/commit/a60f07bd79d673927989b3c2ff4ae64319f1f787))


## v0.4.0 (2025-03-30)

### Continuous Integration

- Run semantic-release version before publish
  ([`43d2044`](https://github.com/cemlyn007/flathunt/commit/43d20449fd4fdd3fd55749f69ba31df7fafd40b7))

### Features

- `get_map_url`
  ([`d8f6b29`](https://github.com/cemlyn007/flathunt/commit/d8f6b29801b25a28bed3b2e217d7aea8fc4d82d2))


## v0.3.0 (2025-03-30)

### Bug Fixes

- `rightmove.property_url` to return https
  ([`8fd86b9`](https://github.com/cemlyn007/flathunt/commit/8fd86b957ff07c15a564adcbee12c496aafeeba7))

### Continuous Integration

- Python-package semantic-release verbosity
  ([`ec0bd66`](https://github.com/cemlyn007/flathunt/commit/ec0bd66598638a77491c4673b985c1ab186a5f96))

- Remove poetry
  ([`aea9c1c`](https://github.com/cemlyn007/flathunt/commit/aea9c1c4db632508e46622acf77eb91e85b27ab7))

- Switch to conventional commit parser
  ([`94f0db2`](https://github.com/cemlyn007/flathunt/commit/94f0db2c36c54380dcfc9a466511a238aec57572))

- Use ruff in pre-commit
  ([`434f569`](https://github.com/cemlyn007/flathunt/commit/434f5690542caca4a36f9a493ee56a3890e9ace4))

### Features

- Better logic for when to wait for user to want to continue
  ([`e75295a`](https://github.com/cemlyn007/flathunt/commit/e75295a392be1311a659474e293c10c067224a01))

- Package search cli into package
  ([`f3b6f00`](https://github.com/cemlyn007/flathunt/commit/f3b6f007bbdb3b1b6e870873d8d31e2dc7ef0cca))

- Search script terminate without stack trace when keyboard interrupt
  ([`606ac42`](https://github.com/cemlyn007/flathunt/commit/606ac42f4414a4169440d615a997cfe23a24cc5b))

- Use http instead of requests
  ([`d134355`](https://github.com/cemlyn007/flathunt/commit/d13435546635426f59a3e12682c4c5ab8a14ea56))

### Refactoring

- Rename protected method
  ([`4d96e99`](https://github.com/cemlyn007/flathunt/commit/4d96e9941ee26f493aa2fcef7d4d98fea8e3fc4d))


## v0.2.0 (2023-08-05)

### Continuous Integration

- Keep `python-semantic-release` less than major 8
  ([`5ca96bc`](https://github.com/cemlyn007/flathunt/commit/5ca96bc225ca52dc162e77d8368bf2a0f0e9d92b))

### Features

- Example search script
  ([`37f71f8`](https://github.com/cemlyn007/flathunt/commit/37f71f8c3709e6b212b1d5b46e1d51250111dc58))


## v0.1.1 (2023-05-22)

### Bug Fixes

- Wrong argument in `input` in `App.search`
  ([`79652f1`](https://github.com/cemlyn007/flathunt/commit/79652f10d81908a9328cdc4e102a1867672fc02e))


## v0.1.0 (2023-05-20)

### Features

- Initial commit
  ([`42f11af`](https://github.com/cemlyn007/flathunt/commit/42f11af4f40ddc55e94b6338a57a045d18d74c33))
