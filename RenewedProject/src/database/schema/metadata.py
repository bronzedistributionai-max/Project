"""Canonical SQLAlchemy 2.0 ``MetaData`` for the Database layer.

Per Blueprint §12 (Schema Direction Blueprint) — single canonical schema
shared by Repository implementations, Alembic migrations, and tests.

Naming convention (per SQLAlchemy 2.0 best practice — explicit constraint
names enable Alembic autogenerate to produce stable revision DDL):

- ``ix`` — index.
- ``uq`` — unique constraint.
- ``ck`` — check constraint.
- ``fk`` — foreign key.
- ``pk`` — primary key.

The canonical primary-key + counter type is ``BigInteger`` which maps to
PostgreSQL ``BIGSERIAL`` (when ``autoincrement=True``) and ``BIGINT``
otherwise — see Blueprint §10.1 line 822 + §12.1 line 1028. SQLite is
**not** a source of truth for this layer (per user directive 2026-05-08
+ Audit fix B-04); previous ``PortableBigInteger`` variant was removed.
"""

from __future__ import annotations

from sqlalchemy import MetaData

#: Naming convention for auto-generated Alembic revision DDL.
NAMING_CONVENTION = {
    'ix': 'ix_%(column_0_label)s',
    'uq': 'uq_%(table_name)s_%(column_0_name)s',
    'ck': 'ck_%(table_name)s_%(constraint_name)s',
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
    'pk': 'pk_%(table_name)s',
}


#: Canonical MetaData. Imported by every table module + Alembic env.
metadata = MetaData(naming_convention=NAMING_CONVENTION)


__all__ = ['NAMING_CONVENTION', 'metadata']
