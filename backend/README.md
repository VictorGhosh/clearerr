# Back end

The clearing and library scanning part

The main execution is container by clearerr.py and split in to regions:

1. Library building
    - A library object is generated using the Plex api
    - It is compared to Sonarr and Radarr to make sure everything in it can be removed. Anything that does not match is logged and skipped when selecting media
    - The library is then updated with watch statistics from Tautulli. Finaly poster urls are grabbed from TMDB
    - Pull user exemption choices from the database and deletions scores are generating using the attributes and weights defined in settings/rules.yaml
    - Write the up to date library to the database. Missing media is also remove from the db tables.
2. Scheduled Removals
    - Media marked for removal by users is deleted after 7 days even if there is enough free space, or sooner if space is needed. Set with process_scheduled_removal_after_hours in settings/rules.yaml
3. Storage check
    - Calculate library section sizes by walking the directories
    - Calculate the share usage using shutil. This value will include extra, non-media, files in the share
    - Determine if and how much clearing is needed and set a target
4. Media Selection
    - Heuristic Ranking: Orders media based on the calculated deletion scores. It selects candidates top-down until the storage target is met. "Exempt" media as defined by users is sent to the bottom of the list, but the order in maintained. Shows are ranked by season, and seasons follow the exemption or removal request of their show unless they have their own.
5. Removal
    - A dry run stops here, it only logs what would be removed
    - Movies are removed with Radarr and seasons are unmonitored and removed with Sonarr. The folder in Plex has to match or the item is skipped
    - When the last season of a show is removed the show is removed from Sonarr too
    - Seerr entries are cleared for removed movies and shows so they can be requested again
6. Validation
    - Send targeted partial updated to Plex. These trigger a search for update in only the path of the media that was removed, avoiding unneeded scans.
    - Validate that that the media is now gone
    - Final calculations confirm storage space has been cleared
7. Graphs
    - Every run ends by updating the graphs on the stats page, if Prometheus is set up
