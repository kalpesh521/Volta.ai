"""`python -m app.mcp_server.evals`: the provenance gate eval (see `gate_eval`)."""
from __future__ import annotations

import sys

from app.mcp_server.evals.gate_eval import main

if __name__ == "__main__":
    sys.exit(main())
