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
from decimal import Decimal

from facilities import dinheiro
from facilities.extensions import db
from facilities.core.models import Client, User
from facilities.cadastros.models import (ENTIDADES, Ambiente, CadastroEvento, Contratante,
                                         Contrato, Empresa, Equipamento, Estado, PontoInspecao,
                                         Setor)
from facilities.nomes import juntar, mesmo_nome
from facilities.textos import plural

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
        elif isinstance(valor, Decimal):
            valor = str(valor)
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


# O id que não cabe na coluna (``integer`` do Postgres) é registro que não
# existe: vira um id que nunca existe, e a regra recusa com a frase de sempre
# ("Escolha um contrato deste cliente.") em vez de o banco estourar (erro 500).
_ID_QUE_NAO_EXISTE = -1
_ID_MAXIMO = 2 ** 31 - 1


def _id(dados, campo):
    bruto = str(dados.get(campo) or '').strip()
    if not bruto.isdigit():
        return None
    return int(bruto) if int(bruto) <= _ID_MAXIMO else _ID_QUE_NAO_EXISTE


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
    de_quem = f'da operação "{outro.name}"'
    if outro.contratante is not None:
        de_quem += f' (cliente {outro.contratante.nome})'
    if not outro.is_active:
        de_quem += ', que está desativado'
    raise CadastroInvalido(
        f'O centro de custo "{outro.cost_center.strip()}" já é {de_quem}. Cada operação tem '
        'o seu código: use outro ou deixe o campo em branco.')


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
        raise CadastroInvalido(f'Escolha um {rotulo} desta operação.')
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
            ativas = plural(em_uso, 'operação ativa', 'operações ativas')
            raise CadastroInvalido(f'{estado.nome} tem {ativas}. '
                                   'Mude o estado delas antes de desativar.')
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
    nome_antes = contratante.nome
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
    # Cliente de teste (fora dos indicadores): só muda quando o formulário
    # manda o campo — quem salva por outra tela não desmarca sem querer.
    if 'de_teste' in dados:
        contratante.de_teste = _sim(dados.get('de_teste'))
    if nova:
        db.session.add(contratante)
    registrar('contratante', contratante, 'criado' if nova else 'alterado', antes, autor)
    # Cliente › Contrato › Operação: o cliente nasce com o contrato único
    # (de mesmo nome), e esse contrato acompanha a troca de nome do cliente.
    if nova:
        contrato_padrao(contratante, autor)
    elif nome_antes and nome_antes != nome:
        _renomear_contrato_unico(contratante, nome_antes, autor)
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


# ── O prazo que VALE em cada campo (SLA herdado na tela, 27/12/2026) ──────
#
# O cadastro do cliente tem três grupos de prazo (avisos do QR por tipo,
# chamados por prioridade, pedido de insumo). O campo vazio HERDA o padrão do
# sistema — e a tela mostrava o campo em branco, como se não houvesse prazo.
# Aqui sai, por campo, o que está GRAVADO (``explicito``; ``None`` = vazio), o
# que VALE (``efetivo``) e de ONDE vem (``origem``), mais a frase pronta que a
# tela escreve (``dica``). Só leitura: nada disto grava o herdado como se
# fosse do cliente (``_prazos_de_ocorrencia``, ``_regua_de_chamado`` e
# ``_prazo_do_pedido`` continuam guardando só o que foi digitado).
ORIGEM_DO_CLIENTE, ORIGEM_PADRAO, ORIGEM_SEM_PRAZO = 'cliente', 'padrao', 'sem_prazo'
ROTULO_DA_ORIGEM = {ORIGEM_DO_CLIENTE: 'definido para este cliente',
                    ORIGEM_PADRAO: 'padrão do sistema',
                    ORIGEM_SEM_PRAZO: 'sem prazo (decisão do cliente)'}
SEM_PRAZO = 'Sem prazo'


def horas_em_palavras(horas):
    """``4`` → "4 h"; ``72`` → "72 h (3 dias)"; ``168`` → "168 h (7 dias)"."""
    horas = int(horas)
    dias, resto = divmod(horas, 24)
    if dias and not resto:
        return f'{horas} h ({plural(dias, "dia", "dias")})'
    return f'{horas} h'


def _minutos_em_palavras(minutos):
    """``30`` → "30 min"; ``240`` → "240 min (4 h)": o campo é em minutos, e
    o prazo longo ganha a leitura em horas."""
    from facilities.rotas import sla
    minutos = int(minutos)
    return f'{minutos} min' + (f' ({sla.em_palavras(minutos)})' if minutos >= 60 else '')


def _linha_do_prazo(chave, rotulo, explicito, efetivo, origem, padrao, em_palavras):
    """Um campo de prazo para a tela. ``efetivo`` vazio = sem prazo: a linha
    leva o motivo e o que fazer, nunca um campo mudo."""
    texto = em_palavras(efetivo) if efetivo else SEM_PRAZO
    padrao_texto = em_palavras(padrao) if padrao else None
    linha = {'chave': chave, 'rotulo': rotulo, 'explicito': explicito,
             'efetivo': efetivo or None, 'efetivo_texto': texto,
             'origem': origem, 'origem_rotulo': ROTULO_DA_ORIGEM[origem],
             'padrao': padrao or None, 'padrao_texto': padrao_texto,
             'herdado': origem == ORIGEM_PADRAO and bool(efetivo),
             'sem_prazo': not efetivo, 'motivo': None, 'acao': None}
    if efetivo and origem == ORIGEM_PADRAO:
        linha['dica'] = f'Herdado: {texto} — {ROTULO_DA_ORIGEM[origem]}'
    elif efetivo:
        linha['dica'] = (f'Vale {texto}, {ROTULO_DA_ORIGEM[origem]}'
                         + (f' (o padrão do sistema é {padrao_texto})' if padrao_texto else ''))
    elif origem == ORIGEM_SEM_PRAZO:
        linha['motivo'] = 'o cadastro deste cliente está com 0 neste campo (decisão de não ter prazo)'
        linha['acao'] = ('Para voltar a ter prazo, apague o 0'
                         + (f' (passa a valer o padrão, {padrao_texto})' if padrao_texto else '')
                         + ' ou informe o prazo.')
        linha['dica'] = f'{SEM_PRAZO}: {linha["motivo"]}. {linha["acao"]}'
    else:
        linha['motivo'] = 'o sistema não tem prazo padrão para este campo'
        linha['acao'] = 'Informe o prazo deste cliente.'
        linha['dica'] = f'{SEM_PRAZO}: {linha["motivo"]}. {linha["acao"]}'
    return linha


def sla_do_cliente(contratante):
    """Os três grupos de prazo do cadastro do cliente, campo a campo
    (``_linha_do_prazo``). ``contratante`` vazio = o cliente novo: tudo no
    padrão. O efetivo é o MESMO que cada módulo aplica: o aviso do QR por
    ``rotas.sla.sla_da_categoria``; o chamado pela régua de
    ``chamados.servico.regua_do_contrato`` (valor do cliente maior que zero,
    senão o padrão da prioridade); o pedido de insumo pela de
    ``materiais.servico.prazo_do_pedido_h``."""
    from facilities.chamados.models import PRAZO_POR_PRIORIDADE, PRIORIDADES
    from facilities.materiais.servico import PRAZO_PEDIDO_PADRAO_H
    from facilities.rotas import sla
    gravados = prazos_de(contratante) if contratante is not None else {}
    avisos = []
    for x in sla.tabela_do_cliente(contratante):
        bruto = gravados.get(x['tipo']) if isinstance(gravados, dict) else None
        explicito = bruto if type(bruto) is int else None
        avisos.append(_linha_do_prazo(x['tipo'], x['rotulo'], explicito, x['minutos'],
                                      x['origem'], sla.PRAZO_PADRAO_MIN.get(x['tipo']),
                                      _minutos_em_palavras))
    regua = regua_de(contratante) if contratante is not None else {}
    chamados = []
    for prioridade, rotulo in PRIORIDADES.items():
        padrao = int(PRAZO_POR_PRIORIDADE[prioridade].total_seconds() // 3600)
        try:
            do_cliente = int(regua.get(prioridade) or 0)
        except (TypeError, ValueError):
            do_cliente = 0
        vale_o_do_cliente = do_cliente > 0
        chamados.append(_linha_do_prazo(
            prioridade, rotulo, do_cliente if vale_o_do_cliente else None,
            do_cliente if vale_o_do_cliente else padrao,
            ORIGEM_DO_CLIENTE if vale_o_do_cliente else ORIGEM_PADRAO, padrao,
            horas_em_palavras))
    horas = getattr(contratante, 'prazo_pedido_insumo_horas', None)
    do_cliente = horas if horas and horas > 0 else None
    pedido = _linha_do_prazo('pedido_insumo', 'Pedido de insumo', do_cliente,
                             do_cliente or PRAZO_PEDIDO_PADRAO_H,
                             ORIGEM_DO_CLIENTE if do_cliente else ORIGEM_PADRAO,
                             PRAZO_PEDIDO_PADRAO_H, horas_em_palavras)
    return {'avisos': avisos, 'chamados': chamados, 'pedido': pedido}


def definir_ativo_simples(entidade, obj, ativo, autor):
    """Empresa, cliente e contrato: desativar não mexe nas operações (elas
    têm vida própria). O contrato com operação ativa não desativa: a operação
    ficaria debaixo de um contrato que não vale mais."""
    if bool(obj.is_active) == bool(ativo):
        return obj
    if entidade == 'contrato' and not ativo:
        # Conta no banco, e não pela relação em memória: a operação que acabou
        # de mudar de contrato nesta mesma gravação já não está neste.
        db.session.flush()
        ativas = Client.query.filter(Client.contrato_id == obj.id, Client.is_active.is_(True),
                                     Client.is_deleted.is_(False)).count()
        if ativas:
            raise CadastroInvalido(
                f'O contrato "{obj.nome}" tem '
                f'{plural(ativas, "operação ativa", "operações ativas")}. '
                'Passe-as para outro contrato ou desative-as antes.')
    antes = foto(obj)
    obj.is_active = bool(ativo)
    registrar(entidade, obj, 'reativado' if ativo else 'desativado', antes, autor)
    return obj


# ── Contrato: o nível entre o cliente e a operação (27/12/2026) ───────────
# Cliente › Contrato › Operação. O contrato é sempre do cliente da operação;
# quem não escolhe contrato fica no "contrato único" do cliente (o de mesmo
# nome), que nasce junto com o cliente. As regras moram aqui para o
# assistente, o cadastro simplificado e a tela do administrador darem o mesmo.

def _sim(valor):
    """O sim/não de um formulário (JSON ``true``, "1", "on", "sim") → bool."""
    if isinstance(valor, str):
        return valor.strip().lower() in ('1', 'true', 'on', 'sim', 'yes')
    return bool(valor)


def contratos_do_cliente(contratante, com_inativos=True):
    q = Contrato.query.filter_by(contratante_id=contratante.id)
    if not com_inativos:
        q = q.filter(Contrato.is_active.is_(True))
    return q.order_by(Contrato.nome, Contrato.id).all()


def contrato_padrao(contratante, autor=None):
    """O contrato único do cliente: o de mesmo nome; sem ele, o ativo mais
    antigo; sem nenhum, nasce agora (com o nome do cliente)."""
    db.session.flush()
    todos = Contrato.query.filter_by(contratante_id=contratante.id).order_by(Contrato.id).all()
    for k in todos:
        if mesmo_nome(k.nome, contratante.nome):
            return k
    ativos = [k for k in todos if k.is_active]
    if ativos or todos:
        return (ativos or todos)[0]
    k = Contrato(contratante_id=contratante.id, nome=contratante.nome,
                 is_active=bool(contratante.is_active))
    db.session.add(k)
    registrar('contrato', k, 'criado', None, autor)
    return k


def _renomear_contrato_unico(contratante, nome_antes, autor):
    """O cliente mudou de nome: o contrato que levava o nome antigo (o
    contrato único) muda junto — senão a tela passaria a mostrar o nome velho
    como se fosse um contrato à parte."""
    for k in Contrato.query.filter_by(contratante_id=contratante.id).all():
        if mesmo_nome(k.nome, nome_antes):
            livre = not any(o.id != k.id and o.nome.lower() == contratante.nome.lower()
                            for o in contratante.contratos)
            if livre:
                antes = foto(k)
                k.nome = contratante.nome
                registrar('contrato', k, 'alterado', antes, autor)
            return


def salvar_contrato(contrato, dados, autor, contratante=None):
    """Cria (``contrato`` vazio, com o ``contratante``) ou renomeia."""
    nova = contrato is None
    antes = foto(contrato)
    if nova:
        if contratante is None:
            raise CadastroInvalido('Escolha o cliente deste contrato.')
        if not contratante.is_active:
            raise CadastroInvalido('Este cliente está desativado.')
        contrato = Contrato(contratante_id=contratante.id, is_active=True)
    nome = _texto(dados, 'nome', 120, 'Informe o nome do contrato.')
    _nome_livre(Contrato, nome, contrato, contratante_id=contrato.contratante_id)
    contrato.nome = nome
    if nova:
        db.session.add(contrato)
    registrar('contrato', contrato, 'criado' if nova else 'alterado', antes, autor)
    return contrato


def acertar_contrato(local, contrato_id=None, autor=None, nome_novo=None):
    """Põe a operação no contrato certo — sempre um contrato do cliente dela.

    ``contrato_id``: o escolhido na tela; ``nome_novo``: um contrato a criar
    agora ("Novo contrato" no formulário da operação). Sem um nem outro, a
    operação fica onde está (se o contrato ainda é do cliente dela) ou vai
    para o contrato único do cliente. Operação sem cliente não tem contrato.
    """
    if local.contratante_id is None:
        local.contrato = None
        local.contrato_id = None
        return None
    cliente = db.session.get(Contratante, local.contratante_id)
    nome_novo = (nome_novo or '').strip()[:120]
    if nome_novo:
        existente = next((k for k in contratos_do_cliente(cliente)
                          if mesmo_nome(k.nome, nome_novo)), None)
        escolhido = existente or salvar_contrato(None, {'nome': nome_novo}, autor,
                                                 contratante=cliente)
        db.session.flush()
    elif contrato_id is not None:
        escolhido = db.session.get(Contrato, contrato_id)
        if escolhido is None or escolhido.contratante_id != cliente.id:
            raise CadastroInvalido('Escolha um contrato deste cliente.')
    else:
        atual = db.session.get(Contrato, local.contrato_id) if local.contrato_id else None
        escolhido = (atual if atual is not None and atual.contratante_id == cliente.id
                     else contrato_padrao(cliente, autor))
        db.session.flush()
    if not escolhido.is_active and escolhido.id != local.contrato_id:
        raise CadastroInvalido(f'O contrato "{escolhido.nome}" está desativado.')
    # A relação e a coluna juntas: quem lê ``local.contrato`` logo depois
    # (a tela, a trilha) já vê o contrato novo, antes do commit.
    local.contrato = escolhido
    local.contrato_id = escolhido.id
    return escolhido


def mover_operacao(local, contrato, autor):
    """Passa a operação para outro contrato do MESMO cliente."""
    antes = foto(local)
    acertar_contrato(local, contrato.id if contrato is not None else None, autor)
    if antes.get('contrato_id') != local.contrato_id:
        registrar('local', local, 'movido', antes, autor, client_id=local.id)
    return local


def vincular_local(local, dados, autor):
    """O cliente, o contrato e o estado da operação, vindos do formulário.

    Campos vazios ficam vazios: a operação antiga, sem cliente, continua
    valendo (e não tem contrato). Com cliente e sem contrato escolhido, vale
    o contrato único do cliente.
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
            raise CadastroInvalido('Escolha o estado da operação.')
        # Qualquer um dos 27 estados vale (teste de estresse): o escolhido
        # passa a "em uso" sozinho.
        definir_estado_ativo(e, True, autor)
    local.contratante_id = cid
    local.estado_id = eid
    acertar_contrato(local, _id(dados, 'contrato_id'), autor,
                     nome_novo=dados.get('contrato_novo'))
    if 'de_teste' in dados:
        local.de_teste = _sim(dados.get('de_teste'))
    if 'valor_cobertura' in dados:
        local.valor_cobertura = ler_valor_de_cobertura(dados.get('valor_cobertura'))


def ler_valor_de_cobertura(bruto):
    """O valor de referência de uma cobertura, como digitado: vazio é "sem
    referência"; zero não serve de estimativa."""
    rotulo = 'Valor de referência de uma cobertura'
    try:
        valor = dinheiro.ler_valor(bruto, rotulo)
    except dinheiro.ValorInvalido as erro:
        raise CadastroInvalido(str(erro))
    if valor is not None and not valor:
        raise CadastroInvalido(f'{rotulo}: informe um valor maior que zero, ou deixe vazio.')
    return valor


def salvar_valor_de_cobertura(local, dados, autor):
    antes = foto(local)
    local.valor_cobertura = ler_valor_de_cobertura(dados.get('valor_cobertura'))
    registrar_local(local, antes, autor)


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
        # O ambiente só aparece quando diz algo além do nome do ponto
        # ("Portaria" no ambiente "Portaria" não se escreve duas vezes).
        qual = juntar(outro.ambiente.nome if outro.ambiente is not None else None, outro.nome)
        raise CadastroInvalido(f'Esta operação já tem um ponto de entrada: "{qual}". '
                               'Desmarque-o antes.')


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
