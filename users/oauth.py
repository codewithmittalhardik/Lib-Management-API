import json
import re
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from rest_framework import serializers

User = get_user_model()

OAUTH_ONBOARDING_SALT = "oauth-onboarding"
OAUTH_ONBOARDING_MAX_AGE = 600


def validate_redirect_uri(redirect_uri):
    """Ensure redirect_uri is a valid http(s) URL matching ALLOWED_REDIRECT_ORIGINS."""
    if not redirect_uri:
        raise serializers.ValidationError(
            {"redirect_uri": ["redirect_uri is required."]}
        )

    parsed = urllib.parse.urlparse(redirect_uri)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise serializers.ValidationError(
            {"redirect_uri": ["Invalid redirect_uri."]}
        )

    origin = f"{parsed.scheme}://{parsed.netloc}".lower()
    allowed = {
        item.rstrip("/").lower()
        for item in getattr(settings, "ALLOWED_REDIRECT_ORIGINS", [])
        if item
    }
    if origin not in allowed:
        raise serializers.ValidationError(
            {"redirect_uri": ["redirect_uri origin is not allowed."]}
        )

    return redirect_uri


def _http_json_request(url, method="GET", data=None, headers=None):
    request_headers = {
        "Accept": "application/json",
        "User-Agent": "LibraryManagementAPI/1.0",
        **(headers or {}),
    }
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        request_headers.setdefault(
            "Content-Type",
            "application/x-www-form-urlencoded",
        )

    req = urllib.request.Request(
        url,
        data=body,
        headers=request_headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise serializers.ValidationError(
            {"detail": f"OAuth provider returned HTTP {exc.code}."}
        ) from exc
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        raise serializers.ValidationError(
            {"detail": "Failed to communicate with OAuth provider."}
        ) from exc


def _split_name(full_name):
    cleaned = (full_name or "").strip()
    if not cleaned:
        return "", ""
    parts = cleaned.split(" ", 1)
    return parts[0], parts[1].strip() if len(parts) > 1 else ""


def exchange_google_code(code, redirect_uri):
    client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
    client_secret = getattr(settings, "GOOGLE_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise serializers.ValidationError(
            {"detail": "Google OAuth is not configured on the server."}
        )

    token_data = _http_json_request(
        "https://oauth2.googleapis.com/token",
        method="POST",
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    access_token = token_data.get("access_token")
    if not access_token:
        raise serializers.ValidationError(
            {"code": ["Failed to exchange Google authorization code."]}
        )

    userinfo = _http_json_request(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    provider_uid = userinfo.get("sub")
    email = (userinfo.get("email") or "").strip()
    email_verified = userinfo.get("email_verified")

    if not provider_uid or not email:
        raise serializers.ValidationError(
            {"email": ["Google account did not return an email."]}
        )
    if email_verified is not True:
        raise serializers.ValidationError(
            {"email": ["Google account email is not verified."]}
        )

    first_name = (userinfo.get("given_name") or "").strip()
    last_name = (userinfo.get("family_name") or "").strip()
    if not first_name and not last_name and userinfo.get("name"):
        first_name, last_name = _split_name(userinfo.get("name"))

    return {
        "provider": "google",
        "provider_uid": str(provider_uid),
        "email": email,
        "first_name": first_name,
        "last_name": last_name,
        "preferred_username": email.split("@", 1)[0],
    }


def exchange_github_code(code, redirect_uri):
    client_id = getattr(settings, "GITHUB_CLIENT_ID", "")
    client_secret = getattr(settings, "GITHUB_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        raise serializers.ValidationError(
            {"detail": "GitHub OAuth is not configured on the server."}
        )

    token_data = _http_json_request(
        "https://github.com/login/oauth/access_token",
        method="POST",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        },
        headers={"Accept": "application/json"},
    )
    access_token = token_data.get("access_token")
    if not access_token or token_data.get("error"):
        raise serializers.ValidationError(
            {"code": ["Failed to exchange GitHub authorization code."]}
        )

    gh_headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
    }
    user_data = _http_json_request(
        "https://api.github.com/user",
        headers=gh_headers,
    )
    provider_uid = user_data.get("id")
    if not provider_uid:
        raise serializers.ValidationError(
            {"detail": "GitHub account did not return a user ID."}
        )

    emails_data = _http_json_request(
        "https://api.github.com/user/emails",
        headers=gh_headers,
    )
    email = ""
    if isinstance(emails_data, list):
        primary_verified = next(
            (
                entry.get("email")
                for entry in emails_data
                if entry.get("primary") and entry.get("verified") and entry.get("email")
            ),
            None,
        )
        any_verified = next(
            (
                entry.get("email")
                for entry in emails_data
                if entry.get("verified") and entry.get("email")
            ),
            None,
        )
        email = (primary_verified or any_verified or "").strip()

    if not email:
        raise serializers.ValidationError(
            {"email": ["GitHub account does not have a verified email address."]}
        )

    first_name, last_name = _split_name(user_data.get("name"))
    preferred_username = (user_data.get("login") or email.split("@", 1)[0]).strip()

    return {
        "provider": "github",
        "provider_uid": str(provider_uid),
        "email": email,
        "first_name": first_name,
        "last_name": last_name,
        "preferred_username": preferred_username,
    }


def exchange_oauth_code(provider, code, redirect_uri):
    if provider == "google":
        return exchange_google_code(code, redirect_uri)
    if provider == "github":
        return exchange_github_code(code, redirect_uri)
    raise serializers.ValidationError(
        {"provider": ["Unsupported OAuth provider."]}
    )


def build_suggested_username(preferred, email):
    raw = (preferred or "").strip() or (email.split("@", 1)[0] if "@" in email else "user")
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw).strip("_").lower()
    if len(cleaned) < 3:
        cleaned = f"{cleaned or 'user'}_user"
    base = cleaned[:140]

    candidate = base
    suffix = 1
    while User.objects.filter(username__iexact=candidate).exists():
        candidate = f"{base[:140 - len(str(suffix)) - 1]}_{suffix}"
        suffix += 1
    return candidate


def sign_onboarding_payload(payload):
    signer = TimestampSigner(salt=OAUTH_ONBOARDING_SALT)
    return signer.sign_object(payload)


def unsign_onboarding_token(token):
    signer = TimestampSigner(salt=OAUTH_ONBOARDING_SALT)
    try:
        return signer.unsign_object(token, max_age=OAUTH_ONBOARDING_MAX_AGE)
    except SignatureExpired as exc:
        raise serializers.ValidationError(
            {"onboarding_token": ["Onboarding token has expired. Please sign in again."]}
        ) from exc
    except BadSignature as exc:
        raise serializers.ValidationError(
            {"onboarding_token": ["Invalid onboarding token."]}
        ) from exc
