import requests
import json
from settings.config import config
from backend.util.request_util import test_request
import logging
log = logging.getLogger(__name__)

class Sonarr_API:
    '''Sonarr api for removing single seasons, or a whole show once it is empty.'''

    def __init__(self, base_url=config.SONARR_URL, api_key=config.SONARR_KEY):
        if not base_url:
            raise ValueError("SONARR_URL is not set")
        self.base_url = base_url + "/api/v3"
        self.headers = {
            "X-Api-Key": api_key,
            "Content-Type": "application/json"
        }

    def _get_resp(self, endpoint, params=None) -> dict | list | None:
        url = f"{self.base_url}{endpoint}"

        try:
            resp = requests.get(url, headers=self.headers, params=params, timeout=15)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.Timeout:
            log.error("Sonarr API request timed out.")
            return None
        except json.JSONDecodeError as e:
            log.error(f"Invalid JSON returned from Sonarr: {e}")
            return None
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Sonarr API request: {e}")
            return None

    def _put(self, endpoint, body) -> bool:
        url = f"{self.base_url}{endpoint}"
        try:
            resp = requests.put(url, headers=self.headers, json=body, timeout=15)
            resp.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Sonarr PUT request: {e}")
            return False

    def _delete(self, endpoint, params=None, body=None) -> bool:
        url = f"{self.base_url}{endpoint}"
        try:
            # sonarr responds after the files are gone, which is slow if the drives are spun down
            resp = requests.delete(url, headers=self.headers, params=params, json=body, timeout=120)
            resp.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Sonarr DELETE request: {e}")
            return False

    def test_connection(self) -> str | None:
        '''What is wrong with the connection, None if it works'''
        data, error = test_request(f"{self.base_url}/system/status", headers=self.headers)
        if not error and data.get('appName') != "Sonarr":
            return "This is not Sonarr, check the URL"
        return error

    def get_api_query(self, query, params={}) -> dict | list | None:
        query = query.strip().lower()
        match query:
            # all shows, each has its seasons and if they are monitored
            case 'get_series':
                return self._get_resp("/series")

            # episode files of a show. requires params={'seriesId': x} where x is the sonarr id
            case 'get_episode_files':
                return self._get_resp("/episodefile", params=params)

            # episodes of a season. requires params={'seriesId': x, 'seasonNumber': y}
            case 'get_episodes':
                return self._get_resp("/episode", params=params)

            case catchall:
                log.exception(f"Unknown api query: {catchall}")
                raise ValueError(f"Unknown api query: {catchall}")

    def find_by_external_id(self, ids: dict, all_series: list) -> dict | None:
        '''Find a show in get_series where at least one id matches and none of the others disagree'''
        for series in all_series:
            pairs = [(ids.get('tvdb'), series.get('tvdbId')),
                     (ids.get('tmdb'), series.get('tmdbId')),
                     (ids.get('imdb'), series.get('imdbId'))]
            matches = [str(a) == str(b) for a, b in pairs if a and b]
            if any(matches):
                if not all(matches):
                    log.error(f"ID mismatch for {series['title']}: {pairs}")
                    return None
                return series
        log.error(f"Could not find show in Sonarr with ids={ids}")
        return None

    def unmonitor_season(self, series: dict, season_number: int) -> bool:
        '''Stop Sonarr from downloading the season again'''
        for season in series['seasons']:
            if season['seasonNumber'] == season_number:
                season['monitored'] = False
        if not self._put(f"/series/{series['id']}", series):
            return False

        # episodes can be monitored on their own even if the season is not
        episodes = self.get_api_query('get_episodes', {'seriesId': series['id'], 'seasonNumber': season_number})
        if not episodes:
            log.error(f"No episodes returned from Sonarr for {series['title']} season {season_number}")
            return False
        return self._put("/episode/monitor", {'episodeIds': [e['id'] for e in episodes], 'monitored': False})

    def delete_season(self, series: dict, season_number: int, files: list) -> bool:
        '''Unmonitor the season then delete the given episode files'''
        if not self.unmonitor_season(series, season_number):
            log.error(f"Failed to unmonitor {series['title']} season {season_number}, aborting removal")
            return False
        return self._delete("/episodefile/bulk", body={'episodeFileIds': [f['id'] for f in files]})

    def delete_series(self, sonarr_id) -> bool:
        '''Delete the show and its folder'''
        return self._delete(f"/series/{sonarr_id}", params={'deleteFiles': 'true'})
