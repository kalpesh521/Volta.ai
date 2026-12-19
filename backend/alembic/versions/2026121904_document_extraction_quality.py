"""knowledge_documents.extraction_method / extraction_quality / ocr_confidence / ocr_page_count: how a document's text
was read (text layer or OCR) and how reliable it is

Revision ID: 2026121904
Revises: 2026121903
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "2026121904"
down_revision: Union[str, None] = "2026121903"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Every existing document was read from a text file or a PDF text layer, so the server defaults describe it.
    op.add_column(
        "knowledge_documents",
        sa.Column("extraction_method", sa.String(length=8), server_default="text", nullable=False),
    )
    op.add_column(
        "knowledge_documents",
        sa.Column("extraction_quality", sa.String(length=8), server_default="good", nullable=False),
    )
    op.add_column("knowledge_documents", sa.Column("ocr_confidence", sa.Float(), nullable=True))
    op.add_column(
        "knowledge_documents",
        sa.Column("ocr_page_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("knowledge_documents", "ocr_page_count")
    op.drop_column("knowledge_documents", "ocr_confidence")
    op.drop_column("knowledge_documents", "extraction_quality")
    op.drop_column("knowledge_documents", "extraction_method")
