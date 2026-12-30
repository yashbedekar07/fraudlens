"""Imports: the analyst checks and imports files; the supervisor and the auditor see the list."""

import pandas as pd
import streamlit as st

from fraudlens.ingest.pseudonyms import SecretError
from fraudlens.ingest.validation import COLUMNS, ImportRejected, Report
from fraudlens.models.registry import ModelRegistryError
from fraudlens.services.access import may
from fraudlens.services.imports import check_transactions, import_transactions, list_imports
from fraudlens.ui import common

SHOWN_ROWS = 1000

app, user = common.open_app(), common.actor()


def show_report(report: Report) -> None:
    if report.ok:
        st.success(f"The file is valid: {report.row_count:,} rows. Nothing has been saved yet.")
    else:
        st.error("The file has errors, so nothing can be imported. Correct the file and upload it again.")
        for message in report.file_errors:
            st.markdown(f"- {message}")
    if report.bad_rows:
        st.markdown(f"**{len(report.bad_rows):,} bad rows.** Row 1 is the header.")
        rows = report.bad_rows[:SHOWN_ROWS]
        st.dataframe(
            pd.DataFrame({"Row": [b.row_number for b in rows], "Reason": ["; ".join(b.reasons) for b in rows]}),
            hide_index=True,
            alt="Bad rows with the line number in the file and the reasons",
        )
        if len(report.bad_rows) > SHOWN_ROWS:
            st.caption(f"Only the first {SHOWN_ROWS:,} are shown.")
    if report.dropped_columns:
        names = ", ".join(report.dropped_columns)
        st.info(f"These columns will not be saved, because they are only known after the transaction: {names}.")
    for message in report.warnings:
        st.warning(message)


if may(user, import_transactions):
    st.subheader("Import a file")
    st.caption(f"CSV with the columns {', '.join(COLUMNS)}. Account IDs are replaced by pseudonyms before saving.")
    number = st.session_state.setdefault("import_number", 0)  # a new number empties the upload field
    file = st.file_uploader("Transaction file (CSV)", type="csv", key=f"import_file_{number}")
    if file is not None:
        checked = st.session_state.get("import_checked")  # (upload, report)
        if st.button("Check file", key="import_check", type="secondary" if checked else "primary"):
            with st.spinner("Checking every row"):
                checked = (file.file_id, check_transactions(app, user, file.getvalue(), file.name))
            st.session_state["import_checked"] = checked
        if checked and checked[0] == file.file_id:
            show_report(checked[1])
            if checked[1].ok and st.button("Import and score", key="import_save", type="primary"):
                try:
                    with st.spinner("Saving and scoring. 100,000 rows take about a minute."):
                        result = import_transactions(app, user, file.getvalue(), file.name)
                except ImportRejected as error:  # for example, the same file was imported in the meantime
                    show_report(error.report)
                except SecretError as error:
                    st.error(f"Nothing was saved: {error}.")
                except ModelRegistryError:
                    st.error("Nothing was saved: a model file is missing or was changed.")
                else:
                    for warning in result.report.warnings:
                        st.warning(warning)
                    common.flash(
                        "success",
                        f"Imported {result.transactions:,} transactions, scored them with {len(result.models)} models "
                        f"and opened {result.cases:,} cases.",
                    )
                    st.session_state["import_number"] = number + 1
                    del st.session_state["import_checked"]
                    st.rerun()

st.subheader("Imported files")
batches = list_imports(app, user)
if not batches:
    st.markdown("Nothing has been imported yet.")
else:
    st.dataframe(
        pd.DataFrame(
            {
                "Import": [b.batch_id for b in batches],
                "File": [b.file_name for b in batches],
                "Transactions": [b.transactions for b in batches],
                "Cases": [b.cases for b in batches],
                "From": [common.when(b.first_step) for b in batches],
                "To": [common.when(b.last_step) for b in batches],
                "Not saved": [", ".join(b.dropped_columns) for b in batches],
                "Imported by": [b.imported_by for b in batches],
                "At (UTC)": [f"{b.created_at:%Y-%m-%d %H:%M}" for b in batches],
            }
        ),
        hide_index=True,
        alt="Imported files, newest first",
    )
