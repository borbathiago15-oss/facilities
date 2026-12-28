"""Celular compartilhado do armazém (regra do dono, 28/12/2026).

O aparelho fica com o armazém e passa do turno 1 para o turno 2. Quem assume
escolhe o próprio nome entre as pessoas da operação e a rota/turno, sem sair
do aplicativo. A escolha vira uma linha de ``TurnoAssumido`` (quem, quando,
qual rota) e o que for registrado depois aponta para ela: a chegada, o
checklist com as fotos, a presença, o chamado. O que já foi registrado não
muda.

A conta aberta no aparelho continua sendo quem autoriza: escolher o nome só
diz a QUEM o registro é atribuído, nunca dá permissão a mais.

Sem sinal, a troca acontece no aparelho e o envio guardado leva o turno
assumido do momento da ação (``operador``); o servidor confere do mesmo jeito
e cria a linha quando o envio sobe, sem repetir.

O commit é sempre de quem chama.
"""
import json
from datetime import datetime, timedelta, timezone

from facilities import tempo
from facilities.extensions import db
from facilities.core.models import Client
from facilities.rotas.models import Rota, TurnoAssumido

MARCA = 'operador'                    # o ``motivo`` que o aplicativo lê na recusa
MAIOR_ID = 2 ** 31 - 1
# A hora da troca é a do aparelho: vale a de até 3 dias atrás (a fila sem
# sinal); fora disso, a hora em que chegou.
TROCA_MAIS_ANTIGA = timedelta(days=3)
FOLGA_DO_RELOGIO = timedelta(minutes=10)


def _regra(mensagem, codigo=400):
    from facilities.rotas.servico import RegraDaRota
    return RegraDaRota(mensagem, codigo, codigo_app=MARCA)


def _id(bruto):
    """O id que veio da tela, ou None: nem texto qualquer, nem número que não
    cabe na coluna."""
    texto = str(bruto if bruto is not None else '').strip()
    if not texto.isdigit() or len(texto) > 10:
        return None
    n = int(texto)
    return n if 0 < n <= MAIOR_ID else None


def _operacao(conta, client_id):
    """A operação, se é da carteira da conta aberta no aparelho e o perfil
    dela registra no posto — as mesmas portas do checklist."""
    from facilities.core.acesso import allowed_client_ids_or_none
    from facilities.rotas.servico import PERFIS_QUE_EXECUTAM
    if not conta.can_access('diario_operacional') \
            or conta._effective_role() not in PERFIS_QUE_EXECUTAM:
        raise _regra('Seu perfil não registra no posto.', 403)
    permitidos = allowed_client_ids_or_none(conta)
    if client_id is None or (permitidos is not None and client_id not in permitidos):
        raise _regra('Esta operação não está entre as suas.', 403)
    local = db.session.get(Client, client_id)
    if local is None or local.is_deleted:
        raise _regra('Operação não encontrada.', 404)
    return local


def rotas_da_operacao(client_id):
    """As rotas/turnos que dá para assumir: as ativas da operação."""
    return (Rota.query.filter_by(client_id=client_id, is_active=True)
            .order_by(Rota.hora_inicio, Rota.nome, Rota.id).all())


def _instante(bruto, agora):
    """A hora da troca mandada pelo aparelho (ISO), em UTC sem fuso."""
    if isinstance(bruto, str) and 0 < len(bruto) <= 40:
        try:
            quando = datetime.fromisoformat(bruto.strip().replace('Z', '+00:00'))
            if quando.tzinfo is not None:
                quando = quando.astimezone(timezone.utc).replace(tzinfo=None)
            if agora - TROCA_MAIS_ANTIGA <= quando <= agora + FOLGA_DO_RELOGIO:
                return quando.replace(microsecond=0)
        except (ValueError, OverflowError):
            pass
    return agora.replace(microsecond=0)


def assumir(conta, dados, agora_utc=None):
    """Alguém assumiu o aparelho. ``dados``: ``local`` (operação), ``chave``
    (a pessoa, de ``pessoas_do_local``), ``rota_id``, ``anterior`` (o turno
    assumido que este aparelho tinha, que se encerra) e ``em`` (a hora da
    troca no aparelho). Repetir o mesmo pedido devolve a mesma linha."""
    from facilities.rotas.servico import pessoas_do_local
    agora_utc = agora_utc or datetime.utcnow()
    if not isinstance(dados, dict):
        raise _regra('Escolha o seu nome e a rota.')
    local = _operacao(conta, _id(dados.get('local')))
    chave = str(dados.get('chave') or '')
    pessoa = next((p for p in pessoas_do_local(local.id) if p.chave == chave), None)
    if pessoa is None:
        raise _regra('Escolha um nome da lista desta operação. Se o seu não aparece, peça ao '
                     'encarregado para cadastrar você na equipe.', 409)
    rotas = rotas_da_operacao(local.id)
    rota = None
    bruto = dados.get('rota_id')
    if bruto not in (None, ''):
        rota = next((r for r in rotas if r.id == _id(bruto)), None)
        if rota is None:
            raise _regra('Esta rota não está mais ativa nesta operação. Escolha outra.', 409)
    elif rotas:
        raise _regra('Escolha a rota e o turno.')
    funcionario_id = pessoa.funcionario_id
    pessoa_id = None if funcionario_id else pessoa.user_id
    quem = dict(user_id=conta.id, client_id=local.id, funcionario_id=funcionario_id,
                pessoa_id=pessoa_id, rota_id=rota.id if rota else None)
    anterior_id = _id(dados.get('anterior'))
    anterior = db.session.get(TurnoAssumido, anterior_id) if anterior_id else None
    if anterior is not None and anterior.user_id != conta.id:
        anterior = None
    # Tocar em "Assumir" de novo com a mesma pessoa e rota não cria outra linha.
    if anterior is not None and anterior.encerrado_em is None \
            and all(getattr(anterior, k) == v for k, v in quem.items()):
        return anterior
    em = _instante(dados.get('em'), agora_utc)
    linha = TurnoAssumido.query.filter_by(assumido_em=em, **quem).first()
    if linha is None:
        linha = TurnoAssumido(assumido_em=em, **quem)
        db.session.add(linha)
        db.session.flush()
    if anterior is not None and anterior.id != linha.id and anterior.encerrado_em is None:
        anterior.encerrado_em = max(em, anterior.assumido_em)
    return linha


def encerrar(conta, bruto, agora_utc=None):
    """O aparelho voltou a registrar pela conta aberta: encerra o turno
    assumido dela (o de outra conta não é tocado)."""
    aid = _id(bruto)
    linha = db.session.get(TurnoAssumido, aid) if aid else None
    if linha is not None and linha.user_id == conta.id and linha.encerrado_em is None:
        linha.encerrado_em = (agora_utc or datetime.utcnow()).replace(microsecond=0)


def resolver(conta, client_id, dados):
    """Quem estava operando no MOMENTO do registro, ou None (o aparelho não
    escolheu ninguém). ``dados`` traz ``assumido_id`` (a troca já registrada
    no servidor) ou ``operador`` (a troca feita sem sinal). Só vale o turno
    assumido por ESTA conta nesta operação — mesmo já encerrado, porque o
    envio guardado sobe depois da troca."""
    if dados is None:
        return None
    bruto = dados.get('assumido_id')
    if bruto not in (None, ''):
        aid = _id(bruto)
        linha = db.session.get(TurnoAssumido, aid) if aid else None
        if linha is None or linha.user_id != conta.id or linha.client_id != client_id:
            raise _regra('Não reconheci quem está operando este aparelho. Toque em "Trocar", '
                         'escolha o seu nome e envie de novo.', 409)
        return linha
    operador = dados.get('operador')
    if isinstance(operador, str) and operador:
        try:
            operador = json.loads(operador)
        except ValueError:
            operador = None
    if not operador:
        return None
    if not isinstance(operador, dict) or _id(operador.get('local')) != client_id:
        raise _regra('Não reconheci quem está operando este aparelho. Toque em "Trocar", '
                     'escolha o seu nome e envie de novo.', 409)
    return assumir(conta, operador)


def como_json(linha):
    """O turno assumido como o aparelho o guarda."""
    pessoa = linha.funcionario.usuario if linha.funcionario is not None else linha.pessoa
    return {
        'id': linha.id,
        'local_id': linha.client_id,
        'local': linha.local.name,
        'chave': f'f{linha.funcionario_id}' if linha.funcionario_id else f'u{linha.pessoa_id}',
        'nome': linha.nome,
        'user_id': pessoa.id if pessoa is not None else None,
        'funcionario_id': linha.funcionario_id,
        'rota_id': linha.rota_id,
        'rota': linha.rota.nome if linha.rota else None,
        'turno': linha.rota.turno if linha.rota else None,
        'inicio': linha.rota.hora_inicio.strftime('%H:%M') if linha.rota else None,
        'fim': linha.rota.hora_fim.strftime('%H:%M') if linha.rota else None,
        'em': linha.assumido_em.isoformat() + 'Z',
        'hora': tempo.fmt(linha.assumido_em, '%H:%M'),
    }


def opcoes(conta, locais):
    """O que a tela "Quem está operando" mostra, para todas as operações da
    conta de uma vez (a cópia do aparelho serve sem sinal)."""
    from facilities.rotas.servico import PERFIS_QUE_EXECUTAM, pessoas_do_local
    registra = (conta.can_access('diario_operacional')
                and conta._effective_role() in PERFIS_QUE_EXECUTAM)
    saida = []
    for c in (locais if registra else ()):
        saida.append({
            'id': c.id, 'nome': c.name,
            'pessoas': [{'chave': p.chave, 'nome': p.name, 'funcao': p.perfil_rotulo,
                         'user_id': p.user_id, 'funcionario_id': p.funcionario_id}
                        for p in pessoas_do_local(c.id)],
            'rotas': [{'id': r.id, 'nome': r.nome, 'turno': r.turno or '',
                       'inicio': r.hora_inicio.strftime('%H:%M'),
                       'fim': r.hora_fim.strftime('%H:%M')}
                      for r in rotas_da_operacao(c.id)],
        })
    return {'usuario': conta.id, 'locais': saida}
