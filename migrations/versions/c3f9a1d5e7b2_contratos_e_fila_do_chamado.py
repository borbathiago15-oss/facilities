"""Cliente › Contrato › Operação, e a fila do chamado (teste 360, 27/12/2026).

Decisão do dono do produto: a hierarquia é Cliente › Contrato › Operação. O
cliente (``contratantes``) tem um ou mais contratos; o contrato agrupa as
operações (a tabela ``clients`` de sempre — "Armazém 1", "Swap"). O Grupo GL é
um contrato com seis operações; outro cliente tem um contrato só, com uma
operação só.

O que muda no schema (só acrescenta; nenhuma linha existente é apagada):

* Tabela nova ``contratos``: ``id``, ``contratante_id`` (o cliente,
  obrigatório), ``nome`` (120), ``is_active``, ``created_at``; o nome não se
  repete dentro do mesmo cliente (``uq_contratos_contratante_nome``).
* ``clients.contrato_id`` (opcional, chave para ``contratos``, com índice): o
  contrato da operação.
* ``chamados.fila`` (texto 20, opcional): a fila de atendimento do chamado
  que está sem responsável (manutenção, limpeza, segurança, gestão).
* ``contratantes.de_teste`` e ``clients.de_teste`` (sim/não, padrão "não"):
  o cliente e a operação de teste/estresse, que ficam fora dos indicadores
  (``facilities/de_teste.py``).
* ``ocorrencias_publicas.decisao`` (texto 20), ``decisao_em`` (data e hora),
  ``decisao_por`` (chave para ``users``) e ``mensagem_cliente`` (texto 300),
  todas opcionais: a decisão de quem resolve o pedido do cliente (voltar para
  limpar, ou não será realizado neste momento) e o recado que o cliente lê
  no acompanhamento público.
* Tabela nova ``estoques_minimos``: ``id``, ``client_id`` (a operação),
  ``material_id``, ``minimo`` (número), ``atualizado_por``, ``atualizado_em``;
  uma linha por operação e material (``uq_estoques_minimos_local_material``).
  É o número que dispara o aviso de estoque baixo.

O que muda nos DADOS (preenche coluna nova; não reescreve nenhuma coluna que
já existia):

* cada cliente ganha UM contrato com o nome dele — o "contrato único" —, e
  todas as operações desse cliente passam a apontar para ele. Quem tem um
  cliente com seis operações fica com um contrato de seis operações, que é o
  caso do Grupo GL; dividir em mais contratos é pela tela (Cadastros ›
  Clientes). A operação sem cliente continua sem contrato;
* o chamado EM ABERTO e sem responsável ganha a fila da categoria dele
  (elétrica → manutenção, limpeza → limpeza…). Os encerrados ficam como estão.
* o cliente e a operação cujo nome começa com "[ESTRESSE" ou "[TESTE" (o
  batismo dos testes de estresse) nascem marcados como de teste. Só na
  PRIMEIRA ida: depois de uma volta, vale o que a quarentena guardou.

A volta guarda em quarentena as tabelas ``contratos`` e ``estoques_minimos``
inteiras e os valores das colunas novas; a ida seguinte devolve tudo (contratos renomeados ou divididos
à mão e marcas de teste postas ou tiradas à mão, inclusive) e só então
preenche o que ainda estiver vazio. A cópia da quarentena de uma linha que
hoje já não tem valor nas colunas novas é trocada pela verdade de agora (a
linha continua viva na tabela; só a cópia velha dos valores sai).

Revision ID: c3f9a1d5e7b2
Revises: b7e4d2a9c1f3
Create Date: 2026-12-27 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

from facilities.core.quarentena import nome_quarentena, quarentenar_tabela, restaurar_tabela


# revision identifiers, used by Alembic.
revision = 'c3f9a1d5e7b2'
down_revision = 'b7e4d2a9c1f3'
branch_labels = None
depends_on = None

TABELAS = ('contratos', 'estoques_minimos')
# tabela → (colunas novas, filtro do que vale guardar na volta)
COLUNAS = {
    'contratantes': (('de_teste',), 'de_teste'),
    'clients': (('contrato_id', 'de_teste'), 'contrato_id IS NOT NULL OR de_teste'),
    'chamados': (('fila',), 'fila IS NOT NULL'),
    'ocorrencias_publicas': (('decisao', 'decisao_em', 'decisao_por', 'mensagem_cliente'),
                             'decisao IS NOT NULL OR mensagem_cliente IS NOT NULL'),
}
# Como começa o nome do que os testes de estresse criam — cópia de
# ``facilities.de_teste.MARCAS`` no dia desta migração.
MARCAS_DE_TESTE = ('[estresse', '[teste')

# A fila de cada categoria — cópia de ``chamados.models.FILA_DA_CATEGORIA``
# no dia desta migração (a migração não importa o modelo: ele muda depois).
FILA_DA_CATEGORIA = {
    'eletrica': 'manutencao', 'hidraulica': 'manutencao', 'ar_condicionado': 'manutencao',
    'civil': 'manutencao', 'marcenaria': 'manutencao', 'equipamento': 'manutencao',
    'limpeza': 'limpeza', 'seguranca': 'seguranca', 'outro': 'gestao',
}
FILA_PADRAO = 'gestao'
EM_ABERTO = ('aberto', 'em_atendimento', 'aguardando')


def _um_contrato_por_cliente(bind):
    """Cada cliente com um contrato de mesmo nome, e as operações dele
    apontando para esse contrato. Só mexe em quem ainda não tem."""
    agora = sa.func.now()
    contratos = sa.table('contratos', sa.column('id'), sa.column('contratante_id'),
                         sa.column('nome'), sa.column('is_active'), sa.column('created_at'))
    clientes = bind.execute(sa.text(
        'SELECT id, nome, is_active FROM contratantes ORDER BY id')).fetchall()
    for cid, nome, ativo in clientes:
        do_cliente = bind.execute(sa.text(
            'SELECT id, nome FROM contratos WHERE contratante_id = :c ORDER BY id'),
            {'c': cid}).fetchall()
        padrao = next((k for k, n in do_cliente if (n or '').lower() == (nome or '').lower()),
                      do_cliente[0][0] if do_cliente else None)
        if padrao is None:
            bind.execute(contratos.insert().values(
                contratante_id=cid, nome=nome, is_active=bool(ativo), created_at=agora))
            padrao = bind.execute(sa.text(
                'SELECT id FROM contratos WHERE contratante_id = :c ORDER BY id'),
                {'c': cid}).scalar()
        bind.execute(sa.text(
            'UPDATE clients SET contrato_id = :k '
            'WHERE contratante_id = :c AND contrato_id IS NULL'), {'k': padrao, 'c': cid})
    # A operação cujo contrato é de OUTRO cliente (mudou de cliente enquanto
    # a coluna não existia): volta para o contrato do cliente dela.
    bind.execute(sa.text(
        'UPDATE clients SET contrato_id = (SELECT MIN(k.id) FROM contratos k '
        'WHERE k.contratante_id = clients.contratante_id) '
        'WHERE contrato_id IS NOT NULL AND (contratante_id IS NULL OR contratante_id <> '
        '(SELECT k.contratante_id FROM contratos k WHERE k.id = clients.contrato_id))'))


def _fila_dos_chamados_sem_dono(bind):
    abertos = ', '.join(f"'{s}'" for s in EM_ABERTO)
    for categoria, fila in FILA_DA_CATEGORIA.items():
        bind.execute(sa.text(
            f'UPDATE chamados SET fila = :f WHERE fila IS NULL AND responsavel_id IS NULL '
            f'AND status IN ({abertos}) AND categoria = :c'), {'f': fila, 'c': categoria})
    bind.execute(sa.text(
        f'UPDATE chamados SET fila = :f WHERE fila IS NULL AND responsavel_id IS NULL '
        f'AND status IN ({abertos})'), {'f': FILA_PADRAO})


def _marcar_os_de_teste(bind):
    """O cliente e a operação com nome de teste nascem marcados."""
    for tabela, coluna in (('contratantes', 'nome'), ('clients', 'name')):
        for marca in MARCAS_DE_TESTE:
            bind.execute(sa.text(
                f'UPDATE {tabela} SET de_teste = :sim '
                f'WHERE lower(trim({coluna})) LIKE :marca'),
                {'sim': True, 'marca': marca + '%'})


def upgrade():
    op.create_table('contratos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('contratante_id', sa.Integer(), nullable=False),
    sa.Column('nome', sa.String(length=120), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['contratante_id'], ['contratantes.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('contratante_id', 'nome', name='uq_contratos_contratante_nome')
    )
    with op.batch_alter_table('contratos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contratos_contratante_id'), ['contratante_id'],
                              unique=False)

    with op.batch_alter_table('clients', schema=None) as batch_op:
        batch_op.add_column(sa.Column('contrato_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_clients_contrato_id'), ['contrato_id'],
                              unique=False)
        batch_op.create_foreign_key('fk_clients_contrato_id', 'contratos', ['contrato_id'],
                                    ['id'], ondelete='RESTRICT')
        batch_op.add_column(sa.Column('de_teste', sa.Boolean(), nullable=False,
                                      server_default=sa.false()))

    with op.batch_alter_table('contratantes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('de_teste', sa.Boolean(), nullable=False,
                                      server_default=sa.false()))

    with op.batch_alter_table('chamados', schema=None) as batch_op:
        batch_op.add_column(sa.Column('fila', sa.String(length=20), nullable=True))

    with op.batch_alter_table('ocorrencias_publicas', schema=None) as batch_op:
        batch_op.add_column(sa.Column('decisao', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('decisao_em', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('decisao_por', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('mensagem_cliente', sa.String(length=300), nullable=True))
        batch_op.create_foreign_key('fk_ocorrencias_publicas_decisao_por', 'users',
                                    ['decisao_por'], ['id'], ondelete='RESTRICT')

    op.create_table('estoques_minimos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('client_id', sa.Integer(), nullable=False),
    sa.Column('material_id', sa.Integer(), nullable=False),
    sa.Column('minimo', sa.Numeric(precision=12, scale=3), nullable=False),
    sa.Column('atualizado_por', sa.Integer(), nullable=True),
    sa.Column('atualizado_em', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['atualizado_por'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['client_id'], ['clients.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['material_id'], ['materiais.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('client_id', 'material_id', name='uq_estoques_minimos_local_material')
    )
    with op.batch_alter_table('estoques_minimos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_estoques_minimos_client_id'), ['client_id'],
                              unique=False)
        batch_op.create_index(batch_op.f('ix_estoques_minimos_material_id'), ['material_id'],
                              unique=False)

    # O que uma volta anterior guardou volta primeiro (a tabela antes das
    # colunas: ``clients.contrato_id`` aponta para ela).
    for tabela in TABELAS:
        restaurar_tabela(op, tabela, revision)
    bind = op.get_bind()
    nomes = sa.inspect(bind).get_table_names()
    primeira_ida = not any(nome_quarentena(t, revision) in nomes
                           for t in TABELAS + tuple(COLUNAS))
    for tabela, (cols, _f) in COLUNAS.items():
        q = nome_quarentena(tabela, revision)
        if q in nomes:
            sets = ', '.join(f'{c} = (SELECT x.{c} FROM {q} x WHERE x.id = {tabela}.id)'
                             for c in cols)
            bind.execute(sa.text(f'UPDATE {tabela} SET {sets} WHERE id IN (SELECT id FROM {q})'))

    _um_contrato_por_cliente(bind)
    _fila_dos_chamados_sem_dono(bind)
    if primeira_ida:
        _marcar_os_de_teste(bind)


def downgrade():
    bind = op.get_bind()
    nomes = sa.inspect(bind).get_table_names()
    for tabela, (_cols, filtro) in COLUNAS.items():
        # A linha que já não tem valor nas colunas novas (a marca de teste
        # tirada, a fila que saiu) não pode voltar com o valor de uma volta
        # antiga: a cópia velha dela sai da quarentena — a linha em si
        # continua na tabela, inteira.
        q = nome_quarentena(tabela, revision)
        if q in nomes:
            bind.execute(sa.text(
                f'DELETE FROM {q} WHERE id IN (SELECT id FROM {tabela} WHERE NOT ({filtro}))'))
        quarentenar_tabela(op, tabela, revision, onde=filtro)
    for tabela in TABELAS:
        quarentenar_tabela(op, tabela, revision)

    with op.batch_alter_table('estoques_minimos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_estoques_minimos_material_id'))
        batch_op.drop_index(batch_op.f('ix_estoques_minimos_client_id'))
    op.drop_table('estoques_minimos')

    with op.batch_alter_table('ocorrencias_publicas', schema=None) as batch_op:
        batch_op.drop_constraint('fk_ocorrencias_publicas_decisao_por', type_='foreignkey')
        batch_op.drop_column('mensagem_cliente')
        batch_op.drop_column('decisao_por')
        batch_op.drop_column('decisao_em')
        batch_op.drop_column('decisao')

    with op.batch_alter_table('chamados', schema=None) as batch_op:
        batch_op.drop_column('fila')

    with op.batch_alter_table('contratantes', schema=None) as batch_op:
        batch_op.drop_column('de_teste')

    with op.batch_alter_table('clients', schema=None) as batch_op:
        batch_op.drop_column('de_teste')
        batch_op.drop_constraint('fk_clients_contrato_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_clients_contrato_id'))
        batch_op.drop_column('contrato_id')

    with op.batch_alter_table('contratos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_contratos_contratante_id'))

    op.drop_table('contratos')
