"""Registro de auditoria do "Ver como" (teste 360 de 26/12/2026, item 6).

O que muda no schema (só acrescenta 1 tabela; nenhuma tabela existente muda e
nenhuma linha existente é alterada):

* ``ver_como_registros``: uma linha para cada vez que um administrador entra
  no modo "Ver como" — quem entrou (``admin_id``), como quem (``pessoa_id``) e
  com que perfil ela estava (``perfil``), quando começou (``iniciado_em``) e
  terminou (``encerrado_em``), como terminou (``motivo_fim``), se o modo era
  "só ver" ou "ver e testar envios" (``pode_agir``) e quantos envios foram
  aceitos no modo (``envios``).

A volta guarda as linhas em quarentena antes de derrubar a tabela; a ida
seguinte devolve. Sem a tabela, o "Ver como" não funciona (a tela recusa
entrar no modo), e nada mais do sistema depende dela.

Revision ID: a9c4e7f1b2d6
Revises: c85ddc846b35
Create Date: 2026-12-26 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

from facilities.core.quarentena import quarentenar_tabela, restaurar_tabela


# revision identifiers, used by Alembic.
revision = 'a9c4e7f1b2d6'
down_revision = 'c85ddc846b35'
branch_labels = None
depends_on = None

TABELA = 'ver_como_registros'


def upgrade():
    op.create_table(TABELA,
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('admin_id', sa.Integer(), nullable=False),
    sa.Column('pessoa_id', sa.Integer(), nullable=False),
    sa.Column('perfil', sa.String(length=20), nullable=False),
    sa.Column('iniciado_em', sa.DateTime(), nullable=False),
    sa.Column('encerrado_em', sa.DateTime(), nullable=True),
    sa.Column('motivo_fim', sa.String(length=20), nullable=True),
    sa.Column('pode_agir', sa.Boolean(), nullable=False),
    sa.Column('envios', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['admin_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['pessoa_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table(TABELA, schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_ver_como_registros_admin_id'), ['admin_id'],
                              unique=False)
        batch_op.create_index(batch_op.f('ix_ver_como_registros_pessoa_id'), ['pessoa_id'],
                              unique=False)
        batch_op.create_index(batch_op.f('ix_ver_como_registros_iniciado_em'), ['iniciado_em'],
                              unique=False)

    restaurar_tabela(op, TABELA, revision)


def downgrade():
    quarentenar_tabela(op, TABELA, revision)
    with op.batch_alter_table(TABELA, schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_ver_como_registros_iniciado_em'))
        batch_op.drop_index(batch_op.f('ix_ver_como_registros_pessoa_id'))
        batch_op.drop_index(batch_op.f('ix_ver_como_registros_admin_id'))
    op.drop_table(TABELA)
