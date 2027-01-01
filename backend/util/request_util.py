import requests

def test_request(url, headers=None, params=None) -> tuple[dict, str | None]:
    '''One GET request for testing a connection. Returns the json and what went wrong, None if it worked'''
    try:
        resp = requests.get(url, headers=headers, params=params, timeout=10)
    except requests.exceptions.Timeout:
        return {}, "Timed out, check the URL"
    except requests.exceptions.RequestException:
        return {}, "Could not connect, check the URL"
    except UnicodeError:
        return {}, "URL or API key has characters that are not allowed"

    if resp.status_code in (401, 403):
        return {}, "API key was not accepted"
    if not resp.ok:
        return {}, f"Failed with status {resp.status_code}, check the URL"

    try:
        data = resp.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return {}, "Something answered but not with json, check the URL"
    return data, None
