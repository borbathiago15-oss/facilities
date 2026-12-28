"""O painel por perfil (Fase 8): a nota de cada local da carteira e o que
está atrasado. O supervisor vê os locais dele; coordenador, gerente e
diretoria veem a carteira agrupada por cliente."""
import io

from flask import Blueprint, request, send_file
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden

from facilities.core.acesso import ID_MAXIMO, clientes_visiveis
from facilities.paineis import servico

bp = Blueprint('paineis', __name__)

PERFIS_DO_PAINEL = ('master', 'gerente', 'pleno', 'supervisor', 'visualizador')


def ve_painel(user):
    return user._effective_role() in PERFIS_DO_PAINEL


# As telas (React, Fase 4c: ``/novo/painel`` e ``/api/v1/painel``)
# saem desta função: ``contexto_painel`` monta os dados (e confere a porta).


def contexto_painel(args):
    from facilities import atrasos, de_teste
    if not ve_painel(current_user):
        raise Forbidden('O painel é da supervisão, da gestão e da diretoria.')
    de, ate = servico.ler_periodo(args, maximo_dias=366)
    # Operação de teste ou de estresse não entra no painel (teste de persona,
    # 27/12/2026): ele SOMA a carteira — a nota média, as faixas, a tendência
    # e o ranking leriam número de treino como se fosse de cliente. A tela
    # diz quantas ficaram de fora (``de_teste_fora``), para ninguém procurar.
    visiveis = clientes_visiveis()
    locais = [c for c in visiveis if not de_teste.e_de_teste(c)]
    linhas = servico.notas(locais, de, ate)
    # Teste de estresse 3: "atrasado agora" é a conta única
    # (``facilities.atrasos``) — as demandas com o prazo vencido E as paradas
    # da rota atrasadas no dia operacional. Antes eram só as demandas (e com
    # um recorte diferente do da fila de Demandas de quem olha): o painel
    # dizia zero com a rota atrasada no "Rotas ao vivo".
    atraso = atrasos.para(current_user, [c.id for c in locais])
    atrasadas = {cid: conta['total'] for cid, conta in atraso.items()}
    # Elogios do público (27/10/2026): a média de estrelas do período por
    # local. Fica FORA da nota — é a voz de quem usa o local, não execução.
    # Só entra quem TEM avaliação: operação sem nenhuma fica "Sem dados".
    from datetime import timedelta
    from facilities.rotas.ocorrencias import media_dos_elogios
    elogios = media_dos_elogios([c.id for c in locais], servico._utc(de),
                                servico._utc(ate + timedelta(days=1)))
    agrupar = current_user._effective_role() != 'supervisor'
    return dict(de=de, ate=ate, linhas=linhas,
                grupos=servico.por_cliente(linhas) if agrupar else None,
                resumo=servico.resumo(linhas), atrasadas=atrasadas, atraso=atraso,
                elogios=elogios,
                tendencia=servico.tendencia(locais, de, ate),
                de_teste_fora=len(visiveis) - len(locais),
                faixas=servico.FAIXAS, indicadores=servico.INDICADORES,
                faixa_critica=servico.FAIXA_CRITICA, faixa_boa=servico.FAIXA_BOA)


# ── Prejuízo e causa (``/novo/painel/prejuizo``) ──────────────────────────


def _filtro(args, campo, permitidos, recusa):
    """O id escolhido no filtro, ou None. Só vale o que está na carteira."""
    texto = str(args.get(campo) or '').strip()
    if not texto:
        return None
    if texto.isascii() and texto.isdigit() and len(texto) <= len(str(ID_MAXIMO)) \
            and int(texto) in permitidos:
        return int(texto)
    raise Forbidden(recusa)


def contexto_prejuizo(args):
    """Os dados do "Prejuízo e causa": a mesma porta, a mesma carteira e a
    mesma regra de teste do painel."""
    from facilities import de_teste, nomes, tempo
    from facilities.paineis import prejuizo
    if not ve_painel(current_user):
        raise Forbidden('O painel é da supervisão, da gestão e da diretoria.')
    # Ano absurdo no endereço estouraria a conta do período anterior.
    for campo, rotulo in (('de', 'A data inicial'), ('ate', 'A data final')):
        dia = tempo.ler_dia(args.get(campo), rotulo)
        if dia is not None and not 2000 <= dia.year <= 2100:
            raise tempo.DataInvalida(f'{rotulo} precisa estar entre os anos 2000 e 2100. '
                                     'Escolha a data no calendário e tente de novo.')
    de, ate = servico.ler_periodo(args, maximo_dias=366)
    visiveis = clientes_visiveis()
    carteira = [c for c in visiveis if not de_teste.e_de_teste(c)]
    contratos = {c.contrato_id: nomes.juntar(*nomes.partes_da_operacao(c)[:2])
                 for c in carteira if c.contrato is not None}
    contrato = _filtro(args, 'contrato', set(contratos),
                       'Este contrato não está na sua carteira. Escolha um da lista.')
    local = _filtro(args, 'local', {c.id for c in carteira},
                    'Esta operação não está na sua carteira (ou é de teste, que fica fora '
                    'deste painel). Escolha uma da lista.')
    locais = [c for c in carteira if (contrato is None or c.contrato_id == contrato)
              and (local is None or c.id == local)]
    return dict(prejuizo.calcular(locais, de, ate), de=de, ate=ate, locais=locais,
                carteira=carteira, contratos=contratos, contrato=contrato, local=local,
                de_teste_fora=len(visiveis) - len(carteira))


@bp.get('/painel/prejuizo/arquivo.xlsx')
@login_required
def baixar_prejuizo():
    from facilities.paineis import planilha
    c = contexto_prejuizo(request.args)
    nome = f"prejuizo-e-causa-{c['de'].isoformat()}-a-{c['ate'].isoformat()}.xlsx"
    return send_file(io.BytesIO(planilha.excel(c)), as_attachment=True, download_name=nome,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
