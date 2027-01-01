from .media_obj import *
from backend.api.plex_api import Plex_API
from backend.api.jellyfin_api import Jellyfin_API
from backend.api.tautulli_api import Tautulli_API
from backend.api.tmdb_api import Tmdb_API
from backend.api.sonarr_api import Sonarr_API
from backend.api.radarr_api import Radarr_API
from backend.api.seerr_api import Seerr_API
from backend.api.os_storage import OS_Storage
import os
import sqlite3
import logging
log = logging.getLogger(__name__)

class Library():
    def __init__(self):
        self.movies = []
        self.shows = []

    def __str__(self):
        res = f'Movies ({len(self.movies)} total):\n'
        for m in self.movies:
            res += f'{str(m)}\n'

        res += f'Shows ({len(self.shows)} total):\n'
        for s in self.shows:
            res += f'{str(s)}\n'
        return res.rstrip()

    def __eq__(self, other):
        if not isinstance(other, Library):
            return False

        if len(self.movies) != len(other.movies):
            return False
        if len(self.shows) != len(other.shows):
            return False

        for movie in self.movies:
            found = False
            for other_movie in other.movies:
                if movie == other_movie:
                    found = True
                    break
            if not found:
                log.warning(f"Failed to match: {movie.title}")
                return False

        for show in self.shows:
            found = False
            for other_show in other.shows:
                if show == other_show:
                    found = True
                    break
            if not found:
                log.warning(f"Failed to match: {show.title}")
                return False

        return True

    def movies_and_seasons(self) -> list:
        '''Everything that can be removed on its own'''
        seasons = []
        for show in self.shows:
            seasons += show.seasons
        return self.movies + seasons

    def build_from_plex(self) -> None:
        if self.movies != [] or self.shows != []:
            raise ValueError(f"Media list is not empty")

        p = Plex_API()
        o = OS_Storage()

        libraries = p.get_api_query('get_libraries')
        if not isinstance(libraries, dict):
            log.error("Failed to fetch Plex libraries")
            raise ValueError("Failed to fetch Plex libraries")

        for lib in libraries['Directory']:
            lib_type = lib['title']

            if lib_type == 'Movies' or lib_type == 'TV Shows':
                media_items = p.get_api_query('get_library_items', {'section_id': lib['key']})
                if not isinstance(media_items, list):
                    log.error(f"Failed to fetch Plex library items for section {lib['key']}")
                    continue

                for media in media_items:

                    if lib_type == 'Movies':
                        media_obj = Movie(media['title'])
                        media_obj.path = media['Media'][0]['Part'][0]['file']

                    elif lib['title'] == 'TV Shows':
                        media_obj = Show(media['title'])

                        children = p.get_api_query('get_children', {'rating_key': media['ratingKey']})
                        if not children:
                            # going on without them would clear their exemptions from the database
                            log.error(f"Failed to fetch Plex children for {media['title']}")
                            raise ValueError(f"Failed to fetch Plex children for {media['title']}")

                        for c in children:
                            season = Season(f"{media['title']} - {c['title']}")
                            season.show = media_obj
                            season.season_number = c.get('index')

                            season.rating_key = c.get('ratingKey')
                            season.added_on = c.get('addedAt')
                            season.last_watched = c.get('lastViewedAt')

                            season.path = p.get_path(c.get('ratingKey'))

                            try:
                                season.size = o.get_size(o.get_true_path(season.path))
                            except:
                                log.error(f"Failed to find file size with plex path: {season.title}, {media_obj.title}")

                            for i in c.get('Guid') or []:
                                id = i.get('id')
                                if id.startswith('tmdb://'):
                                    season.ids['tmdb'] = id.split('tmdb://')[-1]
                                elif id.startswith('tvdb://'):
                                    season.ids['tvdb'] = id.split('tvdb://')[-1] 
                            
                            media_obj.seasons.append(season)

                    # settings for both movies and shows
                    media_obj.library_key = int(lib['key'])

                    media_obj.rating_key = media.get('ratingKey')
                    media_obj.added_on = media.get('addedAt')
                    media_obj.last_watched = media.get('lastViewedAt') # json var exists there is value
                    
                    media_obj.path = p.get_path(media.get('ratingKey'))

                    try:
                        media_obj.size = o.get_size(o.get_true_path(media_obj.path))
                    except:
                        logging.exception(f"Failed to find file size with plex: {media_obj.title}")


                    for i in media.get('Guid') or []:
                        id = i.get('id')
                        if id.startswith('tmdb://'):
                            media_obj.ids['tmdb'] = id.split('tmdb://')[-1]
                        elif id.startswith('tvdb://'):
                            media_obj.ids['tvdb'] = id.split('tvdb://')[-1] 
                        elif id.startswith('imdb://'):
                            media_obj.ids['imdb'] = id.split('imdb://')[-1]

                    if lib_type == 'Movies':
                        self.movies.append(media_obj)
                    elif lib_type == 'TV Shows':
                        self.shows.append(media_obj)

    def build_from_jellyfin(self) -> None:
        if self.movies != [] or self.shows != []:
            raise ValueError(f"Media list is not empty")

        j = Jellyfin_API()
        o = OS_Storage()

        vfs = j.get_api_query('VirtualFolders')
        if not vfs:
            log.error("Failed to fetch Jellyfin virtual folders")
            raise ValueError("Failed to fetch Jellyfin virtual folders")

        for vf in vfs:

            lib_type = vf['Name']

            season_data = []

            if lib_type == 'Movies' or lib_type == 'Shows':
                resp = j.get_api_query('items', {'parent_id': vf['ItemId']})
                if not isinstance(resp, dict):
                    log.error(f"Failed to fetch Jellyfin items for {vf.get('Name')}")
                    continue

                for media in resp['Items']:
                    if lib_type == 'Movies':
                        media_obj = Movie(media['Name'])
                        media_obj.path = media.get('Path')
                        provider_ids = media.get('ProviderIds') or {}
                        media_obj.ids = {'imdb': provider_ids.get('Imdb'),
                                         'tmdb': provider_ids.get('Tmdb')}
                        media_obj.jellyfin_id = media.get('Id')
                        self.movies.append(media_obj)

                    elif lib_type == 'Shows':
                        if media['Type'] == 'Series':
                            media_obj = Show(media['Name'])
                            media_obj.path = media.get('Path')
                            provider_ids = media.get('ProviderIds') or {}
                            media_obj.ids = {'imdb': provider_ids.get('Imdb'),
                                             'tmdb': provider_ids.get('Tmdb'),
                                             'tvdb': provider_ids.get('Tvdb')}
                            media_obj.jellyfin_id = media.get('Id')
                            self.shows.append(media_obj)
                        
                        elif media['Type'] == 'Season':
                            season_data.append(media)
                    
                    # Both movies and shows
                    try:
                        media_obj.size = o.get_size(o.get_true_path(media_obj.path))
                    except:
                        log.error(f"Failed to find file size with jellyfin path: {media_obj.title}")

            # After basic parsing add seasons to series, they seem to come after the show but to be safe I am doing seperate
            for season in season_data:
                
                # Find parent object from list
                parent_obj = None
                for show in self.shows:

                    if not isinstance(show, Show):
                        log.exception(f'Expected only shows but found {show}')
                        raise TypeError
    
                    if season.get('SeriesId') == show.jellyfin_id:
                        parent_obj = show
                        break

                if parent_obj is None:
                    log.exception(f"Failed to find parent for {season}")
                    raise ValueError
                
                season_obj = Season(season['Name'])
                season_obj.path = season.get('Path')
                season_obj.ids = {'tvdb': (season.get('ProviderIds') or {}).get('Tvdb')}
                season_obj.jellyfin_id = season.get('Id')

                try:
                    season_obj.size = o.get_size(o.get_true_path(season_obj.path))
                except:
                    log.error(f"Failed to find file size with plex path: {season_obj.title}, {parent_obj.title}")

                parent_obj.seasons.append(season_obj)

    def update_from_tautulli(self) -> None:
        t = Tautulli_API()
        
        def update_from_tautulli_helper(media, t_dat) -> None:
            try:
                t_last_watched = t_dat['data'][0]['started'] # was date before started
            except (IndexError, TypeError):
                # tautulli has no record, validate plex agrees otherwise there is a problem
                if media.last_watched is not None:
                    log.warning(f"Plex has a watch date but Tautulli does not: {media.title}")
                return

            BUFFER_SECONDS = 7200 

            if media.last_watched is None or t_last_watched > media.last_watched:
                media.last_watched = t_last_watched
            elif t_last_watched < (media.last_watched - BUFFER_SECONDS):
                log.warning(f"Plex has a significantly newer watch date than Tautulli: {media.title}, difference: {media.last_watched - t_last_watched}s")

        for movie in self.movies:
            t_dat = t.get_api_query('get_history', {'rating_key': movie.rating_key})
            update_from_tautulli_helper(movie, t_dat)
            
        for show in self.shows:
            t_show_dat = t.get_api_query('get_history', {'grandparent_rating_key': show.rating_key})
            update_from_tautulli_helper(show, t_show_dat)
             
            for season in show.seasons:
                t_season_dat = t.get_api_query('get_history', {'parent_rating_key': season.rating_key})
                update_from_tautulli_helper(season, t_season_dat)

                # unwatched seasons may be up next for someone, so use the date from the show
                if season.last_watched is None:
                    season.last_watched = show.last_watched

    def update_poster_urls(self) -> None:
        t = Tmdb_API()

        def resolve_poster(item, media_type: str) -> str | None:
            poster = None
            if item.ids.get('tmdb'):
                poster = t.get_poster_url(item.ids.get('tmdb'), media_type)
            if not poster and item.ids.get('imdb'):
                poster = t.get_poster_url_by_imdb(item.ids.get('imdb'), media_type)
            if not poster:
                log.error(f"Failed to get poster via tmdb or imdb id: {item.title}")
            return poster

        for movie in self.movies:
            movie.poster_url = resolve_poster(movie, 'movie')

        for show in self.shows:
            show.poster_url = resolve_poster(show, 'tv')

    def update_exempt_status(self, db_path: str) -> None:
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            # check if exempt table exists
            table = conn.execute("""
                SELECT name FROM sqlite_master 
                WHERE type='table' AND name='exempt'
            """).fetchone()
            if not table:
                log.warning("Exempt table does not exist in database, skipping exempt status update")
                conn.close()
                return
            exempt_keys = {row['rating_key'] for row in conn.execute("SELECT rating_key FROM exempt").fetchall()}
            conn.close()
        except Exception as e:
            log.error(f"Failed to read exempt table from database: {e}")
            return
    
        for media in self.shows + self.movies_and_seasons():
            if media.rating_key in exempt_keys:
                media.removal_exempt = True
                log.debug(f"Marked as exempt: {media.title}")

    def update_removal_scheduled_status(self, db_path: str) -> None:
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            table = conn.execute("""
                SELECT name FROM sqlite_master 
                WHERE type='table' AND name='removal_queue'
            """).fetchone()
            if not table:
                log.warning("Removal Queue table does not exist in database, skipping removal status update")
                conn.close()
                return
            removal_rows = {row['rating_key']: row['queued_at'] for row in conn.execute("SELECT rating_key, queued_at FROM removal_queue").fetchall()}
            conn.close()
        except Exception as e:
            log.error(f"Failed to read removal_queue table from database: {e}")
            return
        for media in self.shows + self.movies_and_seasons():
            if media.rating_key in removal_rows:
                media.removal_scheduled = removal_rows[media.rating_key]
                log.debug(f"Marked for removal: {media.title} at {media.removal_scheduled}")

    def update_seasons_from_shows(self) -> None:
        '''Seasons follow their show unless they were exempted or scheduled on their own'''
        for show in self.shows:
            for season in show.seasons:
                if season.removal_exempt or season.removal_scheduled > -1:
                    continue
                if show.removal_exempt:
                    season.removal_exempt = True
                # seasons added after the request are not part of it
                elif show.removal_scheduled > -1 and season.added_on < show.removal_scheduled:
                    season.removal_scheduled = show.removal_scheduled

    def update_deletion_scores(self, ordering: list) -> None:
        all_media = self.movies_and_seasons()
        
        for item in ordering:
            field, weight, required = item['field'], item['weight'], item['required']
            
            # collect all values for this field
            values = []
            for media in all_media:
                value = getattr(media, field, None)
                if not value:
                    if required:
                        log.exception(f"Ordering field '{field}' missing on: {media.title}")
                        raise ValueError
                else:
                    values.append(value)
            
            # NOTE: Basic normalization right now (should I z-score for file size outliers?)
            min_val, max_val = min(values), max(values)
            span = max_val - min_val
            
            # apply normalized value * weight to each media's score
            for media in all_media:

                # Avoiding type error adding float to None but I want to keep intializing to null
                if media.deletion_score is None: media.deletion_score = 0

                value = getattr(media, field, None)
                if value and span > 0:
                    media.deletion_score += ((value - min_val) / span) * weight
        
        # shifting by more than the full score range moves to top or bottom of list but keeps order
        shift = sum(abs(item['weight']) for item in ordering) + 1
        for media in all_media:
            if media.removal_exempt and media.removal_scheduled > -1:
                log.error(f"Media marked both exempt and scheduled for removal: {media.title}")
                raise ValueError
            if media.removal_scheduled > -1:
                media.deletion_score -= shift
            if media.removal_exempt:
                media.deletion_score += shift

        # shows are only scored for sorting in the front end, use the season closest to removal
        for show in self.shows:
            show.deletion_score = min(s.deletion_score for s in show.seasons)

    def jellyfin_ids_to_pl(self, other):
        '''Takes a jellyfin library and addes the jellyfin ids to this library'''
        if self != other:
            log.exception(f"Libraries must be equivalent")
            raise ValueError

        for movie in self.movies:
            for other_movie in other.movies:
                if movie == other_movie:
                    movie.jellyfin_id = other_movie.jellyfin_id
                    break

        for show in self.shows:
            for other_show in other.shows:
                if show == other_show:
                    show.jellyfin_id = other_show.jellyfin_id
                    for season in show.seasons:
                        for other_season in other_show.seasons:
                            if season == other_season:
                                season.jellyfin_id = other_season.jellyfin_id
                                break
                    break

    def remove_media(self, media, dry_run: bool) -> bool:
        '''Remove a movie or season and its files. Dry run does all the same checks but stops before removing.'''
        if isinstance(media, Season):
            return self._remove_season(media, dry_run)
        return self._remove_movie(media, dry_run)

    def _remove_movie(self, movie, dry_run: bool) -> bool:
        r = Radarr_API()
        radarr_movie = r.find_by_external_id(movie.ids)
        if radarr_movie is None:
            return False

        # a bad match in plex could point to some other movie, so the folder has to match too
        plex_dir = os.path.basename(os.path.dirname(movie.path))
        radarr_dir = os.path.basename(radarr_movie['path'])
        if plex_dir != radarr_dir:
            log.error(f"Path mismatch for {movie.title}: Plex has {plex_dir}, Radarr has {radarr_dir}")
            return False

        if dry_run:
            log.info(f"Dry run, would remove {radarr_movie['path']} with Radarr")
            return False

        if not r.delete_movie(radarr_movie['id']):
            return False
        self._clear_from_seerr(movie)
        return True

    def _remove_season(self, season, dry_run: bool) -> bool:
        show = season.show
        s = Sonarr_API()
        series = s.find_by_external_id(show.ids)
        if series is None:
            return False

        episode_files = s.get_api_query('get_episode_files', {'seriesId': series['id']}) or []
        season_files = [f for f in episode_files if f['seasonNumber'] == season.season_number]
        if not season_files:
            log.error(f"No files found in Sonarr for {season.title}")
            return False

        # plex and sonarr can number seasons differently, so the folder has to match too
        plex_dir = season.path.split('/')[-2:]
        for f in season_files:
            sonarr_dir = os.path.dirname(f['path']).split('/')[-2:]
            if plex_dir != sonarr_dir:
                log.error(f"Path mismatch for {season.title}: Plex has {plex_dir}, Sonarr has {sonarr_dir}")
                return False

        if dry_run:
            log.info(f"Dry run, would remove {len(season_files)} episode files in {season.path} with Sonarr")
            return False

        if not s.delete_season(series, season.season_number, season_files):
            return False

        # remove the show as well if that was the last of it
        show.seasons = [other for other in show.seasons if other is not season]
        files_left = s.get_api_query('get_episode_files', {'seriesId': series['id']})
        if not show.seasons and files_left == []:
            log.info(f"No seasons left, removing {show.title} from Sonarr")
            if s.delete_series(series['id']):
                self._clear_from_seerr(show)
        return True

    def _clear_from_seerr(self, media) -> None:
        '''Clear the old request so the media can be requested again'''
        s = Seerr_API()
        seerr_item = s.find_by_external_id(media.rating_key, media.ids)
        if seerr_item is not None:
            s.clear_media(seerr_item['id'])

    def trigger_media_refresh(self, media):
        # refresh the whole show so it is also noticed if the show is gone
        if isinstance(media, Season):
            media = media.show

        p = Plex_API()
        j = Jellyfin_API()
        if p.refresh_section_path(media.library_key, media.path) != True:
            log.error(f"Failed to trigger plex refresh for {media}")
        if j.refresh_item(media.jellyfin_id) != True:
            log.error(f"Failed to trigger jellyfin refresh for {media}")
