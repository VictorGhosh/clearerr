import requests
import json
from settings.config import config
from backend.util.request_util import test_request
import logging
log = logging.getLogger(__name__)

class Seerr_API:
    '''Seerr api for clearing entries of removed media so they can be requested again.
    NOTE: Files are removed with Sonarr and Radarr now, delete_media is no longer in use. Single seasons
    are left for Seerr to notice, I have not found an endpoint for them even though they have seerr ids.'''

    def __init__(self, base_url=config.SEERR_URL, api_key=config.SEERR_KEY):
        if not base_url:
            raise ValueError("SEERR_URL is not set")
        self.base_url = base_url + "/api/v1"
        self.headers = {
            "X-Api-Key": api_key,
            "Content-Type": "application/json"
        }

    def _get_resp(self, endpoint, params=None) -> dict | None:
        url = f"{self.base_url}{endpoint}"

        try:
            resp = requests.get(url, headers=self.headers, params=params, timeout=15)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.Timeout:
            log.error("Seerr API request timed out.")
            return None
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Seerr API request: {e}")
            return None
        except json.JSONDecodeError as e:
            log.error(f"Invalid JSON returned from Seerr: {e}")
            return None

    def _delete(self, endpoint) -> bool:
        url = f"{self.base_url}{endpoint}"
        try:
            resp = requests.delete(url, headers=self.headers, timeout=15)
            resp.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Seerr DELETE request: {e}")
            return False

    def test_connection(self) -> str | None:
        '''What is wrong with the connection, None if it works'''
        # /status would be lighter but it works without a key
        data, error = test_request(f"{self.base_url}/media", headers=self.headers, params={'take': 1})
        if not error and 'results' not in data:
            return "This is not Seerr, check the URL"
        return error

    def get_api_query(self, query, params={}) -> dict | None:
        query = query.strip().lower()
        match query:
            case 'get_media':
                return self._get_resp("/media", params=params)  # {'take': -1} works for all one page?
            case 'get_media_by_id':
                return self._get_resp(f"/media/{params['id']}")
            case catchall:
                log.exception(f"Unknown api query: {catchall}")
                raise ValueError(f"Unknown api query: {catchall}")

    def find_by_external_id(self, rating_key, ids: dict):
        data = self.get_api_query('get_media', {'take': -1})
        if not data or not data.get('results'):
            log.error("No media returned from Seerr")
            return None
        for item in data['results']:
            if str(item.get('ratingKey')) != str(rating_key):
                continue

            # found a match, validate all ids that exist on either side
            mismatches = []
            if ids.get('tmdb') and item.get('tmdbId') and str(item['tmdbId']) != str(ids['tmdb']):
                mismatches.append(f"tmdb: expected {ids['tmdb']} got {item['tmdbId']}")
            if ids.get('tvdb') and item.get('tvdbId') and str(item['tvdbId']) != str(ids['tvdb']):
                mismatches.append(f"tvdb: expected {ids['tvdb']} got {item['tvdbId']}")
            if ids.get('imdb') and item.get('imdbId') and str(item['imdbId']) != str(ids['imdb']):
                mismatches.append(f"imdb: expected {ids['imdb']} got {item['imdbId']}")
            if mismatches:
                log.error(f"ID mismatch for rating_key {rating_key}: {', '.join(mismatches)}")
                return None
            return item
        log.error(f"Could not find media in Seerr with rating_key={rating_key}")
        return None

    def clear_media(self, seerr_id) -> bool:
        '''Remove the entry and its requests from Seerr. Does not touch files.'''
        return self._delete(f"/media/{seerr_id}")

    def delete_media(self, seerr_id) -> bool:
        '''Delete media files then remove from Seerr. Works for both movies and shows.
        NOTE: class note about removing seasons'''
        if not self._delete(f"/media/{seerr_id}/file"):
            log.error(f"File deletion failed for seerr id {seerr_id}, aborting Seerr removal")
            return False
        return self._delete(f"/media/{seerr_id}")