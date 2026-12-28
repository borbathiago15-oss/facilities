"""O fuso da operação — um lugar só para "que horas são" e "que dia é hoje".

O contêiner de produção roda em UTC. Sem isto, duas coisas quebravam depois
das 21h de Brasília, e os dois sintomas foram relatados juntos:

* ``date.today()`` já era o dia SEGUINTE. Um lançamento feito às 21h30 de
  31/08 caía em 01/09, e o relatório saía com "Gerado em 01/09 23:26" quando
  eram 20h26 do dia 31.
* ``created_at`` (gravado com ``datetime.utcnow``) aparecia cru na tela: o
  usuário cadastrado às 21h de 31/08 constava como criado em 01/09 — data
  futura no cadastro.

A regra da casa: **grava-se em UTC, exibe-se em Brasília.** Guardar UTC é o
certo (não depende de onde o contêiner roda, e sobrevive a mudança de fuso);
o que faltava era converter na saída, e perguntar as horas ao fuso certo.

Duas defesas, de propósito:

1. ``TZ=America/Sao_Paulo`` no Dockerfile faz ``date.today()`` e
   ``datetime.now()`` acertarem em TODO o sistema, inclusive nos logs.
2. As funções daqui não dependem da variável de ambiente. Onde o dia errado
   tem consequência para o usuário — validação de data futura, carimbo de
   relatório, exibição de histórico — usa-se ``hoje()``/``agora()``/``fmt()``,
   que acertam mesmo se alguém subir a aplicação sem o TZ.
"""
from datetime import date, datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    FUSO = ZoneInfo('America/Sao_Paulo')
except Exception:                       # imagem sem tzdata
    # O Brasil não tem horário de verão desde 2019, então o offset fixo é
    # exato — e é um fallback melhor do que cair em UTC em silêncio.
    FUSO = timezone(timedelta(hours=-3))


def agora():
    """Agora, no fuso da operação (datetime *aware*)."""
    return datetime.now(FUSO)


def hoje():
    """A data de hoje para quem usa o sistema — não a do relógio do contêiner."""
    return agora().date()


def dia_relativo(dia, hoje_=None, formato='%d/%m/%Y'):
    """O dia como a tela escreve: ``"hoje"``, ``"ontem"``, ``"amanhã"`` — ou a
    data (dd/mm/aaaa) quando não é nenhum dos três (teste 360, 27/12/2026: a
    rota de outro dia aparecia como "hoje").

    ``dia``: um ``date``, ou um ``datetime`` gravado em UTC (convertido para o
    fuso da operação antes de comparar — 22h de Brasília já é "amanhã" em
    UTC). ``hoje_``: o "hoje" de quem chama (o dia operacional, num teste);
    sem ele, o de Brasília. Nunca devolve "hoje" para um dia que não é hoje.
    """
    if dia is None:
        return ''
    if isinstance(dia, datetime):
        dia = local(dia).date()
    base = hoje_ or hoje()
    diferenca = (dia - base).days
    if diferenca == 0:
        return 'hoje'
    if diferenca == -1:
        return 'ontem'
    if diferenca == 1:
        return 'amanhã'
    return dia.strftime(formato)


def e_hoje(dia, hoje_=None):
    """``dia`` (``date`` ou ``datetime`` UTC) é o dia de hoje em Brasília?"""
    if dia is None:
        return False
    if isinstance(dia, datetime):
        dia = local(dia).date()
    return dia == (hoje_ or hoje())


class DataInvalida(ValueError):
    """A data que chegou da tela não é uma data (ou está fora do que a tela
    aceita). A mensagem já vem pronta para quem está no posto: o motivo e o
    que fazer. O sistema responde 400 com ela (``facilities/__init__.py``) —
    NUNCA troca em silêncio a data errada por "hoje" (testes novos,
    27/12/2026): quem pediu o dia 31/02 e recebe a tela de hoje sem aviso
    toma decisão em cima do dia errado."""
    codigo = 400


def _so_texto(bruto):
    return str(bruto).strip() if bruto is not None else ''


ANO_MINIMO, ANO_MAXIMO = 1900, 2100


def ler_dia(bruto, rotulo='A data', vazio=None, formato='%Y-%m-%d'):
    """Lê um dia que veio da tela (``AAAA-MM-DD``) → ``date``.

    Sem nada (campo vazio, endereço sem o parâmetro) devolve ``vazio`` — o
    padrão da tela (hoje, o começo do mês…): ausência não é erro. Preenchido
    e inválido levanta ``DataInvalida`` com o motivo e o que fazer.
    """
    texto = _so_texto(bruto)
    if not texto:
        return vazio
    try:
        dia = datetime.strptime(texto, formato).date()
    except ValueError:
        raise DataInvalida(
            f'{rotulo} “{texto[:30]}” não é uma data válida. Escolha a data no calendário '
            '(dia, mês e ano) e tente de novo.') from None
    # O ano 0001 é uma data para o Python, mas as contas de período em cima
    # dele estouram (erro 500 no painel). Fora do intervalo de uso: recusada.
    if not ANO_MINIMO <= dia.year <= ANO_MAXIMO:
        raise DataInvalida(
            f'{rotulo} “{texto[:30]}” está fora do intervalo aceito ({ANO_MINIMO} a '
            f'{ANO_MAXIMO}). Confira o ano e tente de novo.')
    return dia


def ler_mes(bruto, rotulo='O mês', vazio=None):
    """Lê um mês que veio da tela (``AAAA-MM``) → o dia 1º dele (``date``).
    Vazio → ``vazio``; inválido → ``DataInvalida``."""
    texto = _so_texto(bruto)
    if not texto:
        return vazio
    try:
        return datetime.strptime(texto[:7] if len(texto) == 7 else texto, '%Y-%m').date()
    except ValueError:
        raise DataInvalida(
            f'{rotulo} “{texto[:30]}” não é um mês válido. Escolha o mês e o ano na lista '
            'e tente de novo.') from None


def ler_ano(bruto, rotulo='O ano', vazio=None, minimo=2000, maximo=2100):
    """Lê um ano que veio da tela → ``int``. Vazio → ``vazio``; texto que não
    é número, ou ano fora de ``minimo``–``maximo`` → ``DataInvalida``."""
    texto = _so_texto(bruto)
    if not texto:
        return vazio
    try:
        ano = int(texto)
    except ValueError:
        ano = None
    if ano is None or not minimo <= ano <= maximo:
        raise DataInvalida(
            f'{rotulo} “{texto[:30]}” não é válido. Escolha um ano entre {minimo} e '
            f'{maximo} e tente de novo.')
    return ano


def exigir_periodo(de, ate, rotulo_de='A data inicial', rotulo_ate='a data final'):
    """O período tem de ir do começo para o fim: ``de`` depois de ``ate`` é
    recusado com o motivo (não é invertido em silêncio)."""
    if de is not None and ate is not None and de > ate:
        raise DataInvalida(
            f'{rotulo_de} ({de.strftime("%d/%m/%Y")}) é depois d{rotulo_ate} '
            f'({ate.strftime("%d/%m/%Y")}). Acerte o período e tente de novo.')
    return de, ate


def saudacao(quando=None):
    """A saudação da hora, no fuso da operação: "Bom dia" (das 5h ao
    meio-dia), "Boa tarde" (até as 18h), "Boa noite" (teste de estresse 2:
    o "Olá" igual a qualquer hora, inclusive para o turno da noite)."""
    hora = (local(quando) if quando is not None else agora()).hour
    if 5 <= hora < 12:
        return 'Bom dia'
    return 'Boa tarde' if 12 <= hora < 18 else 'Boa noite'


def primeiro_nome(nome):
    """O primeiro nome para a saudação ("Ana" de "  ana  maria souza"): sem
    espaço sobrando e com a inicial maiúscula quando o cadastro veio todo em
    minúsculas. Nome vazio → ''."""
    partes = (nome or '').split()
    if not partes:
        return ''
    primeiro = partes[0]
    return primeiro.capitalize() if primeiro.islower() else primeiro


def local(dt):
    """Datetime gravado em UTC → *aware* no fuso da operação. None → None.

    Datetime que já vem com fuso é respeitado; o ingênuo é assumido UTC,
    que é como ``datetime.utcnow`` grava no banco.
    """
    if dt is None:
        return None
    if isinstance(dt, datetime):
        aware = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        return aware.astimezone(FUSO)
    return dt


def fmt(dt, formato='%d/%m/%Y %H:%M', vazio='—'):
    """Formata um datetime UTC no fuso da operação.

    É o que toda tela e todo relatório devem usar para carimbo de hora.
    ``date`` puro (sem hora) passa direto: não tem fuso para converter.
    """
    if dt is None:
        return vazio
    if isinstance(dt, datetime):
        return local(dt).strftime(formato)
    if isinstance(dt, date):
        return dt.strftime(formato)
    return str(dt)


def para_utc(dia, hora):
    """Data + hora de PAREDE em Brasília → datetime UTC ingênuo (como o banco grava).

    É o caminho de volta do ``local``: a rota diz "09:00" no fuso da operação,
    e a tarefa do dia guarda o instante em UTC.
    """
    return datetime.combine(dia, hora).replace(tzinfo=FUSO).astimezone(
        timezone.utc).replace(tzinfo=None)


# ── A data completa na madrugada (teste de estresse 4) ────────────────────
# "00:30" numa tela aberta às 02:47 — ou às 22:10 da véspera — não diz de que
# dia é: o turno da noite começa num dia e acaba no outro, e a hora sozinha
# deixava a virada por conta de quem lê. A regra, uma só para as telas que
# mostram a hora de uma parada: a hora vem COM a data (dd/mm/aaaa) quando
#
# * é madrugada (de 00:00 a 05:59, no fuso da operação); ou
# * o dia dela não é o de hoje (a parada de ontem às 23:40 ainda na tela; a
#   de amanhã à 00:30 vista hoje às 22:00); ou
# * ela é de um turno que atravessa a meia-noite (``vira``): aí todas as
#   horas do turno saem com a data, as de antes e as de depois da virada.
#
# A parada das 09:00 de hoje, num turno do dia, continua só com a hora.
MADRUGADA_ATE = 6          # a madrugada vai de 00:00 a 05:59


def e_madrugada(instante):
    """O instante (UTC, como o banco grava) cai na madrugada da operação?"""
    return local(instante).hour < MADRUGADA_ATE


def data_se_ambigua(instante, agora_utc=None, vira=False):
    """``"dd/mm/aaaa"`` quando a hora de ``instante`` precisa da data para não
    ter dúvida de dia (ver acima); ``None`` quando a hora sozinha basta.
    ``agora_utc``: o "agora" da tela (UTC ingênuo); sem ele, o relógio."""
    if instante is None:
        return None
    quando = local(instante)
    hoje_ = local(agora_utc).date() if agora_utc is not None else hoje()
    if vira or quando.hour < MADRUGADA_ATE or quando.date() != hoje_:
        return quando.strftime('%d/%m/%Y')
    return None


def hora_com_data(instante, agora_utc=None, vira=False):
    """A hora como a tela escreve: ``"09:00"`` ou, na madrugada e na virada
    do dia, ``"28/12/2026 00:30"`` (a data completa na frente)."""
    data = data_se_ambigua(instante, agora_utc, vira)
    hora = fmt(instante, '%H:%M')
    return f'{data} {hora}' if data else hora
