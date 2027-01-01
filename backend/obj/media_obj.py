from backend.api.os_storage import human_size
import logging
log = logging.getLogger(__name__)

class _Media():
    def __init__(self, title: str):
        self.title = title
        
        self.library_key: int | None = None
        self.path: str | None = None
        self.size: float | None = None

        # IDs
        self.rating_key: int | str | None = None # Plex apps
        self.jellyfin_id: str | None = None
        self.ids: dict = {} # at least tmdb and tvdb

        self.poster_url: str | None = None

        # watch data
        self.added_on: int | None = None
        self.last_watched: int | None = None

        # use setter. scaled score or -1 for exempt
        self.deletion_score: float | None = None
        self.removal_exempt: bool = False
        self.removal_scheduled: int = -1

    def __str__(self):
        partial = {
            'title': self.title,
            'rating_key': self.rating_key,
            'jellyfin_id': self.jellyfin_id,
            'added': self.added_on,
            'last_watched': self.last_watched,
            'size': human_size(self.size),
            'exempt': self.removal_exempt,
            'remove': self.removal_scheduled,
            'deletion_score': self.deletion_score,
            'poster': self.poster_url
        }
        partial.update(self.ids)
        partial.update({'path': self.path})
        return str(partial)
    
    def __repr__(self):
        return self.__str__()
    
    def __eq__(self, other):
        if not isinstance(other, type(self)):
            return False

        # FIXME: path gen has been fixed so this can be simplified.
        # Only end of paths can match because of the containers root naming. oops
        if self.path and other.path:
            tail_a = '/'.join(self.path.split('/')[-2:])
            tail_b = '/'.join(other.path.split('/')[-2:])
            if tail_a != tail_b:
                return False

        # At least one id matches (not none) and none of the filled ids do not match
        match = False
        for key in self.ids.keys() & other.ids.keys():
            a = self.ids.get(key)
            b = other.ids.get(key)
            if a is not None and b is not None:
                if a != b:
                    return False
                match = True

        return match


class Movie(_Media):
    media_type = 'movie'

    def __init__(self, title: str):
        super().__init__(title)


class Season(_Media):
    media_type = 'season'

    def __init__(self, title: str):
        super().__init__(title)
        self.show: Show | None = None
        self.season_number: int | None = None


class Show(_Media):
    media_type = 'show'

    def __init__(self, title: str):
        super().__init__(title)
        self.seasons = []

    def __str__(self):
        partial = super().__str__()
        
        seasons_str = ''
        for s in self.seasons:
            seasons_str += f"\n\t{s}"
            
        return f"{partial} - Seasons:{seasons_str}"

    def __eq__(self, other):
        if not super().__eq__(other):
            return False

        if len(self.seasons) != len(other.seasons):
            log.warning(f"Mismatched number of seasons: {self.title}")
            return False

        # each season must have equal match
        for season_a in self.seasons:
            found = False
            for season_b in other.seasons:
                if season_a == season_b:
                    found = True
                    break
            if not found:
                log.warning(f"Failed to match season: {season_a.title}, {self.title}")
                return False
        return True