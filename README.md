# Gaia symbiotic star study

The downloader lives in the independent [gaiafetch](https://github.com/sonithls/gaiafetch)
repository. From the root of a fresh `gaia_syst` checkout, clone it once and
prepare the Python environment with Python 3.10 or newer.

```bash
git clone https://github.com/sonithls/gaiafetch.git gaiafetch
python3 -m venv .venv
./.venv/bin/python -m pip install -e ./gaiafetch
```

Keep the study's private `.env` and `input/targets.csv` in this directory.
For a new setup, use `gaiafetch/.env.example` as the template and follow
the [downloader instructions](gaiafetch/README.md) for the target CSV.

Run from the `gaia_syst` root, choosing either `aip` or `esa`.

```bash
./.venv/bin/gaiafetch --provider aip
```

The command reads `.env` and `input/targets.csv` from the working directory.
For notebooks, select the same virtual environment and pass an explicit
`env_file` if the notebook runs from a different directory.

The parent repository ignores `gaiafetch/`. Use `git -C gaiafetch status`
to review changes to the downloader separately.
