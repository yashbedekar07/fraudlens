"""Registered model versions and review policies. Read only; changing the policy is part of Phase 4."""

import pandas as pd
import streamlit as st

from fraudlens import evidence
from fraudlens.services.models import list_models, list_policies
from fraudlens.ui import common

app, user = common.open_app(), common.actor()

policies = list_policies(app, user)
st.subheader("Review policies")
st.caption("The newest version is active. It sets the model that ranks the queue and the reviews per day.")
st.dataframe(
    pd.DataFrame(
        {
            "Version": [p.version for p in policies],
            "Model": [common.model_label(p.model_name, p.model_version) for p in policies],
            "Reviews per day": [p.reviews_per_day for p in policies],
            "Note": [p.note for p in policies],
            "Set by": [p.created_by for p in policies],
            "At (UTC)": [f"{p.created_at:%Y-%m-%d %H:%M}" for p in policies],
        }
    ),
    hide_index=True,
    alt="Review policies, newest first",
)

models = list_models(app, user)
st.subheader("Model versions")
if any(m.is_demo for m in models):
    st.caption("Demo models are small, trained on synthetic data and not evaluated. Their scores are not results.")
st.dataframe(
    pd.DataFrame(
        {
            "Model": [common.model_label(m.name, m.version) for m in models],
            "Version": [m.version for m in models],
            "In use": ["yes" if m.active else "no" for m in models],
            "Calibration": [evidence.calibration_label(m.calibration) for m in models],
            "Training steps": [f"{m.training_steps[0]} to {m.training_steps[-1]}" for m in models],
            "SHA-256": [m.sha256[:12] for m in models],
        }
    ),
    hide_index=True,
    alt="Registered model versions, newest first",
)
