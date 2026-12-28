"""custo e causa da cobertura e valor de referência da operação

Revision ID: e7b1c4a9d2f6
Revises: d4a8b2c6e9f1

Três colunas novas, todas opcionais (painel "Prejuízo e causa"):

* ``coberturas.causa`` — código da causa da falta coberta;
* ``coberturas.custo`` — quanto a cobertura custou;
* ``clients.valor_cobertura`` — valor de referência de uma cobertura na
  operação (a estimativa quando o lançamento não informa o custo).

Na ida nada é apagado nem reescrito. Na volta, as linhas que têm algo nas
colunas novas vão inteiras para a quarentena antes de as colunas saírem, e a
ida seguinte devolve os valores.
"""
from alembic import op
import sqlalchemy as sa

from facilities.core.quarentena import nome_quarentena, quarentenar_tabela


revision = 'e7b1c4a9d2f6'
down_revision = 'd4a8b2c6e9f1'
branch_labels = None
depends_on = None

# tabela → as colunas novas dela (para a quarentena e a devolução).
COLUNAS = {'coberturas': ('causa', 'custo'), 'clients': ('valor_cobertura',)}


def upgrade():
    with op.batch_alter_table('coberturas', schema=None) as b:
        b.add_column(sa.Column('causa', sa.String(length=20), nullable=True))
        b.add_column(sa.Column('custo', sa.Numeric(precision=12, scale=2), nullable=True))
    with op.batch_alter_table('clients', schema=None) as b:
        b.add_column(sa.Column('valor_cobertura', sa.Numeric(precision=12, scale=2),
                               nullable=True))
    # O que uma volta anterior guardou volta para as linhas.
    bind = op.get_bind()
    nomes = sa.inspect(bind).get_table_names()
    for tabela, colunas in COLUNAS.items():
        q = nome_quarentena(tabela, revision)
        if q not in nomes:
            continue
        for col in colunas:
            bind.execute(sa.text(
                f'UPDATE {tabela} SET {col} = (SELECT x.{col} FROM {q} x WHERE x.id = {tabela}.id) '
                f'WHERE id IN (SELECT id FROM {q})'))


def downgrade():
    bind = op.get_bind()
    nomes = sa.inspect(bind).get_table_names()
    for tabela, colunas in COLUNAS.items():
        filtro = ' OR '.join(f'{col} IS NOT NULL' for col in colunas)
        # A linha que já não tem valor não pode voltar com o de uma volta
        # antiga: só a cópia velha dela sai da quarentena.
        q = nome_quarentena(tabela, revision)
        if q in nomes:
            bind.execute(sa.text(
                f'DELETE FROM {q} WHERE id IN (SELECT id FROM {tabela} WHERE NOT ({filtro}))'))
        quarentenar_tabela(op, tabela, revision, onde=filtro)
    with op.batch_alter_table('clients', schema=None) as b:
        b.drop_column('valor_cobertura')
    with op.batch_alter_table('coberturas', schema=None) as b:
        b.drop_column('custo')
        b.drop_column('causa')
