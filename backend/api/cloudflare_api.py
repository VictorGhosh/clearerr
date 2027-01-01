import jwt
from settings.config import config
import logging
log = logging.getLogger(__name__)

class Cloudflare_API:
    '''Cloudflare Access api for checking who is logged in.'''

    def __init__(self, base_url=config.CLOUDFLARE_URL, aud=config.CLOUDFLARE_AUD):
        self.base_url = base_url
        self.aud = aud
        self.keys = None
        # without these nobody is logged in and there is no admin
        if base_url and aud:
            # keeps the public keys cached and gets them again when cloudflare rotates them
            self.keys = jwt.PyJWKClient(f"{base_url}/cdn-cgi/access/certs", timeout=15)

    def get_email(self, token) -> str | None:
        '''Email from the signed token cloudflare adds to each request, None if it is not valid'''
        if not token or not self.keys:
            return None

        try:
            key = self.keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=self.aud, issuer=self.base_url,
                                options={"require": ["exp", "iss", "aud"]})
            return claims.get("email")
        except jwt.PyJWTError as e:
            log.error(f"Invalid Cloudflare token: {e}")
            return None
