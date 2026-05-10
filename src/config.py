import os
import yaml
from pathlib import Path


class Config:
    def __init__(self, path="config.yaml"):
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        server = data.get("server", {})
        self.host = server.get("host", "0.0.0.0")
        self.port = server.get("port", 3000)
        self.admin_key = server.get("admin_key", "admin123456")

        db = data.get("database", {})
        self.db_path = db.get("path", "data/oneapi.db")

        rl = data.get("rate_limit", {})
        self.rate_limit = rl.get("api", 180)
        self.rate_window = rl.get("window_seconds", 180)

        self.log_level = data.get("log", {}).get("level", "INFO")
        self.preset_channels = data.get("channels", [])
        self.preset_tokens = data.get("tokens", [])

        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            Path(db_dir).mkdir(parents=True, exist_ok=True)


config = Config()
