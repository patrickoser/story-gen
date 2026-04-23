"""
tiktok_demo.py — Opens TikTok OAuth login for demo video recording.
Run this, log in, and record the screen for the TikTok app review.
"""
import webbrowser
import urllib.parse
import hashlib
import base64
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.config import TIKTOK_CLIENT_KEY

REDIRECT_URI = "http://localhost:8080/callback/"
SCOPE = "user.info.basic,video.upload,video.publish"

# PKCE
code_verifier = secrets.token_urlsafe(64)
code_challenge = base64.urlsafe_b64encode(
    hashlib.sha256(code_verifier.encode()).digest()
).rstrip(b"=").decode()

params = urllib.parse.urlencode({
    "client_key": TIKTOK_CLIENT_KEY,
    "scope": SCOPE,
    "response_type": "code",
    "redirect_uri": REDIRECT_URI,
    "state": "demo",
    "code_challenge": code_challenge,
    "code_challenge_method": "S256",
})

url = f"https://www.tiktok.com/v2/auth/authorize/?{params}"
print("Opening TikTok login for authorization...")
print(f"code_verifier (save this): {code_verifier}")
webbrowser.open(url)
print("Log in with your TikTok account, then stop the recording.")
