"""Encrypted API key storage via QgsAuthManager with DPAPI and env var fallback."""

import base64
import logging
import os
from qgis.core import QgsApplication, QgsSettings

_LOGGER = logging.getLogger(__name__)

ENV_VAR_MAP = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openai_compatible": "OPENROUTER_API_KEY",
}


def _dpapi_protect(plain: str) -> str:
    """Encrypt *plain* for the current Windows user account via CryptProtectData."""
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    raw = plain.encode("utf-8")
    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = DATA_BLOB(len(raw), in_buf)
    out_blob = DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "AIGIS_API_KEY",
        None,
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError("CryptProtectData failed")
    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return base64.b64encode(encrypted).decode("ascii")


def _dpapi_unprotect(encoded: str) -> str:
    """Decrypt a Windows DPAPI-protected string."""
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    raw = base64.b64decode(encoded.encode("ascii"))
    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = DATA_BLOB(len(raw), in_buf)
    out_blob = DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError("CryptUnprotectData failed")
    try:
        plain = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return plain.decode("utf-8")


def _auth_mgr_ready():
    auth_mgr = QgsApplication.authManager()
    if auth_mgr is None:
        return None
    try:
        if auth_mgr.isDisabled() or not auth_mgr.masterPasswordIsSet():
            return None
    except Exception:
        return None
    return auth_mgr


def get_api_key(provider: str) -> str:
    """Read API key for *provider* from QgsAuthManager, local DPAPI store, or env var."""
    key_name = (provider or "").strip().lower()
    if not key_name:
        return ""

    auth_mgr = _auth_mgr_ready()
    if auth_mgr is not None:
        try:
            val = auth_mgr.authSetting(f"aigis/apikey/{key_name}", "", True)
            if val and str(val).strip():
                return str(val).strip()
        except Exception as exc:
            _LOGGER.debug("QgsAuthManager read failed for %s: %s", key_name, exc)

    s = QgsSettings()
    if os.name == "nt":
        dpapi_val = str(s.value(f"aigis/apikey_dpapi/{key_name}", "", type=str) or "").strip()
        if dpapi_val:
            try:
                plain = _dpapi_unprotect(dpapi_val).strip()
                if plain:
                    return plain
            except Exception as exc:
                _LOGGER.debug("DPAPI decrypt failed for %s: %s", key_name, exc)
    else:
        local_val = str(s.value(f"aigis/apikey_local/{key_name}", "", type=str) or "").strip()
        if local_val:
            try:
                plain = base64.b64decode(local_val.encode("ascii")).decode("utf-8").strip()
                if plain:
                    return plain
            except Exception as exc:
                _LOGGER.debug("Local key decode failed for %s: %s", key_name, exc)

    env_name = ENV_VAR_MAP.get(key_name, "")
    if env_name:
        return os.environ.get(env_name, "").strip()
    return ""


def set_api_key(provider: str, api_key: str) -> bool:
    """Store API key for *provider* securely without failing on unset master password."""
    key_name = (provider or "").strip().lower()
    if not key_name:
        return False
    clean = str(api_key or "").strip()
    s = QgsSettings()

    if not clean:
        s.remove(f"aigis/apikey_dpapi/{key_name}")
        s.remove(f"aigis/apikey_local/{key_name}")
        auth_mgr = _auth_mgr_ready()
        if auth_mgr is not None:
            try:
                auth_mgr.removeAuthSetting(f"aigis/apikey/{key_name}")
            except Exception as exc:
                _LOGGER.debug("QgsAuthManager remove failed for %s: %s", key_name, exc)
        return True

    auth_mgr = _auth_mgr_ready()
    if auth_mgr is not None:
        try:
            if auth_mgr.storeAuthSetting(f"aigis/apikey/{key_name}", clean, True):
                s.remove(f"aigis/apikey_dpapi/{key_name}")
                s.remove(f"aigis/apikey_local/{key_name}")
                return True
        except Exception as exc:
            _LOGGER.debug("QgsAuthManager store failed for %s: %s", key_name, exc)

    if os.name == "nt":
        try:
            s.setValue(f"aigis/apikey_dpapi/{key_name}", _dpapi_protect(clean))
            return True
        except Exception:
            return False

    try:
        encoded = base64.b64encode(clean.encode("utf-8")).decode("ascii")
        s.setValue(f"aigis/apikey_local/{key_name}", encoded)
        return True
    except Exception:
        return False


def clear_all_api_keys() -> None:
    """Remove all stored AIGIS API keys from QgsSettings and QgsAuthManager."""
    s = QgsSettings()
    for prefix in ("aigis/apikey_dpapi", "aigis/apikey_local"):
        s.beginGroup(prefix)
        s.remove("")
        s.endGroup()

    auth_mgr = _auth_mgr_ready()
    if auth_mgr is not None:
        for provider in ENV_VAR_MAP:
            try:
                auth_mgr.removeAuthSetting(f"aigis/apikey/{provider}")
            except Exception as exc:
                _LOGGER.debug("QgsAuthManager clear failed for %s: %s", provider, exc)
