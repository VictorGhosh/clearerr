import requests
from settings.config import config
from backend.util.request_util import test_request
import logging
log = logging.getLogger(__name__)

# NOTE: This file is no longer in use. The graphs are drawn in graph_util.py with data from Prometheus now

# graphs on the stats page and their panel id in grafana/clearerr.json
GRAPHS = {
    "free_space": 1,
    "library_size": 2,
    "total_removed": 3,
}

class Grafana_API:
    '''Grafana api for drawing the graphs on the stats page. Also needs the Grafana image renderer.'''

    def __init__(self, base_url=config.GRAFANA_URL, api_key=config.GRAFANA_TOKEN):
        if not base_url:
            raise ValueError("GRAFANA_URL is not set")
        self.base_url = base_url
        self.headers = {"Authorization": f"Bearer {api_key}"}

    def test_connection(self) -> str | None:
        '''What is wrong with the connection, None if it works'''
        data, error = test_request(f"{self.base_url}/api/frontend/settings", headers=self.headers)
        if error:
            return error
        if 'rendererAvailable' not in data:
            return "This is not Grafana, check the URL"
        if not data['rendererAvailable']:
            return "Grafana has no image renderer"

        data, error = test_request(f"{self.base_url}/api/dashboards/uid/clearerr", headers=self.headers)
        if error:
            return "Could not open the Clearerr dashboard, import grafana/clearerr.json"
        return None

    def get_graph(self, panel_id) -> bytes | None:
        '''One panel of the Clearerr dashboard as a png'''
        url = f"{self.base_url}/render/d-solo/clearerr"
        params = {'panelId': panel_id, 'width': 500, 'height': 300, 'scale': 2, 'theme': 'dark', 'hideLogo': 'true'}

        try:
            # grafana opens the panel in a real browser to draw it, which is slow
            resp = requests.get(url, headers=self.headers, params=params, timeout=90)
            resp.raise_for_status()
            return resp.content
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Grafana API request: {e}")
            return None
