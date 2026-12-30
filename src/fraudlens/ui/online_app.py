"""Start file for Streamlit Community Cloud only; see docs/deployment.md. On a laptop use `make app`.

It makes the demo database once per start and then runs the normal app. The project is not installed there, so the two
code folders are added to the import path first.
"""

import os
import runpy
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[3]
for folder in (ROOT / "scripts", ROOT / "src"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from fraudlens.demo.online import OnlineSetupError, build, check_passwords  # noqa: E402

prepare = st.cache_resource(build, show_spinner="Creating the demo data. This takes less than a minute.")

try:
    passwords = check_passwords(st.secrets.get("passwords"))
except (OnlineSetupError, FileNotFoundError) as error:
    st.title("FraudLens is not set up yet")
    reason = str(error) if isinstance(error, OnlineSetupError) else "There are no secrets."
    st.error(f"{reason} The owner of this app can add them; the steps are in docs/deployment.md.")
    st.stop()

os.environ.update(prepare(passwords))
runpy.run_path(str(Path(__file__).with_name("app.py")))
