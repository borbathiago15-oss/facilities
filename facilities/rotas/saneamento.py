"""Saneamento dos avisos antigos do público (teste de estresse 2, 27/12/2026).

O defeito: as Demandas guardavam avisos do QR em aberto SEM PRAZO e SEM
RESPONSÁVEL — abertos antes de o aviso ganhar prazo (SLA) e dono, ou em local
que não tinha equipe na hora. Ninguém era cobrado por eles e não havia como
tratá-los em bloco: só um a um, no dia do local.

Aqui ficam as três ações em massa da tela de Demandas, sempre dentro da
carteira de quem manda e sem apagar nada:

* ``dar_prazo_e_dono`` — cada aviso passa a ter responsável (quem assume o
  local: supervisor; sem ele, coordenador; sem ele, gerente) e um prazo único
  para o saneamento, contado de agora;
* ``marcar_legado`` — o aviso com mais de ``DIAS_PARA_LEGADO`` dias sai da
  fila como LEGADO: fica gravado, com quem marcou e quando, não conta como
  resolvido nem como atrasado, e pode ser reaberto;
* ``reabrir_legados`` — desfaz a marca.

Sem coluna nem tabela nova: "legado" é um valor a mais do ``status`` que já
existe; quem marcou e quando ficam em ``resolvida_por``/``resolvida_em`` e o
motivo em ``resolucao`` (as contas de "resolvido" leem o ``status``).
"""
from datetime import datetime, timedelta

from facilities import tempo
from facilities.extensions import db
from facilities.rotas.models import (OCORRENCIA_ABERTA, OCORRENCIA_LEGADO,
                                     OCORRENCIAS_EM_ABERTO, OcorrenciaPublica)
from facilities.textos import plural

# A partir de quantos dias em aberto o aviso pode virar legado: o de hoje
# ainda é de hoje — precisa de dono, não de arquivo.
DIAS_PARA_LEGADO = 7
# O prazo do saneamento, em dias a partir de agora (o SLA da categoria é para
# o aviso que acabou de chegar: 30 minutos não servem a um aviso de meses).
PRAZO_PADRAO_DIAS = 3
PRAZO_MAXIMO_DIAS = 30
# Quem faz o saneamento: quem acompanha as rotas e responde pelos avisos.
PERFIS_QUE_SANEIAM = ('master', 'gerente', 'pleno', 'supervisor')
TIPO_DO_AVISO = 'saneamento_qr'
LINK_DAS_DEMANDAS = '/demandas/?tipo=publico'


class RegraDoSaneamento(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem, self.codigo = mensagem, codigo


def pode_sanear(user):
    return user._effective_role() in PERFIS_QUE_SANEIAM


def _sem_prazo_e_sem_dono(client_ids):
    """Os avisos em aberto que ninguém pegou: sem prazo, sem responsável e
    sem atendimento — do mais antigo para o mais novo."""
    return (OcorrenciaPublica.query.filter(
        OcorrenciaPublica.client_id.in_(list(client_ids) or [-1]),
        OcorrenciaPublica.status.in_(OCORRENCIAS_EM_ABERTO),
        OcorrenciaPublica.prazo.is_(None),
        OcorrenciaPublica.responsavel_id.is_(None),
        OcorrenciaPublica.atendida_por.is_(None))
        .order_by(OcorrenciaPublica.criada_em, OcorrenciaPublica.id))


def _corte(agora):
    return agora - timedelta(days=DIAS_PARA_LEGADO)


def resumo(client_ids, agora=None):
    """O que a tela de Demandas mostra: quantos avisos estão sem prazo e sem
    responsável, quantos deles já podem virar legado, desde quando o mais
    antigo espera e quantos legados há para reabrir."""
    agora = agora or datetime.utcnow()
    ids = list(client_ids) or [-1]
    datas = [d for (d,) in _sem_prazo_e_sem_dono(ids).with_entities(OcorrenciaPublica.criada_em)]
    legados = OcorrenciaPublica.query.filter(OcorrenciaPublica.client_id.in_(ids),
                                             OcorrenciaPublica.status == OCORRENCIA_LEGADO).count()
    corte = _corte(agora)
    return {'total': len(datas), 'antigos': sum(1 for d in datas if d < corte),
            'mais_antigo': min(datas) if datas else None, 'legados': legados,
            'dias_para_legado': DIAS_PARA_LEGADO, 'prazo_padrao_dias': PRAZO_PADRAO_DIAS,
            'prazo_maximo_dias': PRAZO_MAXIMO_DIAS}


def _dias(bruto):
    try:
        dias = int(str(bruto if bruto not in (None, '') else PRAZO_PADRAO_DIAS).strip())
    except (TypeError, ValueError):
        raise RegraDoSaneamento('Prazo em dias, só o número.')
    if not 1 <= dias <= PRAZO_MAXIMO_DIAS:
        raise RegraDoSaneamento(f'O prazo do saneamento vai de 1 a {PRAZO_MAXIMO_DIAS} dias.')
    return dias


def dar_prazo_e_dono(autor, client_ids, dias=None, agora=None):
    """Cada aviso sem prazo e sem responsável ganha um dono — quem assume o
    local (``sla.quem_assume``) — e o prazo do saneamento. A categoria que o
    cliente deixou SEM prazo (decisão dele) ganha só o dono. O aviso de local
    sem ninguém para assumir fica como está, e a conta diz quantos.

    Cada responsável recebe UM aviso no sino, com a quantidade. Devolve
    ``{'tratados', 'sem_prazo_por_decisao', 'sem_quem_assuma', 'locais_sem_equipe',
    'prazo', 'responsaveis'}``."""
    from facilities.core.rotas import avisar
    from facilities.rotas import sla
    agora = agora or datetime.utcnow()
    dias = _dias(dias)
    prazo = agora + timedelta(days=dias)
    donos, por_dono, sem_equipe = {}, {}, {}
    tratados = sem_prazo = 0
    for oc in _sem_prazo_e_sem_dono(client_ids).all():
        if oc.client_id not in donos:
            donos[oc.client_id] = sla.quem_assume(oc.client_id)
        dono = donos[oc.client_id]
        local = oc.ponto.ambiente.setor.local.name
        if dono is None:
            sem_equipe[local] = sem_equipe.get(local, 0) + 1
            continue
        oc.responsavel_id = dono
        if sla.prazo_minutos(oc.ponto, oc.tipo) is None:
            sem_prazo += 1          # o cliente decidiu: esta categoria não tem prazo
        else:
            oc.prazo = prazo
        tratados += 1
        por_dono.setdefault(dono, {}).setdefault(local, 0)
        por_dono[dono][local] += 1
    ate = tempo.fmt(prazo, '%d/%m às %H:%M')
    for dono, locais in por_dono.items():
        n = sum(locais.values())
        onde = ', '.join(f'{nome} ({q})' for nome, q in sorted(locais.items()))
        titulo = plural(n, 'aviso antigo do público ficou com você',
                        'avisos antigos do público ficaram com você')
        avisar([dono], titulo,
               f'{autor.name} fez o saneamento dos avisos do QR que estavam sem prazo e sem '
               f'responsável. Prazo para tratar: {ate}. Onde: {onde}.',
               link=LINK_DAS_DEMANDAS, tipo=TIPO_DO_AVISO)
    db.session.flush()
    return {'tratados': tratados, 'sem_prazo_por_decisao': sem_prazo,
            'sem_quem_assuma': sum(sem_equipe.values()),
            'locais_sem_equipe': sorted(sem_equipe), 'prazo': prazo,
            'responsaveis': len(por_dono)}


def marcar_legado(autor, client_ids, agora=None):
    """O aviso sem prazo e sem responsável com mais de ``DIAS_PARA_LEGADO``
    dias sai da fila como LEGADO. Nada é apagado: o aviso continua gravado
    (texto, foto, itens, a hora em que chegou), com quem marcou e quando.
    Devolve quantos foram marcados."""
    agora = agora or datetime.utcnow()
    motivo = (f'Legado: aviso antigo, sem prazo e sem responsável, encerrado sem atendimento '
              f'no saneamento de {tempo.fmt(agora, "%d/%m/%Y")}.')
    n = 0
    for oc in _sem_prazo_e_sem_dono(client_ids).filter(
            OcorrenciaPublica.criada_em < _corte(agora)).all():
        oc.status = OCORRENCIA_LEGADO
        oc.resolvida_por, oc.resolvida_em = autor.id, agora
        oc.resolucao = motivo[:300]
        n += 1
    db.session.flush()
    return n


def reabrir_legados(autor, client_ids):
    """Desfaz a marca de legado: o aviso volta à fila como recebido, sem
    prazo e sem responsável (pronto para ``dar_prazo_e_dono``). Devolve
    quantos voltaram."""
    n = 0
    for oc in OcorrenciaPublica.query.filter(
            OcorrenciaPublica.client_id.in_(list(client_ids) or [-1]),
            OcorrenciaPublica.status == OCORRENCIA_LEGADO).all():
        oc.status = OCORRENCIA_ABERTA
        oc.resolvida_por = oc.resolvida_em = oc.resolucao = None
        n += 1
    db.session.flush()
    return n
