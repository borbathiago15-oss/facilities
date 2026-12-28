"""Assistente "Nova operação": cliente → contrato e operação → estrutura → equipe.

Na tela, a hierarquia é Cliente › Contrato › Operação (27/12/2026): o
assistente cadastra o cliente (que já nasce com o contrato único), a operação
dentro de um contrato dele, a estrutura com os QR e a equipe. Os nomes
internos (``local``, ``Client``) continuam os herdados.

Decisões do dono (22/10/2026):

* O GERENTE cria cliente (e vira o gerente responsável por ele) e locais nos
  clientes dele. O COORDENADOR cria locais só nos clientes da carteira DELE
  (os clientes dos locais que ele vê — R6, 05/11/2026; antes eram todos os
  clientes do gerente acima). O administrador faz tudo.
* Convites seguem a hierarquia: o gerente convida coordenador, supervisor,
  encarregado/ASG, técnico e cliente; o coordenador convida supervisor,
  encarregado/ASG e técnico. Ninguém convida administrador nem diretoria
  (só o administrador, pela tela de pessoas, ou convidando a diretoria).
* O convite é um link de uso único, válido por 7 dias, sem senha
  temporária: a pessoa cria a própria senha. Só o hash do link fica no banco.
* Os locais do convite ficam dentro da carteira de quem convida; o superior
  é quem convida ou alguém da equipe dele, num nível acima do perfil.

As regras ficam aqui; as rotas só leem o formulário. O commit é de quem chama.
"""
import hashlib
import io
import json
import re
import secrets
from datetime import datetime, timedelta
from urllib.parse import quote

from facilities import tempo
from facilities.core import senhas
from facilities.extensions import db
from facilities.core.models import PERFIS, Client, Notification, User
from facilities.cadastros.models import CadastroEvento, Contratante, Convite, Empresa, Estado
from facilities.textos import plural
from facilities.cadastros.servico import (CadastroInvalido, acertar_contrato,
                                          conferir_centro_de_custo_do_local, registrar,
                                          registrar_local, salvar_contratante, foto)

PERFIS_QUE_MONTAM = ('master', 'gerente', 'pleno')

# Quem convida quem (D: hierarquia, 22/10/2026).
CONVIDA = {
    'master': ('visualizador', 'gerente', 'pleno', 'supervisor', 'encarregado', 'asg',
               'tecnico', 'cliente'),
    'gerente': ('pleno', 'supervisor', 'encarregado', 'asg', 'tecnico', 'cliente'),
    'pleno': ('supervisor', 'encarregado', 'asg', 'tecnico'),
}

DIAS_DO_CONVITE = 7
SENHA_MINIMA = 8
LOGO_MAX = 2 * 1024 * 1024
LOGO_LADO = 800


def _papel(user):
    return user._effective_role()


def pode_montar(user):
    return _papel(user) in PERFIS_QUE_MONTAM


def pode_criar_cliente(user):
    return _papel(user) in ('master', 'gerente')


def gerente_acima(user):
    """O gerente do coordenador: o primeiro gerente subindo a cadeia."""
    from facilities.core.hierarquia import cadeia_acima
    for p in cadeia_acima(user):
        if p.role == 'gerente' and p.is_active and not p.is_deleted:
            return p
    return None


def clientes_da_montagem(user):
    """Os clientes (contratantes ativos) em que a pessoa pode montar locais."""
    q = Contratante.query.filter(Contratante.is_active.is_(True))
    papel = _papel(user)
    if papel == 'master':
        pass
    elif papel == 'gerente':
        q = q.filter(Contratante.gerente_id == user.id)
    elif papel == 'pleno':
        # R6: só os clientes dos locais da carteira dele.
        from facilities.core.hierarquia import carteira
        ids = carteira(user)
        if ids is not None:
            dele = {cid for (cid,) in db.session.query(Client.contratante_id).filter(
                Client.id.in_(ids or [-1]), Client.contratante_id.isnot(None))}
            q = q.filter(Contratante.id.in_(dele or [-1]))
    else:
        return []
    return q.order_by(Contratante.nome).all()


def _cliente_permitido(user, cid):
    c = db.session.get(Contratante, cid) if cid else None
    if c is None or c.id not in {x.id for x in clientes_da_montagem(user)}:
        raise CadastroInvalido('Escolha um dos seus clientes.')
    return c


# ── Passo 1: o cliente ────────────────────────────────────────────────────

def criar_cliente(dados, autor):
    """Cliente novo. O gerente vira o gerente responsável."""
    if not pode_criar_cliente(autor):
        raise CadastroInvalido('Cliente novo é cadastrado pelo gerente ou pelo administrador.')
    dados = dict(dados)
    if _papel(autor) == 'gerente':
        dados['gerente_id'] = str(autor.id)
    if not dados.get('empresa_id'):
        ativas = Empresa.query.filter_by(is_active=True).all()
        if len(ativas) == 1:
            dados['empresa_id'] = str(ativas[0].id)
    if not Empresa.query.filter_by(is_active=True).count():
        raise CadastroInvalido('Ainda não há empresa do grupo cadastrada. Peça ao '
                               'administrador para cadastrar em Cadastros › Empresas.')
    return salvar_contratante(None, dados, autor)


def salvar_logo(contratante, arquivo, autor):
    """Recebe a logo (PNG, JPG ou WebP até 2 MB), reduz e guarda como PNG."""
    from PIL import Image
    from facilities.core.anexos import ANEXO_ASSINATURA, IMAGENS, imagem_aceitavel, storage
    if arquivo is None or not getattr(arquivo, 'filename', ''):
        return None
    ext = arquivo.filename.rsplit('.', 1)[-1].lower() if '.' in arquivo.filename else ''
    dados = arquivo.read(LOGO_MAX + 1)
    if ext not in IMAGENS:
        raise CadastroInvalido('A logo precisa ser uma imagem PNG, JPG ou WebP.')
    if len(dados) > LOGO_MAX:
        raise CadastroInvalido('A logo passa de 2 MB. Use uma imagem menor.')
    if not dados.startswith(ANEXO_ASSINATURA[ext]) or not imagem_aceitavel(dados, ext):
        raise CadastroInvalido('Não foi possível abrir esta imagem. Envie a logo em PNG ou JPG.')
    with Image.open(io.BytesIO(dados)) as im:
        im = im.convert('RGBA')
        im.thumbnail((LOGO_LADO, LOGO_LADO))
        saida = io.BytesIO()
        im.save(saida, format='PNG', optimize=True)
    antes = foto(contratante)
    antiga = contratante.logo_key
    chave = f'logos/cliente-{contratante.id}-{secrets.token_hex(6)}.png'
    # A nova é apagada se a gravação for desfeita; a antiga só sai DEPOIS do
    # commit — antes saía já, e uma gravação desfeita deixava o cadastro
    # apontando para um arquivo apagado (auditoria, Fase 4).
    from facilities.core import pos_commit
    from facilities.core.anexos import subir
    subir(chave, saida.getvalue(), 'image/png')
    contratante.logo_key = chave
    registrar('contratante', contratante, 'alterado', antes, autor)
    if antiga:
        destino = storage()

        def apagar_a_antiga():
            try:
                destino.delete(antiga)
            except Exception:   # a logo antiga que sobra no armazenamento não quebra nada
                pass
        pos_commit.depois_de_gravar(apagar_a_antiga)
    return chave


def logo_de(contratante):
    """Os bytes da logo (PNG) ou None."""
    from facilities.core.anexos import storage
    if contratante is None or not contratante.logo_key:
        return None
    try:
        return storage().load(contratante.logo_key)
    except Exception:
        return None


# ── Passo 2: o local ──────────────────────────────────────────────────────

def criar_local(contratante, dados, autor):
    if not pode_montar(autor):
        raise CadastroInvalido('A operação é cadastrada pela gestão.')
    _cliente_permitido(autor, contratante.id)
    nome = (dados.get('name') or '').strip()[:120]
    if not nome:
        raise CadastroInvalido('Informe o nome da operação.')
    repetido = Client.query.filter(db.func.lower(Client.name) == nome.lower(),
                                   Client.is_deleted.is_(False)).first()
    if repetido is not None:
        raise CadastroInvalido(f'Já existe uma operação chamada "{repetido.name}". Use um nome '
                               'que diferencie (ex.: a cidade ou o número do armazém).')
    eid = str(dados.get('estado_id') or '').strip()
    estado = db.session.get(Estado, int(eid)) if eid.isdigit() else None
    if estado is None:
        raise CadastroInvalido('Escolha o estado da operação.')
    usar_estado(estado, autor)
    centro_custo = (dados.get('cost_center') or '').strip()[:50] or None
    # Teste de estresse: o centro de custo repetido entrava sem aviso.
    conferir_centro_de_custo_do_local(centro_custo)
    local = Client(name=nome, is_active=True, contratante_id=contratante.id,
                   estado_id=estado.id, cost_center=centro_custo,
                   endereco=(dados.get('endereco') or '').strip()[:255] or None)
    if _papel(autor) in ('gerente', 'pleno'):
        local.responsible_user_id = autor.id
    db.session.add(local)
    # Cliente › Contrato › Operação: o contrato escolhido (ou um novo), ou o
    # contrato único do cliente.
    # (O id que não cabe na coluna é contrato que não existe: recusa com a
    # frase, não erro do banco — ``servico._id``.)
    from facilities.cadastros.servico import _id
    acertar_contrato(local, _id(dados, 'contrato_id'), autor,
                     nome_novo=dados.get('contrato_novo'))
    # Operação de teste (fora dos indicadores): só quando o formulário manda.
    if 'de_teste' in dados:
        from facilities.cadastros.servico import _sim
        local.de_teste = _sim(dados.get('de_teste'))
    db.session.flush()
    if _papel(autor) == 'pleno':
        # O coordenador passa a ver o local que montou (a carteira dele).
        autor.clients.append(local)
    registrar_local(local, None, autor, nova=True)
    # A passagem de turno do local novo não nasce bloqueada (teste de
    # estresse): ele já vem com o modelo padrão, que o gestor ajusta depois.
    from facilities.passagem.modelos_prontos import semear_padrao
    semear_padrao(local.id, criado_por=autor.id)
    return local


def estados_do_brasil():
    """Os 27 estados, em ordem de nome, para o cadastro do local (teste de
    estresse): antes só apareciam os que o administrador tinha ativado, e o
    gestor de um contrato num estado novo ficava sem como cadastrar o local.
    O estado escolhido passa a "em uso" sozinho (``usar_estado``)."""
    return Estado.query.order_by(Estado.nome).all()


estados_ativos = estados_do_brasil      # o nome antigo, para quem já importa


def usar_estado(estado, autor):
    """O estado escolhido num local entra em uso (fica marcado em Cadastros ›
    Estados), com o registro na trilha."""
    from facilities.cadastros.servico import definir_estado_ativo
    if estado is not None and not estado.is_active:
        definir_estado_ativo(estado, True, autor)
    return estado


def andamento(local):
    """O que já está pronto no local, para os passos do assistente.

    A conta de pessoas (teste de estresse 3) é cada PESSOA uma vez. Desde o
    teste 360-3 a conta nasce com o convite: a convidada que ainda não aceitou
    aparecia em ``equipe`` (a conta dela) E em ``convites`` (o convite aberto),
    e a tela somava as duas — "2 pessoa(s) · 1 convite(s) aberto(s)" para duas
    pessoas. Agora:

    * ``pessoas`` — todo mundo do local, cada um uma vez: quem tem conta
      ligada ao local (com o convite aceito ou ainda pendente), os contatos
      do cliente e o convite aberto de quem ainda não tem conta;
    * ``convites`` — DESSAS pessoas, quantas ainda não aceitaram o convite
      (a mesma pessoa convidada por dois gestores conta uma vez);
    * ``equipe`` e ``contatos`` — como sempre: as contas do local (com os
      contatos do cliente) e, delas, os contatos."""
    from facilities.cadastros.models import PontoInspecao
    from facilities.cadastros.servico import ponto_de_entrada
    pontos = PontoInspecao.query.filter_by(client_id=local.id, is_active=True).count()
    # Quem trabalha no local (local marcado) e o contato do cliente — o gestor
    # do portal ligado ao local. Teste de estresse 2: o contato aparecia na
    # lista da equipe e ficava fora da conta ("0 pessoa(s)" com uma pessoa
    # na lista).
    ligados = User.query.filter(User.clients.any(Client.id == local.id),
                                User.role != 'cliente',
                                User.is_active.is_(True), User.is_deleted.is_(False)).all()
    do_portal = contas_do_portal(local)
    na_lista = {u.id: u for u in ligados + do_portal}
    # Quem espera aceitar: a conta que ainda não criou a senha e, à parte, o
    # convite aberto de quem não está na lista (o convite sem conta, de antes
    # do teste 360-3, conta pelo e-mail). O convite aberto de uma pessoa da
    # lista não é outra pessoa.
    pendentes = {('conta', uid) for uid, u in na_lista.items() if u.convite_pendente}
    fora_da_lista = set()
    for c in convites_do_local(local):
        if c.situacao() != 'pendente' or c.usuario_id in na_lista:
            continue
        fora_da_lista.add(('conta', c.usuario_id) if c.usuario_id
                          else ('email', (c.email or '').strip().lower()))
    from facilities.equipes.servico import contar_pessoas
    from facilities.rotas.models import Rota
    # Só as rotas ATIVAS (a mesma conta de ``centros.resumo_do_centro``): a
    # desativada não é rota "da operação" para quem lê o número.
    rotas = Rota.query.filter_by(client_id=local.id, is_active=True).count()
    faltas = pendencias_da_implantacao(local)
    concluida = implantacao_concluida_em(local)
    return {'pontos': pontos, 'entrada': ponto_de_entrada(local.id) is not None,
            'rotas': rotas, 'equipe': len(ligados) + len(do_portal),
            'contatos': len(do_portal), 'convites': len(pendentes | fora_da_lista),
            'pessoas': len(na_lista) + len(fora_da_lista),
            # "Pessoas na equipe" pela FONTE ÚNICA (a mesma da tela de Equipes:
            # ``equipes.servico.contar_pessoas``). ``pessoas``, acima, são as
            # CONTAS e os convites do cadastro de acesso — outra coisa, que a
            # tela chama de "com acesso".
            'pessoas_na_equipe': contar_pessoas([local.id]).get(local.id, 0),
            # O que falta para a implantação poder ser concluída (lista vazia =
            # completa) e, se já foi concluída, quando.
            'pendencias': faltas,
            'implantacao': {'completa': not faltas,
                            'concluida_em': tempo.fmt(concluida) if concluida else None}}


# ── A implantação só conclui COMPLETA (teste de persona, 27/12/2026) ──────
#
# O assistente deixava "concluir" a operação sem gerente no cliente, sem
# nenhum gestor ligado a ela e sem ninguém escalado — e a operação entrava no
# dia a dia sem dono: aviso sem quem receber, rota sem quem fazer. A régua,
# uma só (``pendencias_da_implantacao``), para a TELA (que lista o que falta,
# com o caminho de cada item) e para o SERVIDOR (``concluir_implantacao``
# recusa com a mesma lista). Editar e continuar a montagem não é bloqueado:
# só concluir.
#
# Sem coluna nova: "concluída" é o evento ``implantada`` na trilha da
# operação; "completa" é sempre a conta de agora (se o gerente sair depois, a
# tela volta a dizer o que falta).
PERFIS_DE_GESTOR_DA_OPERACAO = ('gerente', 'pleno', 'supervisor')
ACAO_IMPLANTADA = 'implantada'


def gerente_do_cliente_da(local):
    """O gerente responsável pelo cliente da operação, se vale: perfil
    Gerente, ativo e não excluído. Senão ``None``."""
    cliente = local.contratante
    g = cliente.gerente if cliente is not None else None
    if g is None or g.role != 'gerente' or not g.is_active or g.is_deleted:
        return None
    return g


def gestores_da_operacao(local):
    """Os gestores (coordenador, supervisor ou gerente) ATIVOS LIGADOS à
    operação: os que têm a operação marcada para eles e o "gestor responsável"
    do cadastro dela. O gerente do cliente, sozinho, não basta — ele responde
    pelo cliente inteiro (é a pendência "gerente"); aqui é quem cuida DESTA
    operação. Só leitura."""
    return (User.query.filter(User.role.in_(PERFIS_DE_GESTOR_DA_OPERACAO),
                              User.is_active.is_(True), User.is_deleted.is_(False),
                              db.or_(User.clients.any(Client.id == local.id),
                                     User.id == local.responsible_user_id))
            .order_by(User.name, User.id).all())


def escalados_da_operacao(local, hoje=None):
    """Quem está escalado numa rota ATIVA da operação, pela escala em vigor
    (a mesma leitura da tela de Equipes): rota desativada, escala encerrada e
    pessoa inativa ou excluída não contam. Só leitura."""
    from facilities.rotas.models import Rota, RotaEscala
    hoje = hoje or tempo.hoje()
    escalas = (db.session.query(RotaEscala).join(Rota, Rota.id == RotaEscala.rota_id)
               .filter(Rota.client_id == local.id, Rota.is_active.is_(True),
                       RotaEscala.is_active.is_(True),
                       db.or_(RotaEscala.data_fim.is_(None), RotaEscala.data_fim >= hoje)).all())
    # ASG sem acesso próprio também está escalado: entra o cadastro dele.
    return [e.pessoa if e.pessoa is not None else e.funcionario for e in escalas
            if e.quem is not None and (e.pessoa is None or not e.pessoa.is_deleted)]


def pendencias_da_implantacao(local):
    """O QUE FALTA para a implantação da operação poder ser concluída →
    ``[{'chave', 'falta', 'acao'}]``, na ordem de resolver; lista vazia =
    completa. As três exigências (decisão do dono):

    * ``gerente`` — o cliente tem gerente responsável (ativo);
    * ``gestor`` — há ao menos um gestor ligado à operação
      (``gestores_da_operacao``);
    * ``escala`` — há alguém escalado numa rota ativa dela
      (``escalados_da_operacao``).

    É a ÚNICA régua: a tela mostra esta lista e ``concluir_implantacao``
    recusa com ela."""
    faltas = []
    cliente = local.contratante
    if cliente is None:
        faltas.append({'chave': 'gerente',
                       'falta': 'A operação não está ligada a um cliente, então não tem '
                                'gerente responsável.',
                       'acao': 'Ligue a operação a um cliente em Cadastros › Operações.'})
    elif gerente_do_cliente_da(local) is None:
        faltas.append({'chave': 'gerente',
                       'falta': f'O cliente {cliente.nome} está sem gerente responsável ativo.',
                       'acao': 'Escolha o gerente responsável em Cadastros › Clientes '
                               '(quem altera é o administrador).'})
    if not gestores_da_operacao(local):
        faltas.append({'chave': 'gestor',
                       'falta': 'Nenhum gestor (coordenador, supervisor ou gerente) está '
                                'ligado a esta operação.',
                       'acao': 'No passo "Equipe", convide um gestor ou inclua quem já tem '
                               'acesso, marcando esta operação.'})
    if not escalados_da_operacao(local):
        faltas.append({'chave': 'escala',
                       'falta': 'Ninguém está escalado numa rota ativa desta operação.',
                       'acao': 'Crie a rota e escale quem faz, nas rotas desta operação.'})
    return faltas


def recusa_da_implantacao(local, faltas):
    """A frase da recusa: a MESMA lista que a tela mostra."""
    itens = ' '.join(f'({n}) {f["falta"]} {f["acao"]}' for n, f in enumerate(faltas, start=1))
    quantos = 'falta 1 item' if len(faltas) == 1 else f'faltam {len(faltas)} itens'
    return (f'A implantação de {local.name} ainda não pode ser concluída: {quantos}. '
            f'{itens}')


def implantacao_concluida_em(local):
    """Quando a implantação foi concluída pela última vez (UTC), ou None."""
    ev = (CadastroEvento.query.filter_by(entidade='local', entidade_id=local.id,
                                         acao=ACAO_IMPLANTADA)
          .order_by(CadastroEvento.criado_em.desc(), CadastroEvento.id.desc()).first())
    return ev.criado_em if ev is not None else None


def concluir_implantacao(local, autor):
    """Conclui a implantação da operação — só COMPLETA. Com pendência,
    recusa com a lista (``recusa_da_implantacao``). Concluída, fica o evento
    na trilha da operação. O commit é de quem chama."""
    if not pode_montar(autor):
        raise CadastroInvalido('A implantação é concluída pela gestão.')
    faltas = pendencias_da_implantacao(local)
    if faltas:
        raise CadastroInvalido(recusa_da_implantacao(local, faltas))
    registrar('local', local, ACAO_IMPLANTADA, foto(local), autor, client_id=local.id)
    return local


def numeros_dos_pontos(local_id):
    """{ponto_id: número} na ordem em que os pontos foram cadastrados.

    Pontos nunca se apagam (só desativam) nem mudam de local, então o número
    de uma etiqueta impressa não muda: QR 001 é sempre o primeiro do local.
    """
    from facilities.cadastros.models import PontoInspecao
    ids = [pid for (pid,) in db.session.query(PontoInspecao.id)
           .filter(PontoInspecao.client_id == local_id).order_by(PontoInspecao.id)]
    return {pid: i for i, pid in enumerate(ids, start=1)}


# ── Passo 4: convites ─────────────────────────────────────────────────────

def perfis_que_convida(user):
    return CONVIDA.get(_papel(user), ())


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def superiores_para(autor):
    """Quem pode ser superior num convite deste autor: ele e a equipe dele."""
    from facilities.core.hierarquia import subordinados
    # O encarregado entra na lista: o ASG pode responder a ele (teste de
    # estresse). Para os outros perfis a conferência do nível o recusa.
    from facilities.core.hierarquia import PERFIS_QUE_LIDERAM
    q = User.query.filter(User.is_deleted.is_(False), User.is_active.is_(True),
                          User.role.in_(PERFIS_QUE_LIDERAM))
    if _papel(autor) != 'master':
        ids = {autor.id} | subordinados(autor.id)
        q = q.filter(User.id.in_(ids))
    return q.order_by(User.name).all()


def _locais_permitidos(autor):
    from facilities.core.hierarquia import carteira
    ids = carteira(autor)
    q = Client.query.filter(Client.is_active.is_(True), Client.is_deleted.is_(False))
    if ids is not None:
        q = q.filter(Client.id.in_(ids or [-1]))
    return q.order_by(Client.name).all()


# ── O cadastro de equipe é do CLIENTE do local (teste de estresse) ────────
# A tela de equipe de um local oferecia as pessoas e os locais da carteira
# INTEIRA de quem convida: no local da PepsiCo apareciam os supervisores e
# os armazéns do Novo Atacarejo. Agora as listas são as do cliente do local,
# pela mesma régua de "quem faz" da rota (``rotas.servico.pessoas_escalaveis``
# → ``hierarquia.quem_ve_o_local``): quem cuida de algum local do cliente.
# Os locais dos outros clientes continuam ao alcance (a pessoa que atende
# dois clientes existe), mas separados, por cliente, e só para quem pedir.
# O que o envio ACEITA não mudou: continua sendo a carteira de quem convida.

def _locais_do_mesmo_cliente(local):
    """Os ids dos locais (não excluídos) do cliente de ``local``; sem cliente
    ligado, só ele."""
    if local.contratante_id is None:
        return {local.id}
    return {cid for (cid,) in db.session.query(Client.id).filter(
        Client.contratante_id == local.contratante_id, Client.is_deleted.is_(False))} | {local.id}


def locais_do_cliente(autor, local):
    """Os locais que o cadastro de equipe de ``local`` oferece para marcar:
    os do mesmo cliente, dentro da carteira de quem convida."""
    do_cliente = _locais_do_mesmo_cliente(local)
    return [c for c in _locais_permitidos(autor) if c.id in do_cliente]


def locais_de_outros_clientes(autor, local):
    """Os locais da carteira de quem convida que são de OUTRO cliente, por
    cliente: ``[(nome do cliente, [locais])]`` — para quem atende mais de um."""
    do_cliente = _locais_do_mesmo_cliente(local)
    grupos = {}
    for c in _locais_permitidos(autor):
        if c.id in do_cliente:
            continue
        nome = c.contratante.nome if c.contratante is not None else 'Sem cliente ligado'
        grupos.setdefault(nome, []).append(c)
    return sorted(grupos.items(), key=lambda par: (par[0] == 'Sem cliente ligado', par[0].lower()))


def superiores_do_local(autor, local):
    """Quem pode ser o "Responde a" de um convite DESTE local: da equipe de
    quem convida (``superiores_para``), só quem cuida do cliente do local —
    tem algum local dele na carteira — e o próprio autor."""
    from facilities.core.hierarquia import quem_ve_os_locais
    do_cliente = quem_ve_os_locais(_locais_do_mesmo_cliente(local)) | {autor.id}
    return [u for u in superiores_para(autor) if u.id in do_cliente]


def _email_valido(email):
    return bool(re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email or ''))


def _telefone(bruto):
    digitos = re.sub(r'\D', '', bruto or '')
    if not digitos:
        return None
    if len(digitos) in (10, 11):
        digitos = '55' + digitos
    if not 12 <= len(digitos) <= 13:
        raise CadastroInvalido('Celular com DDD, só números (ex.: 71 99999-0000).')
    return digitos


def criar_convite(autor, dados, agora=None):
    """Valida e grava o convite. Devolve ``(convite, token)``; o token só existe aqui."""
    agora = agora or datetime.utcnow()
    role = (dados.get('role') or '').strip()
    if role not in perfis_que_convida(autor):
        raise CadastroInvalido('Você não pode convidar alguém com este perfil.')
    nome = (dados.get('nome') or '').strip()[:100]
    email = (dados.get('email') or '').strip().lower()[:150]
    if not nome:
        raise CadastroInvalido('Informe o nome da pessoa.')
    if not _email_valido(email):
        raise CadastroInvalido('Informe um e-mail válido: é com ele que a pessoa vai entrar.')
    # A conta de um convite ainda não aceito (teste 360-3) não é "quem já tem
    # acesso": o convite novo fica com ela.
    conta = User.por_email(email)
    if conta is not None and (conta.is_deleted or not conta.convite_pendente):
        raise CadastroInvalido('Já existe uma pessoa com este e-mail no sistema. Se ela precisa '
                               'desta operação, use "Incluir quem já tem acesso", logo abaixo '
                               '(ou peça ao administrador, em Pessoas).')
    telefone = _telefone(dados.get('telefone'))

    permitidos = {c.id for c in _locais_permitidos(autor)}
    getlist = getattr(dados, 'getlist', None)
    brutos = getlist('locais') if getlist else (dados.get('locais') or [])
    locais = sorted({int(x) for x in brutos if str(x).isdigit()})
    if any(cid not in permitidos for cid in locais):
        raise CadastroInvalido('Uma das operações escolhidas não está entre as suas.')

    cliente_id = None
    superior_id = None
    if role == 'cliente':
        bruto = str(dados.get('cliente_id') or '').strip()
        cliente = _cliente_permitido(autor, int(bruto) if bruto.isdigit() else None)
        cliente_id = cliente.id
        # O gestor do portal fica LIGADO aos locais marcados no convite — os
        # do cliente dele (teste de estresse 2: o convite jogava os locais
        # fora, e a pessoa não era de local nenhum: fora da equipe, da conta e
        # da equipe do supervisor). O vínculo diz de quais locais ela é o
        # contato; o que ela VÊ no portal não muda (todos os locais ativos do
        # cliente, ``portal.servico.locais_do_cliente``). Sem local marcado, é
        # o contato de todos os locais do cliente.
        do_cliente = {cid for (cid,) in db.session.query(Client.id).filter(
            Client.contratante_id == cliente.id, Client.is_deleted.is_(False))}
        locais = [cid for cid in locais if cid in do_cliente]
    elif role == 'visualizador':
        locais = []
    else:
        # O gerente vê os locais pelos clientes dele: local no convite é opcional.
        if not locais and role != 'gerente':
            raise CadastroInvalido('Escolha ao menos uma operação para a pessoa.')
        # Teste de estresse 4: o superior é conferido PELO PERFIL, pela mesma
        # tabela de Pessoas e acessos (``hierarquia.SUPERIORES_POR_PERFIL``).
        from facilities.core.hierarquia import perfis_de_superior, recusa_do_superior
        bruto = str(dados.get('superior_id') or '').strip()
        superior_id = int(bruto) if bruto.isdigit() else None
        if superior_id is None and _papel(autor) in (perfis_de_superior(role) or ()):
            superior_id = autor.id
        if superior_id is not None:
            from facilities.core.hierarquia import subordinados
            sup = db.session.get(User, superior_id)
            # Primeiro, se a pessoa é de quem convida (ele ou a equipe dele):
            # de quem está fora, a recusa não diz nem o nome nem o perfil.
            da_equipe = (sup is not None and sup.is_active and not sup.is_deleted
                         and (_papel(autor) == 'master' or sup.id == autor.id
                              or sup.id in subordinados(autor.id)))
            if not da_equipe:
                raise CadastroInvalido('Escolha como superior você ou alguém da sua equipe.')
            # Depois, o perfil: a frase diz a quem este perfil responde.
            recusa = recusa_do_superior(role, sup.role, sup.name)
            if recusa:
                raise CadastroInvalido(recusa)

    # Um convite aberto por e-mail e por quem convida: o novo substitui o
    # anterior (o convite de outra pessoa da gestão continua valendo).
    for velho in Convite.query.filter(Convite.email == email,
                                      Convite.criado_por_id == autor.id,
                                      Convite.aceito_em.is_(None),
                                      Convite.cancelado_em.is_(None)):
        velho.cancelado_em = agora
    token = secrets.token_urlsafe(32)
    convite = Convite(token_hash=_hash(token), nome=nome, email=email, telefone=telefone,
                      role=role, superior_id=superior_id, cliente_id=cliente_id,
                      locais_json=json.dumps(locais), criado_por_id=autor.id,
                      criado_em=agora, expira_em=agora + timedelta(days=DIAS_DO_CONVITE))
    db.session.add(convite)
    db.session.flush()
    convite.usuario_id = _conta_do_convite(convite, conta).id
    return convite, token


def _conta_do_convite(c, conta=None):
    """A conta da pessoa nasce COM o convite (teste 360-3), no perfil, com o
    superior e os locais dele — e sem senha (``User.SENHA_DE_CONVITE``):
    ninguém entra por ela até o convite ser aceito.

    É o que deixa a equipe convidada trabalhar antes de aceitar: a pessoa já
    pode ser o "Responde a" de outro convite, a responsável de um local, de
    um chamado ou de uma rota, recebe os avisos no sino e o administrador vê
    o sistema como ela pelo "Ver como". Antes o convite pendente não era
    ninguém: quem montava o contrato tinha de esperar cada um aceitar.

    ``conta``: a conta pendente que o e-mail já tem (convite refeito) — passa
    a valer o convite novo."""
    from facilities.core.hierarquia import recusa_do_superior
    locais = [loc for loc in locais_do_convite(c) if loc.is_active and not loc.is_deleted]
    sup = c.superior if c.superior and c.superior.is_active else None
    # Teste de estresse 4: o superior do convite é conferido DE NOVO quando a
    # conta nasce (no convite, no link novo e no aceite): quem mudou de perfil
    # (ou foi excluído) depois do convite não vira superior de quem não pode.
    # A conta nasce sem superior, e a gestão escolhe outro em Pessoas.
    if sup is not None and (sup.is_deleted or recusa_do_superior(c.role, sup.role)):
        sup = None
    if conta is None:
        conta = User(email=c.email, password_hash=User.SENHA_DE_CONVITE,
                     must_change_password=False, permissions_json='[]')
        db.session.add(conta)
    conta.name, conta.role, conta.is_active = c.nome, c.role, True
    conta.superior_id = sup.id if sup else None
    conta.cliente_id = c.cliente_id
    conta.all_clients = c.role == 'visualizador'
    conta.clients = locais
    db.session.flush()
    return conta


def _conta_pendente(convite):
    """A conta do convite, enquanto ainda é só do convite (sem senha)."""
    conta = convite.usuario if convite.usuario_id else None
    return conta if conta is not None and conta.convite_pendente and not conta.is_deleted \
        else None


def locais_do_convite(convite):
    ids = json.loads(convite.locais_json or '[]')
    if not ids:
        return []
    return Client.query.filter(Client.id.in_(ids)).order_by(Client.name).all()


def convites_do_local(local):
    """Convites que incluem o local (o JSON é filtrado em Python: são poucos)."""
    marca = str(local.id)
    lista = (Convite.query.filter(Convite.locais_json.contains(marca))
             .order_by(Convite.criado_em.desc()).all())
    return [c for c in lista if local.id in json.loads(c.locais_json or '[]')]


def convites_visiveis(autor):
    """O administrador vê todos; os outros, os que criaram."""
    q = Convite.query
    if _papel(autor) != 'master':
        q = q.filter(Convite.criado_por_id == autor.id)
    return q.order_by(Convite.criado_em.desc()).limit(200).all()


def cancelar(convite, autor, agora=None):
    if _papel(autor) != 'master' and convite.criado_por_id != autor.id:
        raise CadastroInvalido('Só quem convidou pode cancelar este convite.')
    if convite.situacao(agora) != 'pendente':
        raise CadastroInvalido('Este convite já não está aberto.')
    convite.cancelado_em = agora or datetime.utcnow()
    # A conta que nasceu com o convite sai de uso junto (fica desativada, com
    # o que já foi ligado a ela), a não ser que outro convite aberto seja dela.
    conta = _conta_pendente(convite)
    if conta is not None and not Convite.query.filter(
            Convite.usuario_id == conta.id, Convite.id != convite.id,
            Convite.aceito_em.is_(None), Convite.cancelado_em.is_(None)).count():
        conta.is_active = False


def renovar(convite, autor, agora=None):
    """Link novo para o mesmo convite (o anterior deixa de valer)."""
    agora = agora or datetime.utcnow()
    if _papel(autor) != 'master' and convite.criado_por_id != autor.id:
        raise CadastroInvalido('Só quem convidou pode gerar um link novo.')
    if convite.aceito_em:
        raise CadastroInvalido('Este convite já foi aceito.')
    token = secrets.token_urlsafe(32)
    convite.token_hash = _hash(token)
    convite.cancelado_em = None
    convite.expira_em = agora + timedelta(days=DIAS_DO_CONVITE)
    # O convite volta a valer: a conta dele também (e o convite de antes do
    # teste 360-3, que não tinha conta, ganha a dele).
    conta = _conta_pendente(convite)
    if conta is not None:
        conta.is_active = True
    elif convite.usuario_id is None and User.por_email(convite.email) is None:
        convite.usuario_id = _conta_do_convite(convite).id
    return token


def convite_pelo_token(token, agora=None):
    """O convite aberto deste link, ou None (vencido, usado ou inventado)."""
    if not token or len(token) > 100:
        return None
    c = Convite.query.filter_by(token_hash=_hash(token)).first()
    if c is None or c.situacao(agora) != 'pendente':
        return None
    autor = c.criado_por
    if autor is None or not autor.is_active or autor.is_deleted:
        return None
    return c


def aceitar(token, senha, confirma, agora=None):
    """Cria a conta do convite. Devolve o ``User``."""
    agora = agora or datetime.utcnow()
    c = convite_pelo_token(token, agora)
    if c is None:
        raise CadastroInvalido('Este convite não vale mais. Peça um link novo a quem convidou.')
    if len(senha or '') < SENHA_MINIMA:
        raise CadastroInvalido(f'A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.')
    if senha != confirma:
        raise CadastroInvalido('A confirmação não é igual à senha.')
    if senha.lower() in (c.email.lower(), c.email.split('@')[0].lower()):
        raise CadastroInvalido('Use uma senha diferente do seu e-mail.')
    if senhas.problema(senha, c.email):
        raise CadastroInvalido(senhas.problema(senha, c.email))
    # A conta já existe desde o convite (teste 360-3), sem senha: aceitar é
    # criar a senha dela. O que a gestão ligou a ela nesse meio tempo (locais,
    # superior, responsável por algo) fica como está. Conta com senha, ou de
    # outra origem, é "já existe": não se toma uma conta pelo link do convite.
    u = User.por_email(c.email)
    if u is not None and (u.is_deleted or not u.convite_pendente):
        raise CadastroInvalido('Já existe uma conta com este e-mail. Entre pela tela de login.')
    if u is not None and c.usuario_id == u.id and not u.is_active:
        raise CadastroInvalido('Este convite não vale mais. Peça um link novo a quem convidou.')
    if u is None or c.usuario_id != u.id:
        # Convite de antes do teste 360-3 (sem conta), ou o de outro gestor
        # para o mesmo e-mail: vale o que ESTE convite diz.
        u = _conta_do_convite(c, u)
    u.set_password(senha)
    db.session.flush()
    c.aceito_em = agora
    c.usuario_id = u.id
    _avisar_do_aceite(c, agora)
    return u


LINK_DOS_CONVITES = '/convites'


def _avisar_do_aceite(c, agora):
    """O aviso no sino de quem convidou. Teste de estresse 2: convidar a
    equipe inteira enchia o sino com um aviso por pessoa. Enquanto o aviso de
    aceite ainda não foi lido, o próximo aceite ENTRA NELE ("3 pessoas
    aceitaram o convite", com os nomes); lido, o seguinte começa outro."""
    linha = f'{c.nome} criou a conta como {PERFIS.get(c.role, c.role)}.'
    aberto = (Notification.query
              .filter_by(user_id=c.criado_por_id, notification_type='convite',
                         link=LINK_DOS_CONVITES, status='unread')
              .order_by(Notification.id.desc()).first())
    if aberto is None:
        db.session.add(Notification(
            user_id=c.criado_por_id, notification_type='convite',
            title=f'{c.nome} aceitou o convite'[:150], message=linha, link=LINK_DOS_CONVITES))
        return
    linhas = [x for x in (aberto.message or '').split('\n') if x.strip()] + [linha]
    aberto.title = f'{len(linhas)} pessoas aceitaram o convite'
    aberto.message = '\n'.join(linhas)
    aberto.created_at = agora          # sobe no sino: há novidade nele


# ── "Configurar a passagem": a gestão autoriza o encarregado (R10) ─────────
#
# Decisão do dono (05/11/2026): configurar o modelo da passagem de turno é da
# gestão; o encarregado só configura se a gestão dele autorizar, pessoa a
# pessoa. O gerente e o coordenador concedem e retiram a autorização dos
# encarregados da carteira deles (o administrador continua podendo, em
# "Pessoas e acessos"). Grava a MESMA permissão fina (``diario_config``).

PERMISSAO_PASSAGEM = 'diario_config'


def _dentro_da_carteira(autor, pessoa):
    from facilities.core.hierarquia import carteira
    da_pessoa = carteira(pessoa)
    if not da_pessoa:
        return False          # sem local nenhum (ou com "todos"): não é da equipe de ninguém
    do_autor = carteira(autor)
    return do_autor is None or da_pessoa <= do_autor


# O ASG era o mesmo perfil do encarregado ("Encarregado / ASG"): continua
# podendo ser autorizado (a separação dos perfis não tira nada de ninguém).
PERFIS_AUTORIZAVEIS_NA_PASSAGEM = ('encarregado', 'asg')


def pode_autorizar_passagem(autor, pessoa):
    """A gestão autoriza o encarregado ativo cujos locais estão TODOS na
    carteira dela (quem também atende o local de outro coordenador fica com
    a gestão de cima ou com o administrador)."""
    return (pode_montar(autor) and pessoa is not None
            and pessoa.role in PERFIS_AUTORIZAVEIS_NA_PASSAGEM
            and pessoa.is_active and not pessoa.is_deleted
            and _dentro_da_carteira(autor, pessoa))


def encarregados_autorizaveis(autor):
    """Os encarregados que este gestor pode autorizar, em ordem de nome."""
    if not pode_montar(autor):
        return []
    pessoas = (User.query.filter(User.role.in_(PERFIS_AUTORIZAVEIS_NA_PASSAGEM),
                                 User.is_active.is_(True),
                                 User.is_deleted.is_(False)).order_by(User.name).all())
    return [p for p in pessoas if pode_autorizar_passagem(autor, p)]


def autorizar_passagem(autor, pessoa, autorizar):
    """Concede (``autorizar=True``) ou retira a permissão. → a frase da tela."""
    if not pode_autorizar_passagem(autor, pessoa):
        raise CadastroInvalido('Você só autoriza encarregados ativos das suas operações.')
    atuais = [p for p in pessoa.permissions if p != PERMISSAO_PASSAGEM]
    if autorizar:
        atuais.append(PERMISSAO_PASSAGEM)
    ja = (PERMISSAO_PASSAGEM in pessoa.permissions) == bool(autorizar)
    pessoa.permissions_json = json.dumps(atuais)
    if ja:
        return (f'{pessoa.name} já podia configurar a passagem.' if autorizar
                else f'{pessoa.name} já não configurava a passagem.')
    db.session.add(Notification(
        user_id=pessoa.id, notification_type='permissao',
        title=('Você pode configurar a passagem de turno' if autorizar
               else 'Você não configura mais a passagem de turno'),
        message=(f'{autor.name} {"autorizou" if autorizar else "retirou a autorização de"} '
                 f'configurar o modelo da passagem (perguntas, turnos, áreas e tipos de '
                 f'ocorrência) das suas operações.'),
        link='/passagem-de-turno/turno'))
    return (f'{pessoa.name} agora pode configurar a passagem de turno das operações '
            'em que trabalha.'
            if autorizar else f'{pessoa.name} não configura mais a passagem de turno.')


# ── Os locais de quem já tem acesso (teste 360, 26/12/2026) ───────────────
#
# O convite já nasce com um ou vários locais; faltava a gestão conseguir
# MUDAR esses locais depois (só o administrador mudava, na tela de pessoas) e
# incluir no local quem já tinha acesso ao sistema (o convite recusava o
# e-mail repetido e mandava procurar o administrador).
#
# A régua é a do convite: a gestão mexe em quem ela poderia convidar (o
# gerente: coordenador, supervisor, encarregado/ASG e técnico; o coordenador:
# supervisor, encarregado/ASG e técnico) e só nos locais da carteira dela.
# Local que a pessoa tem fora da carteira de quem altera fica como está.

PERFIS_SEM_LOCAL = ('cliente', 'visualizador')   # não veem por local marcado


ROTULO_DO_CONTATO = 'Contato do cliente'


def contas_do_portal(local):
    """Os CONTATOS DO CLIENTE deste local: quem entra no portal do cliente (o
    gestor do contrato do lado do cliente) e está ligado ao local.

    O vínculo (teste de estresse 2): a conta com locais marcados é o contato
    DESSES locais; a conta sem local marcado — as de antes do vínculo, ou a
    que cuida do cliente inteiro — é o contato de todos os locais do cliente.
    É só "de quem é o contato": o portal continua mostrando à conta todos os
    locais ativos do cliente."""
    return contatos_dos_locais([local]).get(local.id, [])


def contatos_dos_locais(locais):
    """``{local_id: [contas do portal que são o contato do local]}``, em
    ordem de nome — a mesma régua de ``contas_do_portal``, para vários locais
    numa consulta (a "Equipe de hoje" do supervisor)."""
    locais = [c for c in locais if c.contratante_id is not None]
    if not locais:
        return {}
    contas = (User.query.filter(User.role == 'cliente',
                                User.cliente_id.in_({c.contratante_id for c in locais}),
                                User.is_active.is_(True), User.is_deleted.is_(False))
              .order_by(User.name).all())
    saida = {}
    for u in contas:
        marcados = {c.id for c in u.clients if not c.is_deleted}
        for loc in locais:
            if loc.contratante_id == u.cliente_id and (not marcados or loc.id in marcados):
                saida.setdefault(loc.id, []).append(u)
    return saida


def locais_do_contato(conta):
    """Os locais (não excluídos, do cliente dela) de que a conta do portal é
    o contato; lista vazia = todos os locais do cliente."""
    return sorted((c for c in conta.clients
                   if not c.is_deleted and c.contratante_id == conta.cliente_id),
                  key=lambda c: c.name)


def pode_alterar_locais(autor, pessoa):
    """``autor`` pode mudar os locais marcados de ``pessoa``?"""
    return (pode_montar(autor) and pessoa is not None and pessoa.id != autor.id
            and pessoa.is_active and not pessoa.is_deleted
            and pessoa.role in perfis_que_convida(autor)
            and pessoa.role not in PERFIS_SEM_LOCAL)


def _avisar_locais(autor, pessoa):
    nomes = ', '.join(sorted(c.name for c in pessoa.clients)) or 'nenhuma operação'
    db.session.add(Notification(
        user_id=pessoa.id, notification_type='permissao',
        title='As suas operações mudaram',
        message=(f'{autor.name} alterou as operações que você vê e das quais recebe aviso: '
                 f'{nomes}.'),
        link='/'))


def alterar_locais(autor, pessoa, ids):
    """Troca os locais marcados de ``pessoa`` DENTRO da carteira de ``autor``:
    os ``ids`` escolhidos ficam, os outros locais do autor saem, e os que a
    pessoa tem fora da carteira dele não mudam. → a frase da tela."""
    if not pode_alterar_locais(autor, pessoa):
        raise CadastroInvalido('Você só altera as operações de quem você pode convidar: '
                               + (', '.join(PERFIS[p] for p in perfis_que_convida(autor)
                                            if p not in PERFIS_SEM_LOCAL) or 'ninguém') + '.')
    permitidos = {c.id: c for c in _locais_permitidos(autor)}
    escolhidos = sorted({int(x) for x in ids if str(x).isdigit()})
    if any(cid not in permitidos for cid in escolhidos):
        raise CadastroInvalido('Uma das operações escolhidas não está entre as suas.')
    de_fora = [c for c in pessoa.clients if c.id not in permitidos]
    novos = de_fora + [permitidos[cid] for cid in escolhidos]
    # A mesma exigência do convite: quem trabalha por local marcado fica com
    # ao menos um (o gerente vê pelos clientes dele; o "todos os locais"
    # também não depende da marca).
    if not novos and pessoa.role != 'gerente' and not pessoa.all_clients:
        raise CadastroInvalido(f'{pessoa.name} precisa ficar com ao menos uma operação. Para '
                               'tirar o acesso de quem saiu, peça ao administrador para '
                               'desativar a pessoa.')
    antes = {c.id for c in pessoa.clients}
    if antes == {c.id for c in novos}:
        return f'As operações de {pessoa.name} já eram estas.'
    pessoa.clients = novos
    _avisar_locais(autor, pessoa)
    nomes = ', '.join(sorted(c.name for c in novos)) or 'nenhuma operação'
    return f'Operações de {pessoa.name} atualizadas: {nomes}.'


def incluir_no_local(autor, email, local):
    """Inclui em ``local`` quem JÁ tem acesso ao sistema, pelo e-mail (sem
    convite novo: a pessoa continua com a senha dela). → a frase da tela."""
    email = (email or '').strip().lower()[:150]
    if not _email_valido(email):
        raise CadastroInvalido('Informe o e-mail com que a pessoa entra no sistema.')
    if local.id not in {c.id for c in _locais_permitidos(autor)}:
        raise CadastroInvalido('Esta operação não está entre as suas.')
    pessoa = User.por_email(email)
    if pessoa is None or pessoa.is_deleted:
        raise CadastroInvalido('Não há ninguém com este e-mail no sistema. Para quem ainda não '
                               'tem acesso, use "Convidar uma pessoa".')
    if not pessoa.is_active:
        raise CadastroInvalido(f'{pessoa.name} está com o acesso desativado. Peça ao '
                               'administrador para reativar.')
    if not pode_alterar_locais(autor, pessoa):
        raise CadastroInvalido(f'{pessoa.name} é {PERFIS.get(pessoa.role, pessoa.role)}: as '
                               'operações deste perfil são alteradas pelo administrador, em '
                               'Pessoas.')
    if local in pessoa.clients:
        return f'{pessoa.name} já tinha esta operação.'
    pessoa.clients = list(pessoa.clients) + [local]
    _avisar_locais(autor, pessoa)
    return (f'{pessoa.name} agora também vê {local.name} e recebe os avisos desta operação. '
            'Não precisa de convite: ela continua entrando com a senha dela.')


# ── Texto do convite (WhatsApp e e-mail) ──────────────────────────────────

def texto_do_convite(convite, link):
    locais = ', '.join(loc.name for loc in locais_do_convite(convite))
    if convite.role == 'cliente' and convite.cliente:
        # O contato do cliente entra no portal do CLIENTE (vê todos os locais
        # dele); os locais marcados dizem só de quais ele é o contato.
        onde = f' do cliente {convite.cliente.nome}' + (f' (contato de {locais})' if locais else '')
    else:
        locais = locais or (convite.cliente.nome if convite.cliente else '')
        onde = f' em {locais}' if locais else ''
    # Pelo primeiro nome, como se fala (teste de estresse 2).
    ola = f'Olá, {tempo.primeiro_nome(convite.nome)}!' if (convite.nome or '').strip() else 'Olá!'
    return (f'{ola} {convite.criado_por.name} convidou você para o Trino '
            f'Facilities como {PERFIS.get(convite.role, convite.role)}{onde}.\n\n'
            f'Abra o link para criar a sua senha (vale {DIAS_DO_CONVITE} dias e só funciona '
            f'uma vez):\n{link}\n\nDepois, entre com o e-mail {convite.email}.')


def link_whatsapp(convite, link):
    destino = convite.telefone or ''
    return f'https://wa.me/{destino}?text={quote(texto_do_convite(convite, link))}'


def link_email(convite, link):
    assunto = 'Seu acesso ao Trino Facilities'
    return (f'mailto:{convite.email}?subject={quote(assunto)}'
            f'&body={quote(texto_do_convite(convite, link))}')
