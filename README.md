# Gaia DR4 downloader

Downloads epoch RVS spectra and single-lined epoch radial velocities for the
sources listed in `input/targets.csv`. Requires Python 3.10 or newer.

## Setup

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

Create `.env` from `.env.example` if it does not already exist. Enter ESA
credentials in `GAIA_USERNAME` and `GAIA_PASSWORD`, and the raw AIP API token
in `AIP_TOKEN`. Existing environment variables take precedence over `.env`.
Keep `.env` private; it is excluded from Git. Obtain the AIP token from your
Gaia@AIP account's **API Token** menu.

Keep target names and Gaia source IDs in `input/targets.csv`, with the header
`name,source_id` and one target per row. The entire `input/` folder is excluded
from Git. Source IDs must be exact positive integers; names become output folder
names and must be unique, without slashes. Add or remove targets in the CSV
without editing Python code.

## Run

```bash
./.venv/bin/python gaia_downloader.py
./.venv/bin/python gaia_downloader.py --provider aip
./.venv/bin/python gaia_downloader.py --provider aip --input input/targets.csv
./.venv/bin/python gaia_downloader.py --help
```

Options include `--input PATH`, `--output PATH`, `--env-file PATH`, `--refresh`, `--retries 3`,
`--retry-delay 20`, and `--timeout 120` (AIP only). Retries apply to individual
products; an initial login or connection failure stops the run. Provider choice
is explicit; there is no automatic fallback.

The default output is `~/GAIA_DR4/downloads/<star>/<product>/`. ESA downloads
are VOTable ZIP archives. AIP radial velocities are saved as FITS tables; spectra are saved as
VOTables to preserve variable-length arrays and masked values. Valid existing files are reused unless `--refresh` is specified.
Downloads use temporary files and replace the destination only after validation.
A missing or empty product is reported as failed. Exit status is 0 only when
all products succeed; otherwise it is 1.

## Code layout

- `gaia_downloader.py`: command-line options, environment configuration, ESA login,
  validation, retries, and the final report.
- `gaia_aip.py`: AIP token session, TAP queries, Data Delivery jobs, and cleanup.
- `requirements.txt`: dependencies for both providers.

The AIP implementation follows its published Data Delivery example. Service
outages may return HTTP 502 or 503; retry the command once the service recovers.

AIP documentation:
https://gaia.aip.de/files/cms/services/data-delivery-service/
https://gaia.aip.de/cms/services/scripted-access/
