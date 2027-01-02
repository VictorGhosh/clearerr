import os
import requests
import json
from settings.config import config
from backend.util.request_util import test_request
import logging
log = logging.getLogger(__name__)

class Plex_API():

    def __init__(self, base_url=config.PLEX_URL, api_key=config.PLEX_TOKEN):
        self.base_url = base_url
        self.api_key = api_key

    def _get_resp(self, endpoint=None, params={}) -> dict | None:
        # plex default is xml not json
        headers = {
            "X-Plex-Token": self.api_key,
            "Accept": "application/json" 
        }

        # http requesting and network error handling    
        try:
            resp = requests.get(f"{self.base_url}{endpoint}", headers=headers, params=params, timeout=15)
            resp.raise_for_status()

        except requests.exceptions.RequestException as e:
            log.error(f"Error making Plex API request: {e}")
            return None
        
        # json parsing and structure related errors
        try:
            data = resp.json()
            return data.get('MediaContainer', data)
        
        except json.JSONDecodeError:
            log.error("Invalid JSON returned from Plex.")
            return None

    def test_connection(self) -> str | None:
        '''What is wrong with the connection, None if it works'''
        headers = {
            "X-Plex-Token": self.api_key,
            "Accept": "application/json"
        }
        data, error = test_request(f"{self.base_url}/library/sections", headers=headers)
        if not error and 'MediaContainer' not in data:
            return "This is not Plex, check the URL"
        return error

    def get_api_query(self, query, params={}) -> dict | list | None:
        '''
        get a response to api query. valid queries:
        get_identity - no params, id of the server is under machineIdentifier
        get_libraries - no params, most data is under {'Directory': []}
        get_library_items - params section_id for library id, most data is under {Metadata: []}
        get_metadata - params rating_key for target media
        get_children - params - rating_key for target parent media

        :param params: See docstring for whats needed
        '''
        query = query.strip().lower()

        match query:
            # Id of the server, needed for links to plex
            case 'get_identity':
                return self._get_resp("/identity")

            # Library names, ids, path, etc. under {'Directory': []}
            case 'get_libraries':
                return self._get_resp("/library/sections")
            
            # Items in library including path and lastwached. most in {Metadata: []} requires params={'section_id': 'x'}
            case 'get_library_items':
                payload = {
                    'includeGuids': 1,
                    'includeAdvanced': 1
                }
                endpoint = f"/library/sections/{params['section_id']}/all"
                resp = self._get_resp(endpoint, params=payload)
                return resp.get('Metadata', []) if resp else []

            # XXX: I've been moving twards minimizing use of this in favor of adding data to payload of others
            # Full metadata for media. requires params={'rating_key': 'x'}
            case 'get_metadata':
                return self._get_resp(f"/library/metadata/{params['rating_key']}")
            
            # Children data of media at rating_key, get more with metadata. requires params={'rating_key': 'x'}
            case 'get_children':
                payload = {
                    'includeGuids': 1,
                    'includeAdvanced': 1
                }
                endpoint = f"/library/metadata/{params['rating_key']}/children"
                resp = self._get_resp(endpoint, params=payload)
                return resp.get('Metadata', []) if resp else []
            
            # All episodes of a show, requires params={'rating_key': x} the seires rating key
            case 'get_leaves':
                payload = {
                    'includeGuids': 1,
                    'includeExternalMedia': 1
                }
                endpoint = f"/library/metadata/{params['rating_key']}/allLeaves"
                resp = self._get_resp(endpoint, params=payload)
                return resp.get('Metadata', []) if resp else []

            case catchall:
                log.exception(f"Unknown api query: {catchall}")
                raise ValueError(f"Unknown api query: {catchall}")

    def refresh_section_path(self, section_id, path) -> bool:
        '''Trigger a targeted scan of a specific path in a library section.'''
        headers = {
            "X-Plex-Token": self.api_key,
            "Accept": "application/json"
        }
        try:
            resp = requests.get(
                f"{self.base_url}/library/sections/{section_id}/refresh",
                headers=headers,
                params={'path': path},
                timeout=15
            )
            resp.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            log.error(f"Error refreshing Plex section {section_id} at path {path}: {e}")
            return False
    
    def get_path(self, rating_key: str):
        '''
        Get the path for any media. Currently much better than previous versions of this function
        now requiring two api calls per (no recursion). Still not perfect because the meta data
        is available during media object generation so media type could be passed. Really just
        want to move on right now so not fixing it
        '''

        # FIXME: The main source of un-needed api calls
        resp = self.get_api_query('get_metadata', {'rating_key': rating_key})
        if not isinstance(resp, dict):
            log.exception(f"Failed to get metadata for rating_key {rating_key}")
            raise ValueError(f"Failed to get metadata for rating_key {rating_key}")
        metadata = resp['Metadata'][0]
        media_type = metadata['type']
        
        if media_type == 'movie':
            return metadata['Media'][0]['Part'][0]['file']

        paths = []

        if media_type == 'show':
            for ep in self.get_api_query('get_leaves', {'rating_key': metadata['ratingKey']}) or []:
                # back out twice for getting show path
                paths.append(os.path.dirname(os.path.dirname(ep.get("Media")[0].get("Part")[0].get("file"))))
        
        if media_type == 'season':
            for ep in self.get_api_query('get_children', {'rating_key': metadata['ratingKey']}) or []:
                paths.append(os.path.dirname(ep.get("Media")[0].get("Part")[0].get("file")))

        # validate paths are all the same
        paths = list(set(paths))
        if len(paths) != 1:
            log.exception(f"Bad path parsing found: {paths}")
            raise ValueError(f"Bad path parsing found: {paths}")
        return paths[0]