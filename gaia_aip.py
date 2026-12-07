"""AIP access using API tokens, TAP queries, and the Data Delivery service.

Protocol reference: https://gaia.aip.de/files/cms/services/data-delivery-service/
"""

import logging
from contextlib import contextmanager

import pyvo
import requests

LOG = logging.getLogger(__name__)
TAP_URL = 'https://gaia.aip.de/tap'
DELIVERY_URL = 'https://gaia.aip.de/uws/data-delivery'


class TimeoutSession(requests.Session):
    """Apply a network timeout to requests made internally by PyVO as well."""

    def __init__(self, timeout):
        super().__init__()
        self.timeout = timeout

    def request(self, method, url, **kwargs):
        if kwargs.get('timeout') is None:
            kwargs['timeout'] = self.timeout
        return super().request(method, url, **kwargs)


@contextmanager
def aip_connection(token, timeout):
    with TimeoutSession(timeout) as session:
        session.headers['Authorization'] = (
            token if token.startswith('Token ') else f'Token {token}'
        )
        response = session.get(f'{TAP_URL}/capabilities')
        LOG.info('AIP connection: HTTP %s', response.status_code)
        response.raise_for_status()
        yield session


def wait_for_job(job, timeout):
    job.run()
    job.wait(timeout=timeout)
    if job.phase != 'COMPLETED':
        job.raise_if_error()
        raise TimeoutError('AIP job did not complete within the configured timeout')
    job.raise_if_error()


def save_table(result, destination, *, spectra=False):
    table = result.to_table()
    if len(table) == 0:
        raise ValueError('No rows available for this source and product')
    if spectra:
        # Preserve variable-length and masked arrays without FITS conversion.
        result.votable.to_xml(str(destination))
    else:
        table.write(destination, format='fits', overwrite=True)


def fetch_aip_product(session, source_id, product, destination, timeout):
    """Fetch RV rows through TAP, or epoch spectra through Data Delivery."""
    source_id = int(source_id)
    service = pyvo.dal.TAPService(TAP_URL, session=session)
    jobs = []
    try:
        if product == 'radial_velocities':
            query = ('SELECT * FROM gaiadr4.rvs_epoch_parameters_single '
                     f'WHERE source_id = {source_id}')
        elif product == 'spectra':
            query = ('SELECT source_id FROM gaiadr4.gaia_source '
                     f'WHERE source_id = {source_id}')
        else:
            raise ValueError(f'Unknown product: {product}')

        tap_job = service.submit_job(query)
        jobs.append(tap_job)
        wait_for_job(tap_job, timeout)
        result = tap_job.fetch_result()
        if product == 'radial_velocities':
            save_table(result, destination)
            return
        if len(result.to_table()) == 0:
            raise ValueError('Source not found in Gaia DR4')

        response = session.post(DELIVERY_URL, data={
            'job_id': tap_job.job_id,
            'table_name': 'rvs_epoch_spectrum',
        })
        response.raise_for_status()
        delivery_job = pyvo.dal.AsyncTAPJob(response.url, session=session)
        jobs.append(delivery_job)
        wait_for_job(delivery_job, timeout)
        save_table(delivery_job.fetch_result(), destination, spectra=True)
    finally:
        for job in reversed(jobs):
            try:
                job.delete()
            except Exception:
                LOG.warning('Could not remove an AIP server job')
