"""A estrutura de um cliente, do grupo até o ponto com QR.

    Empresa (do Grupo Trino)
    └─ Contratante — na tela, "Cliente" (com gerente e centro de custo pai)
       └─ Local — a tabela ``clients`` de sempre (com estado e subcentro)
          └─ Setor
             └─ Ambiente
                ├─ Equipamento
                └─ Ponto (com QR)

Por que ``Contratante`` e não ``Cliente``: a tabela ``clients`` (o LOCAL) já
se chama "cliente" em inglês e o nome não muda (regra do projeto: nomes
herdados do Trino). Dois "clientes" no código seriam um erro esperando para
acontecer. Na tela, só existe "Cliente".

Nada aqui se apaga: o que tem histórico é DESATIVADO. As chaves estrangeiras
são ``RESTRICT``: o banco recusa apagar um setor que ainda tem ambiente.

O QR do ponto é um código ALEATÓRIO (``secrets.token_urlsafe``), não o id:
o QR vai estar colado na parede e, na Fase 4B, abre o formulário público de
ocorrência sem login — com o id em sequência, quem lê um QR adivinha todos os
outros. Depois de criado, o código não muda (``_qr_imutavel``): a etiqueta
impressa continua valendo para sempre.
"""
import secrets
from datetime import datetime

from sqlalchemy import event
from sqlalchemy.orm.base import NEVER_SET, NO_VALUE

from facilities.core import cifra
from facilities.core.cifra import Cifrado
from facilities.extensions import db

# ── Os níveis, para a trilha e as telas ───────────────────────────────────
ENTIDADES = {
    'empresa': 'Empresa',
    'estado': 'Estado',
    'contratante': 'Cliente',
    'contrato': 'Contrato',
    'local': 'Operação',
    'setor': 'Setor',
    'ambiente': 'Ambiente',
    'equipamento': 'Equipamento',
    'ponto': 'Ponto',
}

ACOES = {
    'criado': 'Cadastrado',
    'alterado': 'Alterado',
    'desativado': 'Desativado',
    'reativado': 'Reativado',
    'movido': 'Movido',
    # A linha que saiu por migração de limpeza, com quarentena (teste de estresse 4).
    'apagado': 'Apagado',
}

# As 27 unidades da federação. Lista fixa, carregada pela migração: o gestor
# só ativa as que usa (decisão de 17/10/2026).
UFS = (
    ('AC', 'Acre'), ('AL', 'Alagoas'), ('AP', 'Amapá'), ('AM', 'Amazonas'),
    ('BA', 'Bahia'), ('CE', 'Ceará'), ('DF', 'Distrito Federal'),
    ('ES', 'Espírito Santo'), ('GO', 'Goiás'), ('MA', 'Maranhão'),
    ('MT', 'Mato Grosso'), ('MS', 'Mato Grosso do Sul'), ('MG', 'Minas Gerais'),
    ('PA', 'Pará'), ('PB', 'Paraíba'), ('PR', 'Paraná'), ('PE', 'Pernambuco'),
    ('PI', 'Piauí'), ('RJ', 'Rio de Janeiro'), ('RN', 'Rio Grande do Norte'),
    ('RS', 'Rio Grande do Sul'), ('RO', 'Rondônia'), ('RR', 'Roraima'),
    ('SC', 'Santa Catarina'), ('SP', 'São Paulo'), ('SE', 'Sergipe'),
    ('TO', 'Tocantins'),
)

TAMANHO_CODIGO_QR = 16   # bytes de aleatoriedade → 22 caracteres na URL


def novo_codigo_qr():
    return secrets.token_urlsafe(TAMANHO_CODIGO_QR)


class Empresa(db.Model):
    """Uma empresa do Grupo Trino (a que tem o contrato com o cliente)."""
    __tablename__ = 'empresas'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False, unique=True)
    cnpj = db.Column(db.String(18))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Estado(db.Model):
    __tablename__ = 'estados'
    id = db.Column(db.Integer, primary_key=True)
    sigla = db.Column(db.String(2), nullable=False, unique=True)
    nome = db.Column(db.String(40), nullable=False)
    # Só os ativos aparecem na escolha do local.
    is_active = db.Column(db.Boolean, default=False, nullable=False)

    @property
    def rotulo(self):
        return f'{self.nome} ({self.sigla})'


class Contratante(db.Model):
    """Na tela, o CLIENTE: quem contrata (ex.: Grupo GL). O cliente tem um ou
    mais CONTRATOS (``Contrato``), e cada contrato agrupa as OPERAÇÕES dele
    (a tabela ``clients``: "Armazém 1", "Swap")."""
    __tablename__ = 'contratantes'
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, db.ForeignKey('empresas.id', ondelete='RESTRICT'),
                           nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False)
    # Centro de custo PAI; cada local guarda o seu subcentro (clients.cost_center).
    centro_custo = db.Column(db.String(50))
    # O gerente responsável pelo cliente (D43: o gerente é do cliente, não do estado).
    gerente_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                           nullable=True, index=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Prazo de atendimento da ocorrência do QR público, em minutos, por tipo
    # (Q2: configurável por cliente; sem valor, a ocorrência fica sem prazo).
    prazos_ocorrencia_json = db.Column(db.Text)
    # Régua de prazo dos chamados deste cliente, em horas por prioridade (D9).
    # Vazio = a régua padrão (urgente 4 h, alta 24 h, média 72 h, baixa 7 dias).
    prazos_chamado_json = db.Column(db.Text)
    # Prazo para o gestor ver o pedido de insumo do posto, em horas (Fase 7).
    # Vazio = 48 h.
    prazo_pedido_insumo_horas = db.Column(db.Integer)
    # Portal do cliente (Fase 9B, R5): mostrar ao cliente o NOME de quem fez
    # o checklist. Desligado = só a função ("Encarregado", "ASG"). Só ligar
    # depois do aval do jurídico (D25).
    mostrar_nome_executor = db.Column(db.Boolean, default=False, nullable=False,
                                      server_default=db.false())
    # A logo do cliente (assistente "Novo contrato", 22/10/2026): PNG reduzido
    # guardado no armazenamento; vai na etiqueta do QR. Vazio = o nome em texto.
    logo_key = db.Column(db.String(200))
    # Cliente de TESTE (teste de persona, 27/12/2026): o cliente criado para
    # treinar, demonstrar ou estressar o sistema. As operações dele ficam fora
    # de todo indicador, contagem e relatório (``facilities/de_teste.py``).
    de_teste = db.Column(db.Boolean, default=False, nullable=False,
                         server_default=db.false())

    empresa = db.relationship('Empresa')
    gerente = db.relationship('User', foreign_keys=[gerente_id])

    __table_args__ = (
        db.UniqueConstraint('empresa_id', 'nome', name='uq_contratantes_empresa_nome'),
    )


class Contrato(db.Model):
    """Na tela, o CONTRATO: o que o cliente contratou, e que agrupa as
    operações (decisão do dono, 27/12/2026: Cliente › Contrato › Operação).

    O Grupo GL é um contrato com seis operações (Armazém 1 a 5 e Swap); outro
    cliente tem um contrato só, com uma operação só. Todo cliente nasce com um
    contrato de mesmo nome — o "contrato único" de quem não precisa dividir —,
    e a tela não escreve esse nome duas vezes (``facilities/nomes.py``).

    A operação (``Client``) aponta para o contrato por ``clients.contrato_id``
    e continua apontando para o cliente por ``clients.contratante_id``: o
    contrato de uma operação é sempre do cliente dela
    (``cadastros.servico.acertar_contrato``).
    """
    __tablename__ = 'contratos'
    id = db.Column(db.Integer, primary_key=True)
    contratante_id = db.Column(db.Integer,
                               db.ForeignKey('contratantes.id', ondelete='RESTRICT'),
                               nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    contratante = db.relationship('Contratante', backref=db.backref(
        'contratos', order_by='Contrato.nome'))

    __table_args__ = (
        db.UniqueConstraint('contratante_id', 'nome', name='uq_contratos_contratante_nome'),
    )


class Setor(db.Model):
    __tablename__ = 'setores'
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    local = db.relationship('Client')

    __table_args__ = (db.UniqueConstraint('client_id', 'nome', name='uq_setores_local_nome'),)


class Ambiente(db.Model):
    """Um espaço do setor: "Banheiro masculino 2º andar", "Copa", "Doca 3"."""
    __tablename__ = 'ambientes'
    id = db.Column(db.Integer, primary_key=True)
    setor_id = db.Column(db.Integer, db.ForeignKey('setores.id', ondelete='RESTRICT'),
                         nullable=False, index=True)
    # Repetido do setor de propósito: a carteira (``require_client``) filtra
    # por local sem precisar subir a árvore. ``servico`` mantém os dois iguais.
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False)
    descricao = db.Column(db.String(300))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    setor = db.relationship('Setor', backref=db.backref('ambientes', order_by='Ambiente.nome'))

    __table_args__ = (db.UniqueConstraint('setor_id', 'nome', name='uq_ambientes_setor_nome'),)


class Equipamento(db.Model):
    __tablename__ = 'equipamentos'
    id = db.Column(db.Integer, primary_key=True)
    ambiente_id = db.Column(db.Integer, db.ForeignKey('ambientes.id', ondelete='RESTRICT'),
                            nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False)
    patrimonio = db.Column(db.String(50))
    fabricante = db.Column(db.String(80))
    modelo = db.Column(db.String(80))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    ambiente = db.relationship('Ambiente', backref=db.backref(
        'equipamentos', order_by='Equipamento.nome'))


class PontoInspecao(db.Model):
    """O lugar com QR: onde a pessoa lê o código e faz o checklist."""
    __tablename__ = 'pontos_inspecao'
    id = db.Column(db.Integer, primary_key=True)
    ambiente_id = db.Column(db.Integer, db.ForeignKey('ambientes.id', ondelete='RESTRICT'),
                            nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=False, index=True)
    # Opcional: o ponto pode ser um equipamento (o QR colado no ar-condicionado).
    equipamento_id = db.Column(db.Integer,
                               db.ForeignKey('equipamentos.id', ondelete='RESTRICT'),
                               nullable=True, index=True)
    nome = db.Column(db.String(120), nullable=False)
    descricao = db.Column(db.String(300))
    codigo_qr = db.Column(db.String(32), nullable=False, unique=True, default=novo_codigo_qr)
    # Bloco do técnico (22/10/2026): o QR da ENTRADA do local. A pessoa lê este
    # ao chegar e a chegada do dia fica registrada; só então o app libera o
    # checklist dos outros pontos. No máximo UM ponto de entrada ativo por
    # local (``servico.salvar_ponto`` garante).
    entrada_do_local = db.Column(db.Boolean, default=False, nullable=False,
                                 server_default=db.false())
    # Cadastro simplificado (27/10/2026): a ÁREA é um ponto com QR, e o
    # checklist dela (o escopo do que fazer ali) fica aqui. A rota digitada
    # como "06:00 · Banheiro 01" usa este checklist.
    checklist_id = db.Column(db.Integer, db.ForeignKey('checklist_modelos.id',
                                                       ondelete='RESTRICT'),
                             nullable=True, index=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    ambiente = db.relationship('Ambiente', backref=db.backref(
        'pontos', order_by='PontoInspecao.nome'))
    equipamento = db.relationship('Equipamento')
    checklist = db.relationship('ChecklistModelo')


@event.listens_for(PontoInspecao.codigo_qr, 'set')
def _qr_imutavel(alvo, valor, antigo, _iniciador):
    """O código do QR não muda depois de gravado: a etiqueta já está na parede."""
    if antigo in (NO_VALUE, NEVER_SET, None) or antigo == valor:
        return valor
    if alvo.id is not None:
        raise ValueError('O código do QR de um ponto não pode ser alterado.')
    return valor


class CadastroEvento(db.Model):
    """A trilha dos cadastros: quem mudou o quê, quando, de que para quê.

    Só se ACRESCENTA linha: nenhuma rota edita nem apaga evento.
    """
    __tablename__ = 'cadastro_eventos'
    id = db.Column(db.Integer, primary_key=True)
    entidade = db.Column(db.String(20), nullable=False)
    entidade_id = db.Column(db.Integer, nullable=False)
    # O local do registro (quando houver): a trilha de um local sai num filtro só.
    client_id = db.Column(db.Integer, db.ForeignKey('clients.id', ondelete='RESTRICT'),
                          nullable=True, index=True)
    acao = db.Column(db.String(20), nullable=False)
    antes_json = db.Column(db.Text)
    depois_json = db.Column(db.Text)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                        nullable=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    autor = db.relationship('User')

    __table_args__ = (
        db.Index('ix_cadastro_eventos_entidade', 'entidade', 'entidade_id'),
    )


class Convite(db.Model):
    """O convite para entrar no sistema (assistente "Novo contrato").

    Quem convida (administrador, gerente ou coordenador) escolhe o perfil, o
    superior e os locais; a pessoa abre o link, cria a própria senha e já
    entra no lugar certo. Só o HASH do link fica no banco: quem lê o banco
    não consegue usar convite nenhum. O link vale 7 dias e uma vez só.
    """
    __tablename__ = 'convites'
    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    nome = db.Column(db.String(100), nullable=False)
    # E-mail e telefone cifrados no banco (core/cifra.py); o índice cego
    # acha os convites abertos de um e-mail.
    _email = db.Column('email', Cifrado(), nullable=False)
    email = cifra.email_cifrado('_email', 'email_index')
    email_index = db.Column(db.String(64), nullable=False, index=True)
    telefone = db.Column(Cifrado())
    role = db.Column(db.String(20), nullable=False)
    superior_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                            nullable=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey('contratantes.id', ondelete='RESTRICT'),
                           nullable=True)
    # Ids dos locais (``clients``) que a pessoa vai ver, em JSON.
    locais_json = db.Column(db.Text, nullable=False, default='[]')
    criado_por_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                              nullable=False, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    expira_em = db.Column(db.DateTime, nullable=False)
    aceito_em = db.Column(db.DateTime)
    usuario_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'),
                           nullable=True)
    cancelado_em = db.Column(db.DateTime)

    criado_por = db.relationship('User', foreign_keys=[criado_por_id])
    superior = db.relationship('User', foreign_keys=[superior_id])
    usuario = db.relationship('User', foreign_keys=[usuario_id])
    cliente = db.relationship('Contratante')

    def situacao(self, agora=None):
        if self.aceito_em:
            return 'aceito'
        if self.cancelado_em:
            return 'cancelado'
        if (agora or datetime.utcnow()) >= self.expira_em:
            return 'vencido'
        return 'pendente'


# Ordem segura para limpar nos testes (filho antes do pai).
MODELOS_EM_ORDEM_DE_LIMPEZA = (Convite, CadastroEvento, PontoInspecao, Equipamento, Ambiente,
                               Setor, Contrato, Contratante, Empresa)
