"""Initial schema for a fresh Compose volume."""
from sqlalchemy import inspect, text

from src.models.account import Account
from src.models.audit import Event
from src.models.dataset import Dataset
from src.models.review import Review
from src.models.run import Run

SCHEMA = (Account, Dataset, Run, Review, Event)

# 已有卷升级计算单表时补齐的列（类型与默认值）。旧记录按原用途归类为传播计算。
ADDED_COLUMNS = {
    "kind": "VARCHAR(20) DEFAULT 'propagation' NOT NULL",
    "reference_run_id": "VARCHAR(36)",
    "cursor": "INTEGER DEFAULT 0 NOT NULL",
    "progress": "JSON",
}


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
    existing = {column["name"] for column in inspect(engine).get_columns("runs")}
    with engine.begin() as connection:
        for name, definition in ADDED_COLUMNS.items():
            if name not in existing:
                connection.execute(text(f"ALTER TABLE runs ADD COLUMN {name} {definition}"))
