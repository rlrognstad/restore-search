"""Small plotting helpers shared across analysis scripts."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt

from lodia.data import REPO_ROOT

FIGURES_DIR = REPO_ROOT / "figures"


def save_fig(fig: plt.Figure, name: str, *, dpi: int = 150) -> Path:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    out = FIGURES_DIR / name
    fig.savefig(out, dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    return out
