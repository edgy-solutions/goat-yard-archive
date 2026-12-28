import os
import logging
import jwt
from jwt import PyJWKClient
from typing import Optional
from fastapi import Depends, HTTPException, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

security = HTTPBearer()
optional_security = HTTPBearer(auto_error=False)

CLERK_ISSUER = os.getenv("CLERK_ISSUER")  # e.g. https://clerk.your-app.com
if not CLERK_ISSUER:
    logging.warning("CLERK_ISSUER not set. JWT verification will fail.")

_JWKS_CLIENTS = {}

def jwks_client(issuer):
    # F10: one PyJWKClient per issuer for the life of the process, so its key-set cache survives between
    # requests. The key set is cached for PyJWT's default 300 s and refetched on an unknown kid. Single keys
    # are not cached (cache_keys=False): with them cached, a key the provider removed would verify until restart.
    if issuer not in _JWKS_CLIENTS:
        _JWKS_CLIENTS[issuer] = PyJWKClient(f"{issuer}/.well-known/jwks.json", cache_keys=False)
    return _JWKS_CLIENTS[issuer]

def get_current_user_id(credentials: HTTPAuthorizationCredentials = Security(security)):
    """
    Validates the Bearer token against Clerk JWKS.
    Returns the user_id (sub) if valid.
    Returns None if invalid (allows anonymous access handling by caller if strictly needed, 
    but Security(security) usually raises 403 on missing header. 
    User requirement: 'If invalid/missing, return None (do not raise 401)'.
    So checking usage...
    """
    token = credentials.credentials
    
    try:
        # Fetch JWKS
        client = jwks_client(CLERK_ISSUER)
        signing_key = client.get_signing_key_from_jwt(token)
        
        data = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=CLERK_ISSUER,
            options={"verify_aud": False} # key is usually enough for Clerk
        )
        return data.get("sub")
    except Exception as e:
        logging.error(f"JWT Verification Failed: {e}")
        return None

async def get_optional_user_id(credentials: Optional[HTTPAuthorizationCredentials] = Security(optional_security)):
    """
    Returns user_id if valid token provided, else None.
    Does not raise 401 if header missing.
    """
    if not credentials:
        return None
    return get_current_user_id(credentials)
