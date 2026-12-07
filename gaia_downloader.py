"""Download Gaia DR4 products from ESA or the AIP mirror."""

import argparse
import csv
import logging
import os
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv

LOG = logging.getLogger(__name__)
PRODUCTS = {
    'spectra': 'EPOCH_SPECTRUM_RVS',
    'radial_velocities': 'EPOCH_PARAMETERS_RVS_SINGLE',
}
DEFAULT_OUTPUT = Path.home() / 'GAIA_DR4' / 'downloads'
DEFAULT_INPUT = Path(__file__).resolve().parent / 'input' / 'targets.csv'


def load_targets(path):
    """Read target names and exact integer source IDs before connecting."""
    targets = {}
    try:
        with path.expanduser().open(newline='', encoding='utf-8-sig') as handle:
            reader = csv.DictReader(handle)
            if not {'name', 'source_id'}.issubset(reader.fieldnames or []):
                raise ValueError('Target CSV needs name and source_id columns')
            for line, row in enumerate(reader, start=2):
                name = (row.get('name') or '').strip()
                source_id = (row.get('source_id') or '').strip()
                if (not name or name in {'.', '..'}
                        or any(char in name for char in '/\\\x00')):
                    raise ValueError(f'Target CSV row {line}: invalid name for an output folder')
                if not source_id.isascii() or not source_id.isdecimal() or int(source_id) < 1:
                    raise ValueError(f'Target CSV row {line}: source_id must be a positive integer')
                if name in targets:
                    raise ValueError(f'Target CSV row {line}: duplicate name')
                targets[name] = int(source_id)
    except (OSError, csv.Error) as error:
        raise ValueError(f'Cannot read target CSV {path}: {error}') from error
    if not targets:
        raise ValueError('Target CSV contains no targets')
    return targets


def positive_integer(value):
    """Reject invalid retry counts and timeouts before starting a download."""
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('must be at least 1')
    return number


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', choices=('esa', 'aip'), default='esa')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--input', type=Path, default=DEFAULT_INPUT,
                        help='target CSV with name and source_id columns')
    parser.add_argument('--env-file', type=Path,
                        default=Path(__file__).resolve().with_name('.env'))
    parser.add_argument('--retries', type=positive_integer, default=3)
    parser.add_argument('--retry-delay', type=positive_integer, default=20)
    parser.add_argument('--timeout', type=positive_integer, default=120,
                        help='AIP HTTP timeout and job wait timeout in seconds')
    parser.add_argument('--refresh', action='store_true',
                        help='download again even when a valid file already exists')
    return parser.parse_args(argv)


def require_setting(name):
    value = os.environ.get(name)
    if not value or not value.strip():
        raise ValueError(f'Set {name} in your environment or .env file')
    return value


@contextmanager
def esa_connection():
    """Log out even when login only partly succeeds."""
    from astroquery.gaia import Gaia

    username = require_setting('GAIA_USERNAME').strip()
    password = require_setting('GAIA_PASSWORD')
    try:
        LOG.info('Logging into ESA Gaia Archive')
        Gaia.login(user=username, password=password)
        yield Gaia
    finally:
        try:
            Gaia.logout()
        except Exception:
            LOG.warning('ESA logout failed')


def fetch_esa_product(client, source_id, product, destination):
    """Ask ESA to write a ZIP archive to the temporary destination."""
    _, archive_path = client.load_data(
        ids=[str(source_id)], data_release='Gaia DR4',
        retrieval_type=PRODUCTS[product], data_structure='DATAMODEL_STANDARD',
        format='votable', dump_to_file=True,
        overwrite_output_file=True, verbose=False,
    )
    Path(archive_path).replace(destination)


def valid_product(path, provider):
    """Check actual file contents before accepting or reusing a download."""
    if not path.is_file():
        return False
    try:
        if provider == 'esa':
            with zipfile.ZipFile(path) as archive:
                return bool(archive.namelist()) and archive.testzip() is None
        if path.suffix == '.vot':
            from astropy.io.votable import parse_single_table
            return len(parse_single_table(path).array) > 0
        from astropy.io import fits
        with fits.open(path, checksum=True) as hdus:
            hdus.verify('exception')
            return any(hdu.data is not None and hdu.data.size for hdu in hdus)
    except (OSError, ValueError, zipfile.BadZipFile):
        return False


def download_product(fetch, star, source_id, product, options):
    """Reuse a valid file, or download with retries and an atomic rename."""
    extension = 'zip' if options.provider == 'esa' else (
        'vot' if product == 'spectra' else 'fits'
    )
    folder = options.output.expanduser() / star / product
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / f'{star}_{product}.{extension}'
    temporary = destination.with_name(f'{destination.stem}.partial.{extension}')

    if not options.refresh and valid_product(destination, options.provider):
        LOG.info('Already downloaded: %s', destination)
        return True

    for attempt in range(1, options.retries + 1):
        try:
            temporary.unlink(missing_ok=True)
            LOG.info('%s / %s: attempt %s/%s', star, product, attempt, options.retries)
            fetch(source_id, product, temporary)
            if not valid_product(temporary, options.provider):
                raise ValueError('Server returned an empty or invalid data product')
            temporary.replace(destination)
            LOG.info('Downloaded: %s', destination)
            return True
        except Exception as error:
            # Avoid logging HTTP exception text: it can contain request details.
            LOG.error('%s / %s failed (%s)', star, product, type(error).__name__)
            if attempt < options.retries:
                time.sleep(options.retry_delay)
        finally:
            temporary.unlink(missing_ok=True)
    return False


def download_all(fetch, options, targets):
    results = []
    for star, source_id in targets.items():
        for product in PRODUCTS:
            success = download_product(fetch, star, source_id, product, options)
            results.append((star, product, success))
    return results


def print_summary(results, output):
    print('\nDOWNLOAD SUMMARY')
    for star, product, success in results:
        print(f'{star:15s} {product:20s} {"SUCCESS" if success else "FAILED"}')
    print(f'Output directory: {output.expanduser().resolve()}')


def main(argv=None):
    options = parse_arguments(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    load_dotenv(options.env_file, interpolate=False)
    try:
        targets = load_targets(options.input)
        if options.provider == 'esa':
            with esa_connection() as client:
                def fetch(source_id, product, destination):
                    fetch_esa_product(client, source_id, product, destination)
                results = download_all(fetch, options, targets)
        else:
            from gaia_aip import aip_connection, fetch_aip_product
            token = require_setting('AIP_TOKEN').strip()
            with aip_connection(token, options.timeout) as session:
                def fetch(source_id, product, destination):
                    fetch_aip_product(session, source_id, product, destination,
                                      options.timeout)
                results = download_all(fetch, options, targets)
    except ValueError as error:
        LOG.error('%s', error)
        return 1
    except Exception as error:
        LOG.error('Provider connection failed (%s)', type(error).__name__)
        return 1
    print_summary(results, options.output)
    return 0 if all(success for _, _, success in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
