"""Measure how long the queue and the case page take: `python scripts/measure_load_times.py` (after make seed-demo).

It runs the real pages on the real local database, without a browser. Drawing in the browser comes on top.
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

from streamlit.testing.v1 import AppTest

from fraudlens.settings import REPO_ROOT

APP = REPO_ROOT / "src" / "fraudlens" / "ui" / "app.py"
RUNS = 20
TARGETS = {"queue": 1.0, "case": 2.0}  # seconds


def seconds(at: AppTest) -> float:
    start = time.perf_counter()
    at.run()
    took = time.perf_counter() - start
    if at.exception or at.error:
        raise SystemExit("the page shows an error, so its time means nothing")
    return took


def main(password_file: Path = REPO_ROOT / "demo_users.txt") -> int:
    lines = password_file.read_text(encoding="utf-8").splitlines()[1:]
    passwords = {name: password for name, _, password in (line.split() for line in lines)}
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    at.text_input(key="login_username").set_value("supervisor")  # sees every case, so the slowest queue
    at.text_input(key="login_password").set_value(passwords["supervisor"])
    at.button(key="login_submit").click().run()
    cases = at.dataframe[0].value["Case"].tolist()
    times = {"queue": [seconds(at) for _ in range(RUNS)]}
    times["case"] = []
    for case_id in cases[:RUNS]:  # another case every time, so nothing can come from a cache
        at.session_state["case_id"] = int(case_id)
        at.switch_page("app_pages/case.py")
        times["case"].append(seconds(at))
    slow = False
    for page, values in times.items():
        slow |= max(values) >= TARGETS[page]
        print(
            f"{page:6} median {statistics.median(values):.2f} s, slowest {max(values):.2f} s of {len(values)} runs "
            f"(target: under {TARGETS[page]:.0f} s)"
        )
    return int(slow)


if __name__ == "__main__":
    sys.exit(main())
