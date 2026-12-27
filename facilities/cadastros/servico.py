"""Todas as regras dos cadastros. As rotas só leem o formulário e chamam aqui.

As regras, em uma frase cada:

* Nada se apaga; desativar um nível desativa o que está abaixo dele (cada um
  com o seu evento na trilha). Reativar não reativa os filhos: quem reativa
  escolhe o que volta.
* Não se cria nem se reativa nada debaixo de um nível desativado.
* Nome repetido no mesmo nível é recusado sem olhar maiúsculas e minúsculas
  ("Copa" e "copa" são o mesmo ambiente), inclusive contra os desativados —
  a mensagem manda reativar o antigo, para o histórico não se partir em dois.
* Mover só dentro do mesmo local: o histórico (checklists, chamados) é do
  local, e um ambiente que muda de local levaria o histórico junto.
* Toda gravação deixa um evento na trilha com o antes e o depois. O commit é
  de quem chama.
"""
import json
from datetime import date, datetime, time

from facilities.extensions import db
from facilities.core.models import Client, User
from facilities.cadastros.models import (ENTIDADES, Ambiente, CadastroEvento, Contratante,
                                         Empresa, Equipamento, Estado, PontoInspecao, Setor)

# Quem pode ser o gerente responsável por um cliente (D43): o perfil gerente.
PERFIS_DE_GERENTE = ('gerente',)


class CadastroInvalido(ValueError):
    """Erro com mensagem pronta para a tela."""


# ── Trilha ────────────────────────────────────────────────────────────────

_FORA_DA_FOTO = {'created_at', 'password_hash'}


def foto(obj):
    """As colunas do registro, num dicionário que vira JSON."""
    if obj is None:
        return None
    dados = {}
    for col in obj.__table__.columns:
        if col.name in _FORA_DA_FOTO:
            continue
        valor = getattr(obj, col.key)
        if isinstance(valor, (datetime, date, time)):
            valor = valor.isoformat()
        dados[col.name] = valor
    return dados


def registrar(entidade, obj, acao, antes, autor, client_id=None):
    db.session.flush()
    db.session.add(CadastroEvento(
        entidade=entidade, entidade_id=obj.id, client_id=client_id, acao=acao,
        antes_json=json.dumps(antes, ensure_ascii=False) if antes is not None else None,
        depois_json=json.dumps(foto(obj), ensure_ascii=False),
        user_id=getattr(autor, 'id', None)))


def eventos(entidade=None, entidade_id=None, client_id=None, limite=200):
    q = CadastroEvento.query
    if entidade:
        q = q.filter(CadastroEvento.entidade == entidade)
    if entidade_id:
        q = q.filter(CadastroEvento.entidade_id == entidade_id)
    if client_id:
        q = q.filter(CadastroEvento.client_id == client_id)
    return q.order_by(CadastroEvento.criado_em.desc(), CadastroEvento.id.desc()).limit(limite).all()


def diferencas(evento):
    """[(campo, antes, depois)] do que mudou num evento (para a tela)."""
    antes = json.loads(evento.antes_json) if evento.antes_json else {}
    depois = json.loads(evento.depois_json) if evento.depois_json else {}
    campos = [c for c in depois if c != 'id' and antes.get(c) != depois.get(c)]
    return [(c, antes.get(c), depois.get(c)) for c in campos]


# ── Ajudantes ─────────────────────────────────────────────────────────────

def _texto(dados, campo, limite, obrigatorio=None):
    valor = (dados.get(campo) or '').strip()[:limite]
    if obrigatorio and not valor:
        raise CadastroInvalido(obrigatorio)
    return valor or None


def _id(dados, campo):
    bruto = str(dados.get(campo) or '').strip()
    return int(bruto) if bruto.isdigit() else None


def _nome_livre(modelo, nome, atual=None, **pai):
    """Recusa nome repetido no mesmo nível (sem olhar maiúsculas)."""
    q = modelo.query.filter(db.func.lower(modelo.nome) == nome.lower())
    for coluna, valor in pai.items():
        q = q.filter(getattr(modelo, coluna) == valor)
    if atual is not None and atual.id is not None:
        q = q.filter(modelo.id != atual.id)
    outro = q.first()
    if outro is None:
        return
    if not outro.is_active:
        raise CadastroInvalido(f'Já existe "{outro.nome}" aqui, desativado. '
                               'Reative o cadastro antigo em vez de criar outro.')
    raise CadastroInvalido(f'Já existe "{outro.nome}" aqui.')


# ── Centro de custo: um código, um dono (teste de estresse, 27/12/2026) ───
# Dois locais (ou dois clientes) ficavam com o mesmo centro de custo sem
# aviso nenhum — e é por esse código que a operação se reconhece no
# financeiro. A conferência não olha maiúsculas nem os espaços das pontas; o
# cadastro excluído não prende o código, o desativado prende (o histórico
# dele continua saindo nos relatórios com esse código). Só confere quando o
# código é novo ou mudou: um repetido antigo não trava a edição do resto.

def _chave_do_codigo(valor):
    return (valor or '').strip().lower()


def local_com_o_centro_de_custo(codigo, local=None):
    """O OUTRO local (não excluído) que já usa este centro de custo, ou None."""
    from facilities.core.models import Client
    chave = _chave_do_codigo(codigo)
    if not chave:
        return None
    q = Client.query.filter(Client.is_deleted.is_(False), Client.cost_center.isnot(None),
                            db.func.lower(db.func.trim(Client.cost_center)) == chave)
    if local is not None and local.id is not None:
        q = q.filter(Client.id != local.id)
    return q.order_by(Client.id).first()


def conferir_centro_de_custo_do_local(codigo, local=None, antes=None):
    """Recusa o centro de custo que já é de outro local, dizendo de quem é.
    ``antes``: o código que o local tinha — igual ao novo, nada a conferir."""
    if _chave_do_codigo(codigo) == _chave_do_codigo(antes):
        return
    with db.session.no_autoflush:
        outro = local_com_o_centro_de_custo(codigo, local)
    if outro is None:
        return
    de_quem = f'do local "{outro.name}"'
    if outro.contratante is not None:
        de_quem += f' (cliente {outro.contratante.nome})'
    if not outro.is_active:
        de_quem += ', que está desativado'
    raise CadastroInvalido(
        f'O centro de custo "{outro.cost_center.strip()}" já é {de_quem}. Cada local tem o '
        'seu código: use outro ou deixe o campo em branco.')


def cliente_com_o_centro_de_custo(codigo, contratante=None):
    """O OUTRO cliente que já usa este centro de custo (o "pai"), ou None."""
    chave = _chave_do_codigo(codigo)
    if not chave:
        return None
    q = Contratante.query.filter(Contratante.centro_custo.isnot(None),
                                 db.func.lower(db.func.trim(Contratante.centro_custo)) == chave)
    if contratante is not None and contratante.id is not None:
        q = q.filter(Contratante.id != contratante.id)
    return q.order_by(Contratante.id).first()


def conferir_centro_de_custo_do_cliente(codigo, contratante=None, antes=None):
    if _chave_do_codigo(codigo) == _chave_do_codigo(antes):
        return
    with db.session.no_autoflush:
        outro = cliente_com_o_centro_de_custo(codigo, contratante)
    if outro is None:
        return
    raise CadastroInvalido(
        f'O centro de custo "{outro.centro_custo.strip()}" já é do cliente "{outro.nome}"'
        + ('' if outro.is_active else ', que está desativado')
        + '. Cada cliente tem o seu código: use outro ou deixe o campo em branco.')


def _do_local(modelo, oid, local, rotulo):
    obj = db.session.get(modelo, oid) if oid else None
    if obj is None or obj.client_id != local.id:
        raise CadastroInvalido(f'Escolha um {rotulo} deste local.')
    return obj


# ── Empresa, estado e cliente ─────────────────────────────────────────────

def salvar_empresa(empresa, dados, autor):
    nova = empresa is None
    antes = foto(empresa)
    empresa = empresa or Empresa(is_active=True)
    nome = _texto(dados, 'nome', 120, 'Informe o nome da empresa.')
    if nova or nome.lower() != (empresa.nome or '').lower():
        outra = Empresa.query.filter(db.func.lower(Empresa.nome) == nome.lower()).first()
        if outra is not None and outra.id != empresa.id:
            raise CadastroInvalido('Já existe uma empresa com este nome.')
    empresa.nome = nome
    empresa.cnpj = _texto(dados, 'cnpj', 18)
    if nova:
        db.session.add(empresa)
    registrar('empresa', empresa, 'criado' if nova else 'alterado', antes, autor)
    return empresa


def definir_estado_ativo(estado, ativo, autor):
    if bool(estado.is_active) == bool(ativo):
        return estado
    if not ativo:
        em_uso = Client.query.filter(Client.estado_id == estado.id,
                                     Client.is_deleted.is_(False),
                                     Client.is_active.is_(True)).count()
        if em_uso:
            raise CadastroInvalido(f'{estado.nome} tem {em_uso} local(is) ativo(s). '
                                   'Mude o estado deles antes de desativar.')
    antes = foto(estado)
    estado.is_active = bool(ativo)
    registrar('estado', estado, 'reativado' if ativo else 'desativado', antes, autor)
    return estado


def gerentes_possiveis():
    return (User.query.filter(User.is_deleted.is_(False), User.is_active.is_(True),
                              User.role.in_(PERFIS_DE_GERENTE))
            .order_by(User.name).all())


def _gerente_valido(gid):
    if gid is None:
        return None
    u = db.session.get(User, gid)
    if u is None or u.is_deleted or not u.is_active or u.role not in PERFIS_DE_GERENTE:
        raise CadastroInvalido('O gerente responsável precisa ser uma pessoa ativa com '
                               'o perfil Gerente.')
    return gid


def salvar_contratante(contratante, dados, autor):
    nova = contratante is None
    antes = foto(contratante)
    contratante = contratante or Contratante(is_active=True)
    nome = _texto(dados, 'nome', 120, 'Informe o nome do cliente.')
    empresa = db.session.get(Empresa, _id(dados, 'empresa_id') or 0)
    if empresa is None:
        raise CadastroInvalido('Escolha a empresa do grupo que atende este cliente.')
    if not empresa.is_active and empresa.id != contratante.empresa_id:
        raise CadastroInvalido('Esta empresa está desativada.')
    _nome_livre(Contratante, nome, contratante, empresa_id=empresa.id)
    contratante.nome = nome
    contratante.empresa_id = empresa.id
    centro_custo = _texto(dados, 'centro_custo', 50)
    conferir_centro_de_custo_do_cliente(centro_custo, contratante,
                                        antes=None if nova else contratante.centro_custo)
    contratante.centro_custo = centro_custo
    contratante.gerente_id = _gerente_valido(_id(dados, 'gerente_id'))
    contratante.prazos_ocorrencia_json = _prazos_de_ocorrencia(dados)
    # A régua de prazo e (teste 360-2) a regra da foto de conclusão moram no
    # mesmo JSON do cliente: ``{"alta": 12, "foto_conclusao": {...}}``.
    regras_do_chamado = _regua_de_chamado(dados)
    foto_conclusao = _foto_de_conclusao(contratante, dados)
    if foto_conclusao:
        regras_do_chamado[CHAVE_FOTO_DE_CONCLUSAO] = foto_conclusao
    contratante.prazos_chamado_json = (json.dumps(regras_do_chamado, sort_keys=True)
                                       if regras_do_chamado else None)
    contratante.prazo_pedido_insumo_horas = _prazo_do_pedido(dados)
    # R5 (Fase 9B): só o administrador liga o nome de quem fez o checklist no
    # portal — e só depois do aval do jurídico (D25). Para os outros, fica.
    if autor is not None and autor._effective_role() == 'master':
        contratante.mostrar_nome_executor = dados.get('mostrar_nome_executor') in ('1', 'on')
    elif nova:
        contratante.mostrar_nome_executor = False
    if nova:
        db.session.add(contratante)
    registrar('contratante', contratante, 'criado' if nova else 'alterado', antes, autor)
    return contratante


def _prazos_de_ocorrencia(dados):
    """O SLA (minutos) por categoria de aviso do QR público. Vazio = o padrão
    da categoria (``rotas/sla.py``); 0 = o cliente não tem prazo nela."""
    from facilities.rotas.models import TIPOS_OCORRENCIA_PUBLICA
    prazos = {}
    for tipo, rotulo in TIPOS_OCORRENCIA_PUBLICA.items():
        bruto = str(dados.get(f'prazo_{tipo}') or '').strip()
        if not bruto:
            continue
        if not bruto.isdigit() or not (int(bruto) == 0 or 5 <= int(bruto) <= 7 * 24 * 60):
            raise CadastroInvalido(f'Prazo de "{rotulo}": em minutos, de 5 a 10080 (7 dias) — '
                                   'ou 0 para ficar sem prazo.')
        prazos[tipo] = int(bruto)
    return json.dumps(prazos, sort_keys=True) if prazos else None


def _regua_de_chamado(dados):
    """Horas por prioridade (D9); vazio = a régua padrão naquela prioridade."""
    from facilities.chamados.models import PRIORIDADES
    regua = {}
    for prioridade, rotulo in PRIORIDADES.items():
        bruto = str(dados.get(f'regua_{prioridade}') or '').strip()
        if not bruto:
            continue
        if not bruto.isdigit() or not 1 <= int(bruto) <= 90 * 24:
            raise CadastroInvalido(f'Prazo de chamado "{rotulo}": em horas, de 1 a 2160 '
                                   '(90 dias).')
        regua[prioridade] = int(bruto)
    return regua


# ── A foto de conclusão do chamado (teste 360-2) ──────────────────────────
#
# Por padrão a foto do serviço feito é opcional. O cliente pode pedir que ela
# seja OBRIGATÓRIA em certos tipos de chamado (limpeza, hidráulica…) e/ou em
# certas áreas dos locais dele. A regra fica no JSON de regras de chamado do
# cliente (``Contratante.prazos_chamado_json``), numa chave reservada — a
# régua de prazo só lê as chaves que são prioridades, então as duas convivem
# sem coluna nova.
CHAVE_FOTO_DE_CONCLUSAO = 'foto_conclusao'
# O formulário que traz o bloco da foto manda este campo; os que não trazem
# (o assistente "Novo contrato", o cadastro simplificado) não apagam a regra.
CAMPO_FOTO_ENVIADA = 'foto_conclusao_enviada'


def _lista(dados, campo):
    if hasattr(dados, 'getlist'):
        return [str(x) for x in dados.getlist(campo)]
    bruto = dados.get(campo) or []
    return [str(x) for x in (bruto if isinstance(bruto, (list, tuple)) else [bruto])]


def areas_do_cliente(contratante):
    """As áreas ativas dos locais deste cliente → ``[(área, local)]`` em
    ordem de local e de nome. Cliente novo (sem id) não tem nenhuma."""
    from facilities.passagem.models import DiarioArea
    if contratante is None or contratante.id is None:
        return []
    return (db.session.query(DiarioArea, Client)
            .join(Client, Client.id == DiarioArea.client_id)
            .filter(Client.contratante_id == contratante.id, Client.is_deleted.is_(False),
                    DiarioArea.ativo.is_(True))
            .order_by(Client.name, DiarioArea.nome).all())


def foto_de_conclusao_de(contratante):
    """``{'tipos': [...], 'areas': [...]}`` — onde a foto de conclusão é
    obrigatória neste cliente. Sem regra (o padrão), as duas listas vazias."""
    vazio = {'tipos': [], 'areas': []}
    if contratante is None or not contratante.prazos_chamado_json:
        return vazio
    try:
        regra = json.loads(contratante.prazos_chamado_json).get(CHAVE_FOTO_DE_CONCLUSAO) or {}
        return {'tipos': [str(t) for t in regra.get('tipos') or []],
                'areas': [int(a) for a in regra.get('areas') or []]}
    except (ValueError, TypeError, AttributeError):
        return vazio


def _foto_de_conclusao(contratante, dados):
    """A regra que fica depois deste envio: a do formulário, quando ele traz
    o bloco; senão a que já estava. ``None`` = sem regra (foto opcional)."""
    from facilities.chamados.models import CATEGORIAS
    if dados.get(CAMPO_FOTO_ENVIADA) not in ('1', 'on', 1, True):
        atual = foto_de_conclusao_de(contratante)
        return atual if (atual['tipos'] or atual['areas']) else None
    tipos = sorted({t for t in _lista(dados, 'foto_tipo') if t in CATEGORIAS})
    validas = {a.id for a, _local in areas_do_cliente(contratante)}
    areas = sorted({int(a) for a in _lista(dados, 'foto_area') if a.isdigit()} & validas)
    return {'tipos': tipos, 'areas': areas} if (tipos or areas) else None


def _prazo_do_pedido(dados):
    bruto = str(dados.get('prazo_pedido_insumo_horas') or '').strip()
    if not bruto:
        return None
    if not bruto.isdigit() or not 1 <= int(bruto) <= 720:
        raise CadastroInvalido('Prazo do pedido de insumo: em horas, de 1 a 720 (30 dias).')
    return int(bruto)


def regua_de(contratante):
    """Só a régua de prazo (horas por prioridade): a regra da foto de
    conclusão, que mora no mesmo JSON, sai por ``foto_de_conclusao_de``."""
    regras = json.loads(contratante.prazos_chamado_json) \
        if contratante and contratante.prazos_chamado_json else {}
    return {k: v for k, v in regras.items() if k != CHAVE_FOTO_DE_CONCLUSAO}


def prazos_de(contratante):
    return json.loads(contratante.prazos_ocorrencia_json) \
        if contratante and contratante.prazos_ocorrencia_json else {}


def definir_ativo_simples(entidade, obj, ativo, autor):
    """Empresa e cliente: desativar não mexe nos locais (eles têm vida própria)."""
    if bool(obj.is_active) == bool(ativo):
        return obj
    antes = foto(obj)
    obj.is_active = bool(ativo)
    registrar(entidade, obj, 'reativado' if ativo else 'desativado', antes, autor)
    return obj


def vincular_local(local, dados, autor):
    """O cliente e o estado do local, vindos do formulário de locais.

    Campos vazios ficam vazios: o local antigo, sem cliente, continua valendo.
    """
    cid = _id(dados, 'contratante_id')
    eid = _id(dados, 'estado_id')
    if cid is not None:
        c = db.session.get(Contratante, cid)
        if c is None or (not c.is_active and c.id != local.contratante_id):
            raise CadastroInvalido('Escolha um cliente ativo.')
    if eid is not None:
        e = db.session.get(Estado, eid)
        if e is None:
            raise CadastroInvalido('Escolha o estado do local.')
        # Qualquer um dos 27 estados vale (teste de estresse): o escolhido
        # passa a "em uso" sozinho.
        definir_estado_ativo(e, True, autor)
    local.contratante_id = cid
    local.estado_id = eid


def registrar_local(local, antes, autor, nova=False):
    acao = 'criado' if nova else 'alterado'
    if not nova and antes and antes.get('is_active') != bool(local.is_active):
        acao = 'reativado' if local.is_active else 'desativado'
    registrar('local', local, acao, antes, autor, client_id=local.id)


# ── Árvore do local ───────────────────────────────────────────────────────

def salvar_setor(local, setor, dados, autor):
    nova = setor is None
    antes = foto(setor)
    nome = _texto(dados, 'nome', 120, 'Informe o nome do setor.')
    setor = setor or Setor(client_id=local.id, is_active=True)
    _nome_livre(Setor, nome, setor, client_id=local.id)
    setor.nome = nome
    if nova:
        db.session.add(setor)
    registrar('setor', setor, 'criado' if nova else 'alterado', antes, autor, local.id)
    return setor


def salvar_ambiente(local, ambiente, dados, autor):
    nova = ambiente is None
    antes = foto(ambiente)
    nome = _texto(dados, 'nome', 120, 'Informe o nome do ambiente.')
    setor = _do_local(Setor, _id(dados, 'setor_id'), local, 'setor')
    mudou_setor = not nova and setor.id != ambiente.setor_id
    if (nova or mudou_setor) and not setor.is_active:
        raise CadastroInvalido('Este setor está desativado.')
    ambiente = ambiente or Ambiente(client_id=local.id, is_active=True)
    _nome_livre(Ambiente, nome, ambiente, setor_id=setor.id)
    ambiente.nome = nome
    ambiente.setor_id = setor.id
    ambiente.descricao = _texto(dados, 'descricao', 300)
    if nova:
        db.session.add(ambiente)
    acao = 'criado' if nova else ('movido' if mudou_setor else 'alterado')
    registrar('ambiente', ambiente, acao, antes, autor, local.id)
    return ambiente


def salvar_equipamento(local, equipamento, dados, autor):
    nova = equipamento is None
    antes = foto(equipamento)
    nome = _texto(dados, 'nome', 120, 'Informe o nome do equipamento.')
    ambiente = _do_local(Ambiente, _id(dados, 'ambiente_id'), local, 'ambiente')
    mudou = not nova and ambiente.id != equipamento.ambiente_id
    if (nova or mudou) and not ambiente.is_active:
        raise CadastroInvalido('Este ambiente está desativado.')
    equipamento = equipamento or Equipamento(client_id=local.id, is_active=True)
    equipamento.nome = nome
    equipamento.ambiente_id = ambiente.id
    equipamento.patrimonio = _texto(dados, 'patrimonio', 50)
    equipamento.fabricante = _texto(dados, 'fabricante', 80)
    equipamento.modelo = _texto(dados, 'modelo', 80)
    if nova:
        db.session.add(equipamento)
    acao = 'criado' if nova else ('movido' if mudou else 'alterado')
    registrar('equipamento', equipamento, acao, antes, autor, local.id)
    return equipamento


def salvar_ponto(local, ponto, dados, autor):
    nova = ponto is None
    antes = foto(ponto)
    nome = _texto(dados, 'nome', 120, 'Informe o nome do ponto.')
    ambiente = _do_local(Ambiente, _id(dados, 'ambiente_id'), local, 'ambiente')
    mudou = not nova and ambiente.id != ponto.ambiente_id
    if (nova or mudou) and not ambiente.is_active:
        raise CadastroInvalido('Este ambiente está desativado.')
    eq_id = _id(dados, 'equipamento_id')
    if eq_id is not None:
        eq = _do_local(Equipamento, eq_id, local, 'equipamento')
        if eq.ambiente_id != ambiente.id:
            raise CadastroInvalido('O equipamento precisa estar no mesmo ambiente do ponto.')
    ponto = ponto or PontoInspecao(client_id=local.id, is_active=True)
    _nome_livre(PontoInspecao, nome, ponto, ambiente_id=ambiente.id)
    ponto.nome = nome
    ponto.ambiente_id = ambiente.id
    ponto.equipamento_id = eq_id
    ponto.descricao = _texto(dados, 'descricao', 300)
    # Só mexe na marca de entrada quando o formulário trouxe o campo: a tela
    # que ainda não o tem não desmarca a entrada de quem já a definiu.
    if 'entrada_do_local' in dados:
        entrada = _ligado(dados.get('entrada_do_local'))
        if entrada and ponto.is_active:
            exigir_uma_entrada(local.id, ponto)
        ponto.entrada_do_local = entrada
    if nova:
        db.session.add(ponto)
    acao = 'criado' if nova else ('movido' if mudou else 'alterado')
    registrar('ponto', ponto, acao, antes, autor, local.id)
    return ponto


def _ligado(valor):
    return str(valor if valor is not None else '').strip().lower() in ('1', 'true', 'on', 'sim')


def ponto_de_entrada(client_id):
    """O ponto ATIVO marcado como entrada do local (ou None)."""
    return (PontoInspecao.query.filter_by(client_id=client_id, entrada_do_local=True,
                                          is_active=True).order_by(PontoInspecao.id).first())


def exigir_uma_entrada(client_id, ponto):
    """No máximo UM ponto de entrada ativo por local."""
    outro = ponto_de_entrada(client_id)
    if outro is not None and (ponto is None or outro.id != ponto.id):
        raise CadastroInvalido(f'Este local já tem um ponto de entrada: "{outro.nome}" '
                               f'({outro.ambiente.nome}). Desmarque-o antes.')


# entidade → (modelo, pai como atributo, filhos como atributos)
ARVORE = {
    'setor': (Setor, None, ('ambientes',)),
    'ambiente': (Ambiente, 'setor', ('equipamentos', 'pontos')),
    'equipamento': (Equipamento, 'ambiente', ()),
    'ponto': (PontoInspecao, 'ambiente', ()),
}
_ENTIDADE_DO_FILHO = {'ambientes': 'ambiente', 'equipamentos': 'equipamento',
                      'pontos': 'ponto'}


def item_do_local(entidade, oid, local):
    if entidade not in ARVORE:
        raise CadastroInvalido('Cadastro desconhecido.')
    return _do_local(ARVORE[entidade][0], oid, local, ENTIDADES[entidade].lower())


def definir_ativo(entidade, obj, ativo, autor):
    """Desativa (com os filhos, em cascata) ou reativa (só o próprio)."""
    modelo, pai, filhos = ARVORE[entidade]
    if bool(obj.is_active) == bool(ativo):
        return obj
    if ativo:
        dono = getattr(obj, pai) if pai else None
        if dono is not None and not dono.is_active:
            raise CadastroInvalido(f'Reative primeiro "{dono.nome}", que está acima deste.')
        if entidade == 'ponto' and obj.entrada_do_local:
            exigir_uma_entrada(obj.client_id, obj)
    antes = foto(obj)
    obj.is_active = bool(ativo)
    registrar(entidade, obj, 'reativado' if ativo else 'desativado', antes, autor, obj.client_id)
    if not ativo:
        for atributo in filhos:
            for filho in getattr(obj, atributo):
                if filho.is_active:
                    definir_ativo(_ENTIDADE_DO_FILHO[atributo], filho, False, autor)
    return obj


def arvore(local, com_inativos=False):
    """Os setores do local, cada um com os seus ambientes (e o que há neles)."""
    q = Setor.query.filter(Setor.client_id == local.id)
    if not com_inativos:
        q = q.filter(Setor.is_active.is_(True))
    return q.order_by(Setor.nome).all()


def ponto_pelo_codigo(codigo):
    codigo = (codigo or '').strip()
    if not codigo or len(codigo) > 32:
        return None
    return PontoInspecao.query.filter_by(codigo_qr=codigo).first()
