"""O relatório do cliente em PDF (ReportLab, como o fechamento da Passagem) e
em Excel (openpyxl). Entra o dicionário de ``relatorios.cliente.dados`` — o
mesmo da tela — e as fotos escolhidas; sai o arquivo.

Régua do PDF: a primeira página responde sozinha (nota, variação e os quatro
indicadores); cor só para situação e sempre com a palavra junto; número que
não existe não vira zero nem traço: é "Sem dados" (``textos.SEM_DADOS``), no
PDF e na planilha. As frases saem de ``relatorios.cliente`` — as mesmas da
tela.
"""
import io

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from facilities import de_teste, nomes, tempo, textos
from facilities.paineis import servico as notas
from facilities.relatorios import cliente as rel
from facilities.relatorios.cliente import (NOTA_DAS_TAREFAS_EM_ABERTO, colunas_das_rotinas,
                                           frase_dos_pedidos_de_limpeza, frases_do_andamento,
                                           tem_tarefa_em_aberto)

NAVY = colors.HexColor('#0f172a')
MARCA = colors.HexColor('#9d202c')
TINTA = colors.HexColor('#111827')
CINZA = colors.HexColor('#6b7280')
LINHA = colors.HexColor('#e5e7eb')
FUNDO = colors.HexColor('#f8fafc')
FAIXA = [colors.HexColor(c) for c in ('#9d202c', '#67a6dd', '#df8e24', '#a6bf38')]
COR_DA_FAIXA = {'boa': colors.HexColor('#15803d'), 'atencao': colors.HexColor('#b45309'),
                'critica': colors.HexColor('#b91c1c')}



def _esc(t):
    return (str(t if t is not None else '')
            .replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


def _num(v, casas=1, sufixo=''):
    """O número como o PDF escreve; sem valor, "Sem dados" (zero é dado)."""
    if v is None:
        return textos.SEM_DADOS
    texto = f'{v:.{casas}f}'.replace('.', ',') if isinstance(v, float) else str(v)
    return texto + sufixo


def _estilos():
    base = getSampleStyleSheet()

    def e(nome, **kw):
        return ParagraphStyle(nome, parent=base['Normal'], **kw)
    return {
        'marca': e('marca', fontSize=9, leading=12, textColor=MARCA, fontName='Helvetica-Bold'),
        'tit': e('tit', fontSize=22, leading=26, textColor=NAVY, fontName='Helvetica-Bold'),
        'sub': e('sub', fontSize=11, leading=15, textColor=CINZA),
        'secao': e('secao', fontSize=12.5, leading=16, textColor=NAVY,
                   fontName='Helvetica-Bold', spaceBefore=8, spaceAfter=4),
        'txt': e('txt', fontSize=9, leading=13, textColor=TINTA),
        'th': e('th', fontSize=7.5, leading=10, textColor=colors.white, fontName='Helvetica-Bold'),
        'cel': e('cel', fontSize=8, leading=11, textColor=TINTA),
        'pe': e('pe', fontSize=7, leading=9.5, textColor=CINZA),
        'kpi': e('kpi', fontSize=26, leading=30, textColor=NAVY, fontName='Helvetica-Bold',
                 alignment=TA_CENTER),
        'kpi_sd': e('kpi_sd', fontSize=13, leading=30, textColor=CINZA,
                    fontName='Helvetica-Bold', alignment=TA_CENTER),
        'kpi_r': e('kpi_r', fontSize=8, leading=11, textColor=CINZA, alignment=TA_CENTER),
        'leg': e('leg', fontSize=7, leading=9, textColor=CINZA),
    }


def _tabela(cabecalho, linhas, larguras, est):
    dados = [[Paragraph(_esc(c), est['th']) for c in cabecalho]]
    dados += [[Paragraph(_esc(c), est['cel']) for c in linha] for linha in linhas]
    t = Table(dados, colWidths=larguras, repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), NAVY), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, LINHA),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, FUNDO]),
        ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
    return t


def _faixa_da_marca(largura):
    t = Table([[''] * 4], colWidths=[largura / 4] * 4, rowHeights=[3])
    t.setStyle(TableStyle([('BACKGROUND', (i, 0), (i, 0), c) for i, c in enumerate(FAIXA)]
                          + [('LINEBELOW', (0, 0), (-1, -1), 0, colors.white)]))
    return t


LADO_MAX_NO_PDF = 1600


def _imagem(dados, largura, altura):
    """A foto reduzida para o PDF. Recusa (ValueError) a imagem acima do
    limite de pixels ANTES de decodificar — uma "bomba" guardada antes da
    regra do upload não derruba o relatório (auditoria SEC-005)."""
    from PIL import Image as Pil
    from facilities.core.anexos import PIXELS_MAX
    with Pil.open(io.BytesIO(dados)) as im:
        if im.size[0] * im.size[1] > PIXELS_MAX:
            raise ValueError('imagem grande demais para o relatório')
        im.draft('RGB', (LADO_MAX_NO_PDF, LADO_MAX_NO_PDF))   # JPEG: decodifica já reduzido
        im = im.convert('RGB')
        im.thumbnail((LADO_MAX_NO_PDF, LADO_MAX_NO_PDF))
        saida = io.BytesIO()
        im.save(saida, 'JPEG', quality=82)
        w, h = im.size
    saida.seek(0)
    escala = min(largura / w, altura / h)
    return Image(saida, width=w * escala, height=h * escala)


def pdf(d, fotos, carregar_foto, recado=None):
    """``fotos``: a lista escolhida; ``carregar_foto(foto)`` → bytes (ou None)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=16 * mm,
                            title=f'Relatório {d["local"].name} — {d["nome_do_mes"]}',
                            author='Grupo Trino · Facilities')
    est = _estilos()
    largura = A4[0] - 32 * mm
    h = [Paragraph('GRUPO TRINO · FACILITIES', est['marca']), Spacer(1, 2 * mm),
         _faixa_da_marca(largura), Spacer(1, 5 * mm),
         Paragraph(f'Relatório mensal — {_esc(d["nome_do_mes"])}', est['tit'])]
    # Cliente › Contrato › Operação, cada nível na linha dele (sem repetir).
    h += [Paragraph(f'{_esc(rotulo)} <b>{_esc(nome)}</b>', est['sub'])
          for rotulo, nome in rel.cabecalho(d)]
    # O mês fechou? Só diz "fechado" quando fechou; em aberto, até que dia vai.
    h.append(Paragraph(_esc(rel.periodo(d)['texto']), est['sub']))
    if d.get('de_teste'):
        h.append(Paragraph(_esc(de_teste.ROTULO), est['sub']))
    h.append(Spacer(1, 6 * mm))

    nota = d['nota']
    faixa = nota['faixa']
    # A palavra vai sempre junto da cor (impressão em preto e branco). Sem
    # símbolo: a Helvetica do PDF não tem os círculos e imprime um quadrado.
    # Sem nota: "sem movimento" só quando não há nada mesmo (teste de estresse).
    sem_nota = notas.sem_nota(nota, 'no mês')
    rotulo = d['faixas'].get(faixa, '') if faixa else sem_nota['texto']
    var_txt = rel.frase_da_variacao(d['variacao'])
    # "Sem dados" cabe no cartão em letra menor que a do número.
    def kpi(v, sufixo=''):
        return Paragraph(_num(v, 1, sufixo), est['kpi'] if v is not None else est['kpi_sd'])
    cartoes = [[kpi(nota['nota'])]
               + [kpi(nota['indicadores'][k]['pct'], '%') for k in d['indicadores']],
               [Paragraph(f'Nota da operação<br/>{_esc(rotulo)}', est['kpi_r'])]
               + [Paragraph(_esc(notas.INDICADORES.get(k, v)), est['kpi_r'])
                  for k, v in d['indicadores'].items()]]
    t = Table(cartoes, colWidths=[largura / 5] * 5)
    t.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.6, LINHA),
                           ('INNERGRID', (0, 0), (-1, -1), 0.4, LINHA),
                           ('BACKGROUND', (0, 0), (0, -1), FUNDO),
                           ('TEXTCOLOR', (0, 0), (0, 0), COR_DA_FAIXA.get(faixa, NAVY)),
                           ('TOPPADDING', (0, 0), (-1, -1), 6),
                           ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
    h += [t, Spacer(1, 2 * mm), Paragraph(_esc(var_txt), est['pe'])]
    if sem_nota and sem_nota['detalhe']:
        h.append(Paragraph(_esc(sem_nota['detalhe']), est['pe']))
    h.append(Spacer(1, 4 * mm))
    for linha in frases_do_andamento(d.get('andamento')):
        h.append(Paragraph(_esc(linha), est['txt']))
    if recado:
        h += [Paragraph('Recado da coordenação', est['secao']), Paragraph(_esc(recado), est['txt'])]

    h.append(Paragraph('Rotinas por ambiente', est['secao']))
    # Mês em andamento (teste de estresse 3): a agenda já gerada tem o nome
    # dela, separada do previsto para o mês inteiro.
    col = colunas_das_rotinas(d)
    contagem = (['Previstas no mês'] if col['do_mes'] else []) + [col['agenda']]

    def contadas(r):
        return ([r['previstas_no_mes']] if col['do_mes'] else []) + [r['previstas']]
    if d['rotinas'] and tem_tarefa_em_aberto(d):
        # As tarefas em aberto separadas: as que já venceram (contam contra a
        # aderência) e as que ainda vão vencer (não contam).
        h.append(_tabela(['Ambiente'] + contagem + ['No prazo', 'Com atraso', 'Não feitas',
                                                    'Vencidas em aberto', 'A vencer',
                                                    'Aderência'],
                         [[r['ambiente']] + contadas(r) + [
                             r['no_prazo'], r['com_atraso'], r['nao_feitas'],
                             r.get('vencidas') or 0, r.get('a_vencer') or 0,
                             _num(r['pct'], 1, '%')] for r in d['rotinas']],
                         [largura * x for x in (
                             (.2, .1, .1, .09, .09, .09, .12, .09, .12) if col['do_mes']
                             else (.26, .1, .1, .1, .1, .12, .1, .12))], est))
        if col['nota']:
            h.append(Paragraph(_esc(col['nota']), est['pe']))
        h.append(Paragraph(NOTA_DAS_TAREFAS_EM_ABERTO, est['pe']))
    elif d['rotinas']:
        h.append(_tabela(['Ambiente', col['agenda'], 'No prazo', 'Com atraso', 'Não feitas',
                          'Aderência'],
                         [[r['ambiente'], r['previstas'], r['no_prazo'], r['com_atraso'],
                           r['nao_feitas'], _num(r['pct'], 1, '%')] for r in d['rotinas']],
                         [largura * x for x in (.36, .12, .12, .13, .13, .14)], est))
    else:
        h.append(Paragraph('Sem rotinas programadas no mês.', est['txt']))

    c = d['chamados']
    h += [Paragraph('Chamados', est['secao']),
          Paragraph(_esc(rel.frase_dos_chamados(d)), est['txt']), Spacer(1, 2 * mm)]
    if c['lista']:
        h.append(_tabela(['Nº', 'Assunto', 'Tipo', 'Aberto', 'Resolvido', 'Situação'],
                         [[x['numero'], x['titulo'], x['categoria'],
                           tempo.fmt(x['aberto_em'], '%d/%m %H:%M')
                           + (' (antes do mês)' if x.get('de_antes') else ''),
                           tempo.fmt(x['resolvido_em'], '%d/%m %H:%M', vazio='Em aberto'),
                           x['situacao'] + (' · no prazo' if x['no_prazo'] else
                                            ' · fora do prazo' if x['no_prazo'] is False else '')]
                          for x in c['lista']],
                         [largura * x for x in (.1, .34, .14, .13, .13, .16)], est))
    h.extend(Paragraph(_esc(frase), est['pe']) for frase in rel.notas_dos_chamados(d))
    n = d['ncs']
    h += [Paragraph('O que não estava conforme', est['secao']),
          Paragraph(_esc(rel.frase_das_ncs(n)), est['txt'])]
    if n['itens']:
        h.append(_tabela(['Item mais frequente', 'Vezes'], [[i, q] for i, q in n['itens']],
                         [largura * .8, largura * .2], est))
    h += [Paragraph('Avisos pelo QR, visitas e cobranças', est['secao']),
          _tabela(['O quê', 'No mês'], [list(linha) for linha in rel.linhas_do_mes(d)],
                  [largura * .35, largura * .65], est)]
    el = d.get('elogios')
    if el:
        h.append(Paragraph('Elogios do público', est['secao']))
        h.extend(Paragraph(_esc(frase), est['txt'])
                 for frase in [frase_dos_pedidos_de_limpeza(el)] if frase)
        h.append(Paragraph(_esc(rel.frase_dos_elogios(el)), est['txt']))
        if el['total'] and el['comentarios']:
            h.append(_tabela(['Comentário', 'Estrelas', 'Onde'],
                             [[c['texto'], c['nota'], rel.onde_do_elogio(c['onde'])]
                              for c in el['comentarios']],
                             [largura * .55, largura * .12, largura * .33], est))

    if fotos:
        h.append(Paragraph('Fotos do mês', est['secao']))
        celulas, linha = [], []
        lado = (largura - 6 * mm) / 3
        for f in fotos:
            dados_foto = carregar_foto(f)
            if not dados_foto:
                continue
            try:
                img = _imagem(dados_foto, lado - 4, lado * .6)
            except Exception:
                continue
            linha.append([img, Paragraph(_esc(f['legenda']), est['leg'])])
            if len(linha) == 3:
                celulas.append(linha)
                linha = []
        if linha:
            celulas.append(linha + [''] * (3 - len(linha)))
        if celulas:
            t = Table(celulas, colWidths=[lado + 2 * mm] * 3)
            t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                   ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
            h.append(KeepTogether([t]) if len(celulas) == 1 else t)

    h += [Spacer(1, 3 * mm),
          Paragraph(f'Gerado em {tempo.fmt(d["gerado_em"])} pelo Trino Facilities. Os números '
                    'saem dos registros do sistema (checklists lidos no ponto pelo QR, chamados e '
                    'avisos), os mesmos do portal do cliente.', est['pe'])]

    def rodape(canvas, _doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(CINZA)
        canvas.drawString(16 * mm, 9 * mm, nomes.juntar(d['local'].name, d['nome_do_mes']))
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f'página {canvas.getPageNumber()}')
        canvas.restoreState()
    doc.build(h, onFirstPage=rodape, onLaterPages=rodape)
    return buf.getvalue()


def _aba(ws, cabecalho, linhas):
    """Uma aba: o cabeçalho em destaque, as linhas e a largura das colunas."""
    from openpyxl.styles import Font, PatternFill
    cab = Font(bold=True, color='FFFFFF')
    fundo = PatternFill('solid', fgColor='0F172A')
    ws.append(cabecalho)
    for c in ws[1]:
        c.font, c.fill = cab, fundo
    for linha in linhas:
        ws.append(list(linha))
        # Texto que começa com "=" (título de chamado, item de checklist)
        # o openpyxl grava como FÓRMULA, que o Excel executa ao abrir.
        # Aqui fica sempre texto (auditoria SEC-009).
        for c in ws[ws.max_row]:
            if isinstance(c.value, str) and c.value.startswith('='):
                c.data_type = 's'
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = max(
            12, min(60, max(len(str(c.value or '')) for c in col) + 2))


# "Recebidos" é sempre a soma das seis colunas seguintes (teste de estresse 3:
# o legado — o aviso antigo encerrado no saneamento — caía em "Sem prazo").
CABECALHO_DO_SLA = ['Cliente', 'Categoria', 'SLA (min)', 'De onde vem o SLA', 'Recebidos',
                    'Resolvidos no prazo', 'Resolvidos fora do prazo', 'Estourados em aberto',
                    'Em aberto no prazo', 'Não serão realizados', 'Sem prazo',
                    'Legado (encerrado sem atendimento)',
                    'Cumprimento (%)', 'Tempo médio de solução (min)']


def excel_do_sla(c):
    """O cumprimento do SLA dos avisos pelo QR (``rotas.sla.cumprimento``) em
    planilha: uma linha por cliente e categoria, o total de cada cliente e o
    total geral; na segunda aba, o SLA de cada categoria por cliente.

    Célula sem valor não fica vazia: categoria sem prazo diz "Sem prazo", e o
    cumprimento e o tempo médio sem base dizem "Sem dados" (a célula vazia
    lia-se como zero numa soma)."""
    from openpyxl import Workbook

    def ou_sem_dados(v):
        return textos.SEM_DADOS if v is None else v

    def conta(x):
        return [x['recebidos'], x['no_prazo'], x['fora_do_prazo'], x['estourados'],
                x['em_aberto_no_prazo'], x['nao_realizados'], x['sem_prazo'], x['legado'],
                ou_sem_dados(x['pct']),
                ou_sem_dados(x['tempo_medio_min'])]

    def prazo(minutos, origem):
        p = rel.sla_em_palavras(minutos, origem)
        return [minutos if minutos else p['prazo'], p['origem']]
    linhas = []
    for cli in c['clientes']:
        for cat in cli['categorias']:
            linhas.append([cli['cliente'], cat['rotulo']]
                          + prazo(cat['sla_min'], cat['origem']) + conta(cat))
        if cli['categorias']:
            linhas.append([cli['cliente'], 'Total do cliente', '', ''] + conta(cli['total']))
    linhas.append(['Todos os clientes', 'Total geral', '', ''] + conta(c['total']))
    wb = Workbook()
    ws = wb.active
    ws.title = 'Cumprimento do SLA'
    _aba(ws, CABECALHO_DO_SLA, linhas)
    ws.append([])
    ws.append([f"Avisos recebidos de {c['de'].strftime('%d/%m/%Y')} a "
               f"{c['ate'].strftime('%d/%m/%Y')}. Cumprimento = resolvidos no prazo sobre os "
               'que já têm resultado (resolvidos ou estourados em aberto). "Sem dados" = '
               'nenhum aviso com resultado para medir.'])
    ws.append([f'Sem prazo: {rel.MOTIVO_SEM_PRAZO}. {rel.ACAO_SEM_PRAZO}'])
    if c.get('de_teste_fora'):
        ws.append([textos.plural(c['de_teste_fora'], 'operação de teste ficou',
                                 'operações de teste ficaram') + ' fora desta conta.'])
    _aba(wb.create_sheet('SLA por categoria'),
         ['Cliente', 'Categoria', 'SLA (min)', 'De onde vem o SLA'],
         [[cli['cliente'], x['rotulo']] + prazo(x['minutos'], x['origem'])
          for cli in c['clientes'] for x in cli['sla']])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def excel(d):
    """O relatório do mês em planilha. Sem valor é "Sem dados" (nunca célula
    vazia nem zero); número de verdade — o zero inclusive — vai como número."""
    from openpyxl import Workbook
    wb = Workbook()
    aba = _aba

    def ou_sem_dados(v):
        return textos.SEM_DADOS if v is None else v

    ws = wb.active
    ws.title = 'Resumo'
    nota = d['nota']
    aba(ws, ['Indicador', 'Valor', 'Base'],
        [[rotulo.rstrip(':'), nome, ''] for rotulo, nome in rel.cabecalho(d)]
        + ([['Atenção', de_teste.ROTULO, '']] if d.get('de_teste') else [])
        + [['Mês', d['nome_do_mes'], rel.periodo(d)['rotulo']],
           ['Nota da operação', ou_sem_dados(nota['nota']),
            d['faixas'].get(nota['faixa'])
            or (notas.sem_nota(nota, 'no mês') or {}).get('texto', '')],
           ['Variação sobre o mês anterior (pontos)', ou_sem_dados(d['variacao']),
            rel.frase_da_variacao(d['variacao'])]]
        + [[notas.INDICADORES.get(k, rot), ou_sem_dados(nota['indicadores'][k]['pct']),
            notas.base_do_indicador(k, nota['indicadores'][k], nota.get('movimento'))]
           for k, rot in d['indicadores'].items()]
        + [['Mês em andamento' if n == 0 else '', frase, '']
           for n, frase in enumerate(frases_do_andamento(d.get('andamento')))])
    # Mês em andamento (teste de estresse 3): "Previstas no mês" é o mês
    # inteiro; a agenda já gerada vai na coluna dela.
    col = colunas_das_rotinas(d)
    aba(wb.create_sheet('Rotinas por ambiente'),
        ['Ambiente'] + (['Previstas no mês (estimativa)'] if col['do_mes'] else [])
        + [col['agenda'], 'No prazo', 'Com atraso', 'Não feitas',
           'Vencidas em aberto', 'A vencer', 'Aderência (%)'],
        [[r['ambiente']] + ([r['previstas_no_mes']] if col['do_mes'] else [])
         + [r['previstas'], r['no_prazo'], r['com_atraso'], r['nao_feitas'],
            r.get('vencidas') or 0, r.get('a_vencer') or 0, ou_sem_dados(r['pct'])]
         for r in d['rotinas']]
        + ([['', col['nota']]] if col['nota'] else []))
    # Os chamados: o resumo (os MESMOS números da tela e do PDF) numa aba e a
    # lista na outra — a lista sozinha não dizia quantos eram nem o % no prazo.
    ch = d['chamados']
    aba(wb.create_sheet('Resumo dos chamados'), ['O quê', 'Valor'], [
        ['Abertos no mês', ch['abertos']], ['Resolvidos no mês', ch['resolvidos']],
        ['Resolvidos que tinham prazo', ou_sem_dados(ch.get('resolvidos_com_prazo'))],
        ['Resolvidos no prazo', ch['no_prazo']],
        ['No prazo (%)', ou_sem_dados(ch['pct_no_prazo'])],
        ['Tempo médio de solução (h)', ou_sem_dados(ch['tempo_medio_h'])],
        ['Em aberto no fim do mês' if rel.periodo(d)['situacao'] == rel.MES_FECHADO
         else 'Em aberto até agora', ch['pendentes_no_fim']],
        ['Em resumo', rel.frase_dos_chamados(d)]]
        + [['Como se mede', frase] for frase in rel.notas_dos_chamados(d)])
    aba(wb.create_sheet('Chamados'),
        ['Nº', 'Assunto', 'Tipo', 'Aberto em', 'Prazo', 'Resolvido em', 'Situação', 'No prazo',
         'Aberto antes do mês'],
        [[x['numero'], x['titulo'], x['categoria'], tempo.fmt(x['aberto_em'], vazio=''),
          tempo.fmt(x['prazo'], vazio='Sem prazo'),
          tempo.fmt(x['resolvido_em'], vazio='Em aberto'),
          x['situacao'],
          {True: 'sim', False: 'não'}.get(
              x['no_prazo'], 'sem prazo' if x['resolvido_em'] and not x['prazo'] else 'em aberto'
              if not x['resolvido_em'] else ''),
          'sim' if x.get('de_antes') else 'não']
         for x in ch['lista']])
    aba(wb.create_sheet('Não conformidades'), ['Item', 'Vezes'], d['ncs']['itens'])
    o, v, cb = d['ocorrencias'], d['visitas'], d['cobrancas']
    aba(wb.create_sheet('Avisos, visitas, cobranças'), ['O quê', 'Valor'], [
        ['Avisos pelo QR recebidos', o['total']], ['Avisos pelo QR resolvidos', o['resolvidas']],
        ['Avisos com resultado (a base do % no prazo)', ou_sem_dados(o.get('medidos'))],
        ['Avisos pelo QR no prazo (%)', ou_sem_dados(o['pct_no_prazo'])],
        ['Tempo médio até resolver o aviso (min)', ou_sem_dados(o['tempo_medio_min'])],
        ['Visitas previstas', v['programadas']], ['Visitas feitas', v['feitas']],
        ['Visitas sem não conformidade', v['conformes']],
        ['Cobranças abertas', cb['abertas']], ['Cobranças respondidas', cb['respondidas']],
        ['Respondidas no prazo', cb['no_prazo']], ['Cobranças encerradas', cb['encerradas']]])
    el = d.get('elogios')
    if el:
        # O resumo numa aba, os comentários na outra: antes a contagem ia na
        # coluna "Estrelas" e a média ficava em branco sem avaliação.
        pl = el.get('pedidos_limpeza')
        aba(wb.create_sheet('Resumo dos elogios'), ['O quê', 'Valor'], [
            ['Avaliações pelo QR no mês', el['total']],
            ['Média de estrelas (de 5)', ou_sem_dados(el['media'])],
            ['Em resumo', rel.frase_dos_elogios(el)]]
            + ([['Pedidos de limpeza pelo QR', pl['total']],
                ['Pedidos concluídos pela equipe', pl['concluidos']],
                ['Pedidos em aberto', pl['abertos']],
                ['Tempo médio até concluir o pedido (min)', ou_sem_dados(pl.get('tempo_medio_min'))]]
               if pl else []))
        aba(wb.create_sheet('Elogios'), ['Quando', 'Estrelas', 'Onde', 'Comentário'],
            [[tempo.fmt(c['quando'], vazio=''), c['nota'], rel.onde_do_elogio(c['onde']),
              c['texto']] for c in el['comentarios']]
            or [[textos.SEM_DADOS, '', '', 'Nenhum comentário do público no mês.']])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
