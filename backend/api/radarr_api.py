import requests
import json
from settings.config import config
import logging
log = logging.getLogger(__name__)

class Radarr_API:
    '''Radarr api for removing movies.'''

    def __init__(self, base_url=config.RADARR_URL, api_key=config.RADARR_KEY):
        if not base_url:
            raise ValueError("RADARR_URL is not set")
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
            log.error("Radarr API request timed out.")
            return None
        except json.JSONDecodeError as e:
            log.error(f"Invalid JSON returned from Radarr: {e}")
            return None
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Radarr API request: {e}")
            return None

    def _delete(self, endpoint, params=None) -> bool:
        url = f"{self.base_url}{endpoint}"
        try:
            # radarr responds after the files are gone, which is slow if the drives are spun down
            resp = requests.delete(url, headers=self.headers, params=params, timeout=120)
            resp.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            log.error(f"Error making Radarr DELETE request: {e}")
            return False

    def get_api_query(self, query, params={}) -> dict | list | None:
        query = query.strip().lower()
        match query:
            # all movies, each has its file under 'movieFile' if downloaded
            case 'get_movies':
                return self._get_resp("/movie")

            case catchall:
                log.exception(f"Unknown api query: {catchall}")
                raise ValueError(f"Unknown api query: {catchall}")

    def find_by_external_id(self, ids: dict) -> dict | None:
        '''Find a movie where at least one id matches and none of the others disagree'''
        for movie in self.get_api_query('get_movies') or []:
            pairs = [(ids.get('tmdb'), movie.get('tmdbId')),
                     (ids.get('imdb'), movie.get('imdbId'))]
            matches = [str(a) == str(b) for a, b in pairs if a and b]
            if any(matches):
                if not all(matches):
                    log.error(f"ID mismatch for {movie['title']}: {pairs}")
                    return None
                return movie
        log.error(f"Could not find movie in Radarr with ids={ids}")
        return None

    def delete_movie(self, radarr_id) -> bool:
        '''Delete the movie and its folder'''
        return self._delete(f"/movie/{radarr_id}", params={'deleteFiles': 'true'})
