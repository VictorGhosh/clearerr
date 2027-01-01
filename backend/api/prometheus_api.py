import requests
import time
from settings.config import config
from backend.util.request_util import test_request
import logging
log = logging.getLogger(__name__)

class Prometheus_API:
    '''Prometheus api for the history of the stats on /metrics. It has no login.'''

    def __init__(self, base_url=config.PROMETHEUS_URL):
        if not base_url:
            raise ValueError("PROMETHEUS_URL is not set")
        self.base_url = base_url + "/api/v1"

    def _get_resp(self, endpoint, params=None) -> dict | list | None:
        url = f"{self.base_url}{endpoint}"

        try:
            resp = requests.get(url, params=params, timeout=15)
            resp.raise_for_status()
            return resp.json()['data']['result']
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Prometheus API request: {e}")
            return None
        except (KeyError, TypeError) as e:
            log.error(f"Prometheus response structure error: {e}")
            return None

    def test_connection(self) -> str | None:
        '''What is wrong with the connection, None if it works'''
        data, error = test_request(f"{self.base_url}/query", params={'query': 'clearerr_disk_free_bytes{job="clearerr"}'})
        if error:
            return error
        if 'result' not in (data.get('data') or {}):
            return "This is not Prometheus, check the URL"
        if not data['data']['result']:
            return "Prometheus has no Clearerr stats yet, add Clearerr to prometheus.yml"
        return None

    def get_history(self, query, days) -> dict | None:
        '''Values of one stat by their timestamp, oldest first. Empty if there are none yet'''
        now = int(time.time())
        params = {'query': query, 'start': now - days * 24 * 3600, 'end': now, 'step': '10m'}
        result = self._get_resp("/query_range", params=params)
        if result is None:
            return None
        if not result:
            return {}
        return {timestamp: float(value) for timestamp, value in result[0]['values']}
