"""Start the local KE_uni web app."""

import os
from pathlib import Path

import uvicorn


if __name__ == "__main__":
    os.environ.setdefault("USE_NEO4J", "false")
    state_home = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    os.environ.setdefault("KE_UNI_PROFILE_DB", str(state_home / "ke-uni" / "mastery.sqlite3"))
    uvicorn.run("diagnostic_pipeline.api.main:app", host="127.0.0.1", port=8000)
