# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Phase 22: Research Notebooks Module

Provides Jupyter-style notebook integration for quantitative research,
strategy development, and data analysis.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class CellType(Enum):
    """Notebook cell types"""

    CODE = "code"
    MARKDOWN = "markdown"
    OUTPUT = "output"


class CellStatus(Enum):
    """Cell execution status"""

    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    ERROR = "error"


@dataclass
class NotebookCell:
    """Single cell in a notebook"""

    cell_id: str
    cell_type: CellType
    content: str
    output: str | None = None
    status: CellStatus = CellStatus.IDLE
    execution_count: int = 0
    execution_time: float | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResearchNotebook:
    """Research notebook document"""

    notebook_id: str
    title: str
    description: str
    cells: list[NotebookCell]
    created_at: datetime
    updated_at: datetime
    author: str
    tags: list[str] = field(default_factory=list)
    is_template: bool = False
    version: int = 1
    # Owner, taken from the access token. `author` is a display string the
    # client supplies and can therefore claim freely; it must not be used for
    # authorisation. None means a built-in template, visible to everyone.
    user_id: str | None = None


class ResearchNotebookEngine:
    """
    Research Notebook Engine

    Provides Jupyter-style notebook functionality for quantitative research.

    Features:
    - Create and manage notebooks
    - Execute code cells
    - Render markdown
    - Save and load notebooks
    - Template library
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """Initialize research notebook engine."""
        self.config = config or {}
        self.notebooks: dict[str, ResearchNotebook] = {}
        self.templates: dict[str, ResearchNotebook] = {}

        # Initialize built-in templates
        self._create_templates()

        logger.info("Research Notebook Engine initialized")

    def _create_templates(self):
        """Create built-in notebook templates."""
        # Strategy Development Template
        strategy_template = self.create_notebook(
            title="Strategy Development Template",
            description="Template for developing and testing trading strategies",
            author="system",
            is_template=True,
        )

        self.add_cell(
            strategy_template.notebook_id,
            CellType.MARKDOWN,
            """
# Strategy Development Notebook

This notebook provides a structured approach to developing trading strategies.

## Contents
1. Data Loading
2. Feature Engineering
3. Strategy Logic
4. Backtesting
5. Analysis
""",
        )

        self.add_cell(
            strategy_template.notebook_id,
            CellType.CODE,
            """
# Import required libraries
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# Load market data
# data = load_market_data('XAUUSD', '1H', days=365)
logger.info("Strategy development environment ready")
""",
        )

        self.add_cell(
            strategy_template.notebook_id,
            CellType.MARKDOWN,
            """
## 1. Data Loading

Load historical market data for analysis.
""",
        )

        self.add_cell(
            strategy_template.notebook_id,
            CellType.CODE,
            """
# Define strategy parameters
SYMBOL = 'XAUUSD'
TIMEFRAME = '1H'
LOOKBACK_DAYS = 365

# Fetch real OHLCV data from the market data cache
from cache.market_data_cache import MarketDataCache
cache = MarketDataCache()
df = cache.get_ohlcv(SYMBOL, TIMEFRAME, limit=LOOKBACK_DAYS * 24)
logger.info("Loaded %s bars for %s %s", len(df), SYMBOL, TIMEFRAME)
df.head()
""",
        )

        self.templates["strategy_development"] = strategy_template

        # Backtesting Analysis Template
        backtest_template = self.create_notebook(
            title="Backtesting Analysis Template",
            description="Analyze backtest results and performance metrics",
            author="system",
            is_template=True,
        )

        self.add_cell(
            backtest_template.notebook_id,
            CellType.MARKDOWN,
            """
# Backtest Analysis Notebook

Analyze the results of a strategy backtest.

## Metrics Covered
- Returns Analysis
- Risk Metrics
- Trade Analysis
- Drawdown Analysis
""",
        )

        self.add_cell(
            backtest_template.notebook_id,
            CellType.CODE,
            """
# Import analysis libraries
import pandas as pd
import numpy as np

# Performance metrics functions
def calculate_sharpe_ratio(returns, risk_free_rate=0.02):
    '''Calculate Sharpe Ratio'''
    excess_returns = returns - risk_free_rate/252
    std = excess_returns.dropna().std()
    if std == 0:
        return 0.0
    return float(np.sqrt(252) * excess_returns.dropna().mean() / std)

def calculate_max_drawdown(equity_curve):
    '''Calculate Maximum Drawdown'''
    peak = equity_curve.cummax()
    drawdown = (equity_curve - peak) / peak
    return drawdown.min()

logger.info("Analysis functions loaded")
""",
        )

        self.templates["backtest_analysis"] = backtest_template

        # ML Model Development Template
        ml_template = self.create_notebook(
            title="ML Model Development Template",
            description="Develop and train machine learning models for trading",
            author="system",
            is_template=True,
        )

        self.add_cell(
            ml_template.notebook_id,
            CellType.MARKDOWN,
            """
# ML Model Development Notebook

Develop machine learning models for price prediction and signal generation.

## Steps
1. Data Preparation
2. Feature Engineering
3. Model Training
4. Evaluation
5. Deployment
""",
        )

        self.add_cell(
            ml_template.notebook_id,
            CellType.CODE,
            """
# Import ML libraries
import numpy as np
import pandas as pd

# Note: In production, you would import:
# from sklearn.ensemble import RandomForestClassifier
# from sklearn.model_selection import train_test_split
# from sklearn.metrics import accuracy_score, classification_report

logger.info("ML development environment ready")

# Feature engineering helper
def create_features(df):
    '''Create technical features for ML model'''
    features = pd.DataFrame()

    # Price-based features
    features['returns'] = df['close'].pct_change(fill_method=None).fillna(0.0)
    features['volatility'] = features['returns'].dropna().rolling(20).std()

    # Moving averages
    features['sma_10'] = df['close'].dropna().rolling(10).mean()
    features['sma_50'] = df['close'].dropna().rolling(50).mean()
    features['sma_ratio'] = features['sma_10'] / features['sma_50']

    # Volume features
    features['volume_ma'] = df['volume'].rolling(20).mean()
    features['volume_ratio'] = df['volume'] / features['volume_ma']

    return features.dropna()

logger.info("Feature engineering functions ready")
""",
        )

        self.templates["ml_development"] = ml_template

        logger.info("Created %s notebook templates", len(self.templates))

    def create_notebook(
        self,
        title: str,
        description: str,
        author: str,
        is_template: bool = False,
        user_id: str | None = None,
    ) -> ResearchNotebook:
        """
        Create a new research notebook.

        Args:
            title: Notebook title
            description: Notebook description
            author: Author name/ID
            is_template: Whether this is a template

        Returns:
            New notebook object
        """
        notebook_id = f"nb_{len(self.notebooks) + 1}_{int(datetime.now(UTC).timestamp())}"

        notebook = ResearchNotebook(
            notebook_id=notebook_id,
            title=title,
            description=description,
            cells=[],
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            author=author,
            is_template=is_template,
            user_id=user_id,
        )

        self.notebooks[notebook_id] = notebook
        logger.info("Created notebook: %s", title)

        return notebook

    def add_cell(self, notebook_id: str, cell_type: CellType, content: str) -> NotebookCell | None:
        """
        Add a cell to a notebook.

        Args:
            notebook_id: Notebook ID
            cell_type: Type of cell
            content: Cell content

        Returns:
            New cell object
        """
        notebook = self.notebooks.get(notebook_id)
        if not notebook:
            logger.error("Notebook not found: %s", notebook_id)

            return None

        cell_id = f"cell_{len(notebook.cells) + 1}"

        cell = NotebookCell(cell_id=cell_id, cell_type=cell_type, content=content)

        notebook.cells.append(cell)
        notebook.updated_at = datetime.now(UTC)

        return cell

    def execute_cell(
        self,
        notebook_id: str,
        cell_id: str,
        execution_context: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """
        Execute a code cell.

        Args:
            notebook_id: Notebook ID
            cell_id: Cell ID
            execution_context: Optional execution context

        Returns:
            Execution result
        """
        notebook = self.notebooks.get(notebook_id)
        if not notebook:
            return None

        cell = None
        for c in notebook.cells:
            if c.cell_id == cell_id:
                cell = c
                break

        if not cell or cell.cell_type != CellType.CODE:
            return None

        cell.status = CellStatus.RUNNING
        cell.execution_count += 1

        start_time = datetime.now(UTC)

        try:
            result = self._run_in_sandbox(cell.content)

            cell.output = result
            cell.status = CellStatus.COMPLETED
            cell.error_message = None

        except Exception as e:
            cell.status = CellStatus.ERROR
            cell.error_message = str(e)
            cell.output = None

        cell.execution_time = (datetime.now(UTC) - start_time).total_seconds()

        return {
            "cell_id": cell_id,
            "status": cell.status.value,
            "output": cell.output,
            "error": cell.error_message,
            "execution_time": cell.execution_time,
            "execution_count": cell.execution_count,
        }

    def _run_in_sandbox(self, code: str) -> str:
        """Run *code* in ``ai.sandbox.runner``'s child process; return its stdout.

        This used to ``exec`` the cell inside the API process with the full
        builtins, under a docstring claiming RestrictedPython was used — it
        never was. A cell could read every secret in the API's environment
        (broker keys, Stripe secret, database URL) and rewrite live modules.

        The runner gives a separate process, an allowlisted environment (no
        credentials), rlimits, a wall-clock kill, a socket block and the static
        pre-filter in front. Its limits are used unchanged. It is NOT a kernel
        jail — see its module docstring — which is why the routes that reach
        this are superadmin + 2FA only.

        Fails closed: if the runner cannot be loaded or does not run, this
        raises and the cell is an ERROR. There is no in-process fallback.
        """
        try:
            import ai.sandbox.runner as sandbox_runner
        except Exception as exc:  # e.g. no `resource` module on this platform
            logger.error("research: sandbox runner unavailable; cell NOT executed: %s", exc)
            raise RuntimeError(f"Sandbox unavailable ({exc}); cell not executed") from exc

        outcome = sandbox_runner.run(code)
        if not outcome.ok:
            codes = ", ".join(outcome.reason_codes) or "refused"
            detail = (outcome.stderr or "").strip()[-2000:]
            raise RuntimeError(f"Cell execution error ({codes}): {detail}".rstrip(": "))
        return outcome.stdout or "Cell executed successfully (no output)"

    def execute_all(self, notebook_id: str) -> list[dict[str, Any]]:
        """Execute all cells in order."""
        notebook = self.notebooks.get(notebook_id)
        if not notebook:
            return []

        results = []
        for cell in notebook.cells:
            if cell.cell_type == CellType.CODE:
                result = self.execute_cell(notebook_id, cell.cell_id)
                if result:
                    results.append(result)

        return results

    def create_from_template(
        self,
        template_id: str,
        title: str,
        author: str,
        user_id: str | None = None,
    ) -> ResearchNotebook | None:
        """Create a notebook from a template."""
        template = self.templates.get(template_id)
        if not template:
            return None

        notebook = self.create_notebook(title=title, description=template.description, author=author, user_id=user_id)

        # Copy cells from template
        for cell in template.cells:
            self.add_cell(notebook.notebook_id, cell.cell_type, cell.content)

        return notebook

    def export_notebook(self, notebook_id: str, export_format: str = "json") -> str | None:
        """Export notebook to file format."""
        notebook = self.notebooks.get(notebook_id)
        if not notebook:
            return None

        if export_format == "json":
            data = {
                "notebook_id": notebook.notebook_id,
                "title": notebook.title,
                "description": notebook.description,
                "author": notebook.author,
                "created_at": notebook.created_at.isoformat(),
                "updated_at": notebook.updated_at.isoformat(),
                "cells": [
                    {
                        "cell_id": c.cell_id,
                        "type": c.cell_type.value,
                        "content": c.content,
                        "output": c.output,
                    }
                    for c in notebook.cells
                ],
            }
            return json.dumps(data, indent=2)

        if export_format == "python":
            # Export as Python script
            lines = [
                f"# {notebook.title}",
                f"# {notebook.description}",
                f"# Author: {notebook.author}",
                "",
            ]

            for cell in notebook.cells:
                if cell.cell_type == CellType.CODE:
                    lines.append(cell.content)
                    lines.append("")
                elif cell.cell_type == CellType.MARKDOWN:
                    # Convert markdown to comments
                    for line in cell.content.split("\n"):
                        lines.append(f"# {line}")
                    lines.append("")

            return "\n".join(lines)

        return None

    def get_templates(self) -> list[dict[str, Any]]:
        """Get available templates."""
        return [
            {
                "id": tid,
                "title": t.title,
                "description": t.description,
                "cells_count": len(t.cells),
            }
            for tid, t in self.templates.items()
        ]

    def search_notebooks(
        self,
        query: str | None = None,
        tags: list[str] | None = None,
        author: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search notebooks."""
        results = []

        for nb in self.notebooks.values():
            if nb.is_template:
                continue

            match = True

            if query and query.lower() not in nb.title.lower():
                match = False

            if tags and not any(t in nb.tags for t in tags):
                match = False

            if author and nb.author != author:
                match = False

            if match:
                results.append(
                    {
                        "notebook_id": nb.notebook_id,
                        "title": nb.title,
                        "description": nb.description,
                        "author": nb.author,
                        "created_at": nb.created_at.isoformat(),
                        "updated_at": nb.updated_at.isoformat(),
                        "cells_count": len(nb.cells),
                        "tags": nb.tags,
                    }
                )

        return results


def create_research_router(engine: "ResearchNotebookEngine"):
    """
    Create a FastAPI router for the Research Notebooks module.

    Args:
        engine: ResearchNotebookEngine instance

    Returns:
        FastAPI APIRouter
    """
    from fastapi import APIRouter, Depends, HTTPException
    from pydantic import BaseModel

    from api.auth import TokenPayload, require_role
    from api.superadmin._shared import require_superadmin_2fa

    router = APIRouter(prefix="/api/research", tags=["Research"], dependencies=[Depends(require_role("trader"))])

    def _readable_notebook(nb, user_id: str) -> bool:
        """Templates are shared for *reading*; everything else is its author's."""
        return nb.is_template or getattr(nb, "user_id", None) in (None, user_id)

    def _owned_notebook(notebook_id: str, user_id: str):
        """Return a notebook the caller owns, or raise 404.

        Ownership, not visibility. This predicate gates the mutating routes —
        add-cell, execute, delete — and it used to be the read predicate, which
        exempts templates. Templates live in the **shared** `engine.notebooks`
        dict, so `DELETE /api/research/notebooks/{id}` on a built-in succeeded
        for any authenticated trader and removed it for the whole deployment;
        add-cell and execute likewise wrote into an object every other user was
        about to read.

        Working from a template is done by copying it, not by editing it in
        place, and a built-in has no owner — so nobody owns one.

        404 rather than 403 so the response does not disclose which notebook
        ids exist — the same choice `api/alerts._get_owned_alert` makes.
        """
        nb = engine.notebooks.get(notebook_id)
        if nb is None or getattr(nb, "user_id", None) != user_id:
            raise HTTPException(status_code=404, detail=f"Notebook {notebook_id} not found")
        return nb

    def _viewable_notebook(notebook_id: str, user_id: str):
        """Return a notebook the caller may read (their own, or a template)."""
        nb = engine.notebooks.get(notebook_id)
        if nb is None or not _readable_notebook(nb, user_id):
            raise HTTPException(status_code=404, detail=f"Notebook {notebook_id} not found")
        return nb

    class CreateNotebookRequest(BaseModel):
        title: str
        description: str = ""
        author: str = "user"
        tags: list[str] = []
        # Extra fields accepted from the frontend (stored as metadata)
        template: str | None = None
        symbol: str | None = None
        timeframe: str | None = None

    class AddCellRequest(BaseModel):
        cell_type: str = "code"
        content: str = ""

    @router.get("/notebooks")
    async def list_notebooks(
        query: str | None = None, author: str | None = None, user: TokenPayload = Depends(require_role("trader"))
    ):
        """List all research notebooks (excluding templates)."""
        notebooks = [
            nb
            for nb in engine.search_notebooks(query=query, author=author)
            if _readable_notebook(engine.notebooks[nb["notebook_id"]], user.sub)
        ]
        # Enrich with status field expected by the frontend
        for nb in notebooks:
            nb.setdefault("status", "draft")
            nb.setdefault("template", "custom")
            nb.setdefault("symbol", "XAUUSD")
            nb.setdefault("timeframe", "H1")
            nb.setdefault("updated_at", nb.get("created_at", ""))
        return {"notebooks": notebooks}

    @router.post("/notebooks")
    async def create_notebook(req: CreateNotebookRequest, user: TokenPayload = Depends(require_role("trader"))):
        """Create a new research notebook."""
        # `req.author` stays a display string, but it is client-supplied and
        # a caller can claim any name, so it must not decide ownership.
        nb = engine.create_notebook(
            title=req.title,
            description=req.description,
            author=req.author,
            user_id=user.sub,
        )
        if req.tags:
            nb.tags = req.tags
        return {
            "notebook_id": nb.notebook_id,
            "title": nb.title,
            "description": nb.description,
            "author": nb.author,
            "status": "draft",
            "template": req.template or "custom",
            "symbol": req.symbol or "XAUUSD",
            "timeframe": req.timeframe or "H1",
            "created_at": nb.created_at.isoformat(),
            "updated_at": nb.updated_at.isoformat(),
        }

    @router.post("/notebooks/{notebook_id}/cells")
    async def add_cell(notebook_id: str, req: AddCellRequest, user: TokenPayload = Depends(require_role("trader"))):
        """Add a cell to a notebook."""
        try:
            cell_type = CellType(req.cell_type)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid cell_type '{req.cell_type}'") from None
        _owned_notebook(notebook_id, user.sub)
        cell = engine.add_cell(notebook_id, cell_type, req.content)
        if not cell:
            raise HTTPException(status_code=404, detail=f"Notebook {notebook_id} not found")
        return {"cell_id": cell.cell_id, "status": cell.status.value}

    @router.post("/notebooks/{notebook_id}/cells/{cell_id}/execute")
    async def execute_cell(
        notebook_id: str,
        cell_id: str,
        user: TokenPayload = Depends(require_superadmin_2fa),
    ):
        """Execute a single cell in one of the caller's notebooks.

        Superadmin + 2FA only: a cell is arbitrary Python. It runs in the
        ``ai.sandbox.runner`` child process, which is not a kernel jail.
        """
        _owned_notebook(notebook_id, user.sub)
        result = engine.execute_cell(notebook_id, cell_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Notebook or cell not found")
        return result

    @router.post("/notebooks/{notebook_id}/execute")
    async def execute_all(
        notebook_id: str,
        user: TokenPayload = Depends(require_superadmin_2fa),
    ):
        """Execute all cells in a notebook. Requires: superadmin + 2FA."""
        _owned_notebook(notebook_id, user.sub)
        results = engine.execute_all(notebook_id)
        return {"notebook_id": notebook_id, "results": results}

    @router.get("/notebooks/{notebook_id}")
    async def get_notebook(notebook_id: str, user: TokenPayload = Depends(require_role("trader"))):
        """Return one of the caller's notebooks, including all cells and results.

        This took no user parameter, so any authenticated account could read
        any notebook's full cell contents and outputs.
        """
        nb = _viewable_notebook(notebook_id, user.sub)
        cells = nb.cells
        # Determine overall status from cells
        if any(c.status.value == "error" for c in cells):
            nb_status = "error"
        elif all(c.status.value == "completed" for c in cells) and cells:
            nb_status = "completed"
        elif any(c.status.value == "running" for c in cells):
            nb_status = "running"
        else:
            nb_status = "draft"
        return {
            "notebook_id": nb.notebook_id,
            "title": nb.title,
            "description": nb.description,
            "author": nb.author,
            "tags": nb.tags,
            "version": nb.version,
            "status": nb_status,
            "template": "custom",
            "symbol": "XAUUSD",
            "timeframe": "H1",
            "created_at": nb.created_at.isoformat(),
            "updated_at": nb.updated_at.isoformat(),
            "cells": [
                {
                    "cell_id": c.cell_id,
                    "cell_type": c.cell_type.value,
                    "content": c.content,
                    "output": c.output,
                    "status": c.status.value,
                    "execution_count": c.execution_count,
                    # NotebookCell has no timestamp; `c.created_at` raised
                    # AttributeError and 500'd this route for any notebook
                    # with a cell.
                    "created_at": None,
                }
                for c in cells
            ],
        }

    @router.delete("/notebooks/{notebook_id}", status_code=204)
    async def delete_notebook(
        notebook_id: str,
        user: TokenPayload = Depends(require_role("trader")),
    ):
        """Delete a notebook. Requires: role >= 'trader'."""
        _owned_notebook(notebook_id, user.sub)
        del engine.notebooks[notebook_id]

    @router.post("/notebooks/{notebook_id}/run")
    async def run_notebook(
        notebook_id: str,
        user: TokenPayload = Depends(require_superadmin_2fa),
    ):
        """Execute all cells in a notebook (alias for /execute). Requires: superadmin + 2FA."""
        nb = _owned_notebook(notebook_id, user.sub)
        results = engine.execute_all(notebook_id)
        cells = nb.cells
        nb_status = "completed" if all(r.get("status") == "completed" for r in results) else "error"
        return {
            "notebook_id": notebook_id,
            "title": nb.title,
            "description": nb.description,
            "author": nb.author,
            "status": nb_status,
            "template": "custom",
            "symbol": "XAUUSD",
            "timeframe": "H1",
            "created_at": nb.created_at.isoformat(),
            "updated_at": nb.updated_at.isoformat(),
            "results": {
                "summary": f"Executed {len(results)} cells",
                "signals": [],
                "charts": [],
                "metrics": {
                    "cells_run": len(results),
                    "cells_ok": sum(1 for r in results if r.get("status") == "completed"),
                },
                "generated_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
            },
            "cells": [
                {
                    "cell_id": c.cell_id,
                    "cell_type": c.cell_type.value,
                    "content": c.content,
                    "output": c.output,
                    "status": c.status.value,
                    "execution_count": c.execution_count,
                    "created_at": None,  # NotebookCell has no timestamp (see get_notebook)
                }
                for c in cells
            ],
        }

    @router.get("/notebooks/{notebook_id}/export")
    async def export_notebook(
        notebook_id: str,
        export_format: str = "json",
        user: TokenPayload = Depends(require_role("trader")),
    ):
        """Export one of the caller's notebooks as JSON or a Python script.

        This took no user parameter, so any authenticated account could export
        any notebook — including as runnable Python.
        """
        _viewable_notebook(notebook_id, user.sub)
        exported = engine.export_notebook(notebook_id, export_format)
        if exported is None:
            raise HTTPException(status_code=404, detail=f"Notebook {notebook_id} not found")
        return {"notebook_id": notebook_id, "format": export_format, "content": exported}

    @router.get("/templates")
    async def list_templates():
        """List available notebook templates."""
        return {"templates": engine.get_templates()}

    @router.post("/notebooks/from-template/{template_id}")
    async def create_from_template(
        template_id: str, req: CreateNotebookRequest, user: TokenPayload = Depends(require_role("trader"))
    ):
        """Create a notebook from a template."""
        nb = engine.create_from_template(template_id, req.title, req.author, user_id=user.sub)
        if nb is None:
            raise HTTPException(status_code=404, detail=f"Template {template_id} not found")
        return {"notebook_id": nb.notebook_id, "title": nb.title}

    return router


def calculate_sharpe_ratio(returns, risk_free_rate=0.02):
    """
    Calculate the annualised Sharpe Ratio.

    Args:
        returns: list or array-like of periodic returns.
        risk_free_rate: Annual risk-free rate (default 2%).

    Returns:
        Annualised Sharpe Ratio as a float.
    """
    import numpy as np

    r = np.nan_to_num(np.asarray(returns, dtype=float), nan=0.0)
    excess = r - risk_free_rate / 252
    std = excess.std()
    if std == 0:
        return 0.0
    return float(np.sqrt(252) * excess.mean() / std)


def calculate_max_drawdown(equity_curve):
    """
    Calculate the Maximum Drawdown from an equity curve.

    Args:
        equity_curve: list or array-like of equity values.

    Returns:
        Maximum drawdown as a non-negative float (e.g. 0.10 = 10% drawdown).
    """
    import numpy as np

    curve = np.asarray(equity_curve, dtype=float)
    if len(curve) == 0:
        return 0.0
    peak = np.maximum.accumulate(curve)
    drawdown = np.where(peak != 0, (curve - peak) / peak, 0.0)
    return float(abs(drawdown.min()))


def create_features(df):
    """
    Create basic technical features for ML model development.

    Args:
        df: pandas DataFrame with at least a 'close' column.

    Returns:
        DataFrame of engineered features.
    """
    import pandas as pd

    features = pd.DataFrame(index=df.index)
    features["returns"] = df["close"].pct_change(fill_method=None).fillna(0.0)
    features["volatility"] = features["returns"].dropna().rolling(20).std()
    features["sma_10"] = df["close"].dropna().rolling(10).mean()
    features["sma_50"] = df["close"].dropna().rolling(50).mean()
    features["sma_ratio"] = features["sma_10"] / features["sma_50"]
    if "volume" in df.columns:
        features["volume_ma"] = df["volume"].rolling(20).mean()
        features["volume_ratio"] = df["volume"] / features["volume_ma"]
    return features.dropna()


# Module exports
__all__ = [
    "CellStatus",
    "CellType",
    "NotebookCell",
    "ResearchNotebook",
    "ResearchNotebookEngine",
    "calculate_max_drawdown",
    "calculate_sharpe_ratio",
    "create_features",
    "create_research_router",
    "router",
]

# Module-level router — imported by core.router_registry
_research_engine_instance = None


def _get_research_engine():
    global _research_engine_instance
    if _research_engine_instance is None:
        _research_engine_instance = ResearchNotebookEngine()
    return _research_engine_instance


router = create_research_router(_get_research_engine())
