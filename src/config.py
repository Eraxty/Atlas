import json
import os
import secrets
import stat
from pathlib import Path

from src.paths import app_dir

BASE_DIR = app_dir()
config_file = BASE_DIR / "config.json"
DATA_DIR = BASE_DIR / "data"
SERVICE = "atlas"

KEYRING_AVAILABLE = False
try:
    import keyring
    KEYRING_AVAILABLE = True
except ImportError:
    pass


def _stored_config():
    if not config_file.exists():
        return {}

    try:
        with open(config_file, "r") as f:
            data = json.load(f)

    except (OSError, ValueError, json.JSONDecodeError):
        return {}

    return data if isinstance(data, dict) else {}


def _env_config():
    host = os.environ.get("ATLAS_NNTP_HOST")
    user = os.environ.get("ATLAS_NNTP_USER")
    pwd = os.environ.get("ATLAS_NNTP_PASS")
    port = os.environ.get("ATLAS_NNTP_PORT", "563")

    if not all([host, user, pwd]):
        return None

    #creds come from env, but groups are picked in the menu and saved to config.json
    stored = _stored_config()
    mode = os.environ.get("ATLAS_INDEX_MODE") or stored.get("index_mode") or "dynamic"

    try:
        port = int(port)
    except ValueError:
        port = 563

    try:
        api_port = int(os.environ.get("ATLAS_API_PORT", "9090"))
    except ValueError:
        api_port = 9090

    env_cfg = {
        "host": host,
        "username": user,
        "password": pwd,
        "port": port,
        "group": stored.get("group") or "",
        "groups": [g for g in (stored.get("groups") or []) if g],
        "index_mode": mode,
        "api_port": api_port,
        "api_host": os.environ.get("ATLAS_API_HOST", "127.0.0.1"),
    }

    if not env_cfg["groups"] and env_cfg["group"]:
        env_cfg["groups"] = [env_cfg["group"]]

    if stored.get("api_key"):
        env_cfg["api_key"] = stored["api_key"]

    return env_cfg


def get_api_key(config):
    key = config.get("api_key")

    if key:
        return key, False

    key = secrets.token_urlsafe(32)
    config["api_key"] = key

    tmp = config_file.with_suffix(".json.tmp")

    if not config_file.exists():
        try:
            config_file.parent.mkdir(parents = True, exist_ok = True)

            with open(tmp, "w") as f:
                json.dump({"api_key": key}, f, indent=4)

            os.replace(tmp, config_file)

        except OSError:
            pass

        return key, True

    try:
        with open(config_file, "r") as f:
            saved = json.load(f)

        saved["api_key"] = key

        with open(tmp, "w") as f:
            json.dump(saved, f, indent=4)

        os.replace(tmp, config_file)

    except (OSError, ValueError, json.JSONDecodeError):
        pass

    return key, True


def load_config():
    env_cfg = _env_config()
    
    if env_cfg:
        return env_cfg

    if not os.path.exists(config_file):
        return None

    try:
        with open(config_file, "r") as f:
            config = json.load(f)

    except (OSError, json.JSONDecodeError):
        return None

    if KEYRING_AVAILABLE:
        try:
            password = keyring.get_password(SERVICE, config.get("username", ""))
        except keyring.errors.KeyringError:
            password = None

        if password:
            config["password"] = password

    if not config.get("groups") and config.get("group"):
        config["groups"] = [config["group"]]

    if not config.get("api_host"):
        config["api_host"] = "127.0.0.1"

    return config


def save_config(host, username, password, port, group, index_mode="dynamic", groups=None, api_port=None):
    store_password = True
    existing_api_key = None

    if KEYRING_AVAILABLE:
        try:
            keyring.set_password(SERVICE, username, password)
            store_password = False
        except keyring.errors.KeyringError:
            store_password = True

    if groups is None:
        groups = [group] if group else []

    try:
        with open(config_file, "r") as f:
            existing_config = json.load(f)

        if api_port is None:
            api_port = existing_config.get("api_port")

        existing_api_key = existing_config.get("api_key")

    except (OSError, ValueError, json.JSONDecodeError):
        pass

    config = {
        "host": host,
        "username": username,
        "port": port,
        "group": group,
        "groups": [g for g in groups if g],
        "index_mode": index_mode
    }

    if api_port:
        config["api_port"] = api_port

    if existing_api_key:
        config["api_key"] = existing_api_key

    if store_password:
        config["password"] = password

    config_file.parent.mkdir(parents = True, exist_ok = True)

    tmp = config_file.with_suffix(".json.tmp")
    
    with open(tmp, "w") as f:
        json.dump(config, f, indent=4)

    if store_password:
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)

    os.replace(tmp, config_file)
