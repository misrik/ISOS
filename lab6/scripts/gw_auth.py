import json
import time
import urllib.parse
import urllib.request

TOKEN_URL = "http://localhost:8180/realms/prosthesis/protocol/openid-connect/token"
_token = {"v": None, "exp": 0.0}


def auth_header() -> dict[str, str]:
    if time.time() > _token["exp"] - 30:
        data = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": "load-generator",
                                       "client_secret": "load-test-secret"}).encode()
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=data), timeout=10) as r:
            t = json.load(r)
        _token.update(v=t["access_token"], exp=time.time() + t["expires_in"])
    return {"authorization": f"Bearer {_token['v']}"}
