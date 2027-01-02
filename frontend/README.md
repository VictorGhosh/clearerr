# Front end

The web interface for Clearerr.

This is a FastAPI app that acts as the user-facing portal to the exemption list. It allows users to interact with a centralized SQLite database to mark media as exempt or for removal, so the back end cleanup script respects user preferences

- Exemption Toggle: A one-click override that saves media from the automated "deletability" scoring logic.

- Removal Requests: Marks media to be deleted, can be canceled until then. Both work on movies, shows or single seasons.

- Sync: Changes made here are saved immediately but the backend only picks them up on its next run, which is also when the frontend library is updated.

- Sorting: Media can be sorted by title or by likelihood of removal, based on their deletion scores from the last back end run. Additionally there is a search feature. Media is always segmented into collapsible "movies" and "shows" sections

- Stats: Library and disk sizes, graphs and recent removals.

- Admin Pages: Connections to set up and test the other apps, Runs to set the schedule or start a run, and Logs.

## Security

In production, this front end is exposed via a Cloudflare Tunnel with Google OAuth. Whoever logs in with ADMIN_EMAIL is admin, and so is everyone on LOCAL_ADMIN_NETWORK if that is set.

### Disclaimer

I cannot be bothered to crawl through xml projects and templates to make this visually acceptable, so the UI xml was largely written by AI.
