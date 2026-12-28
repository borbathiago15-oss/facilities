"""O "Prejuízo e causa" em planilha: os mesmos números da tela
(``paineis.prejuizo``), com o dinheiro em número para somar e a célula sem
valor dizendo por quê (nunca vazia, que numa soma se lê como zero)."""
import io

from facilities import nomes, tempo, textos
from facilities.paineis import prejuizo
from facilities.relatorios.arquivos import _aba

FORMATO_REAIS = 'R$ #,##0.00'


def _limpas(linhas):
    """Sem os caracteres de controle que o Excel não aceita (um motivo colado
    com eles derrubaria o arquivo inteiro)."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    return [[ILLEGAL_CHARACTERS_RE.sub('', v) if isinstance(v, str) else v for v in linha]
            for linha in linhas]


def _total(r):
    return r['total'] if r['total'] is not None else prejuizo.texto_do_total(r)


def _dinheiro(ws, colunas):
    for linha in ws.iter_rows(min_row=2):
        for n in colunas:
            linha[n].number_format = FORMATO_REAIS


def excel(c):
    from openpyxl import Workbook
    d = c['destaque']
    wb = Workbook()
    ws = wb.active
    ws.title = 'Resumo'
    escopo = [nomes.hierarquia(loc) for loc in c['locais']]
    linhas = [
        ('Período', f"{c['de']:%d/%m/%Y} a {c['ate']:%d/%m/%Y}"),
        ('Gerado em', tempo.agora().strftime('%d/%m/%Y %H:%M')),
        ('Operações', '; '.join(escopo) or 'Nenhuma'),
        ('Custo da cobertura de faltas', _total(d)),
        ('Total incompleto', '; '.join(prejuizo.incompleto(c)) or
         ('Não' if d['total'] is not None else '—')),
        ('Informado', d['informado']), ('Estimado', d['estimado']),
        ('Faltas (turnos)', d['faltas'] if d['presencas'] else textos.SEM_DADOS),
        ('Faltas sem cobertura', d['sem_cobertura'] if d['presencas'] else textos.SEM_DADOS),
        ('Coberturas sem valor', d['sem_valor']),
        ('Atrasos', d['atrasos'] if d['presencas'] else textos.SEM_DADOS),
        ('Contra o período anterior', c['comparacao']['texto']),
    ]
    _aba(ws, ['O que', 'Valor'], _limpas(linhas))
    for n in range(2, ws.max_row + 1):
        if ws.cell(n, 1).value in ('Custo da cobertura de faltas', 'Informado', 'Estimado'):
            ws.cell(n, 2).number_format = FORMATO_REAIS

    ws = wb.create_sheet('Por causa')
    _aba(ws, ['Causa', 'Coberturas', 'Custo', 'Informado', 'Estimado', 'Sem valor'], _limpas(
        (g['rotulo'], g['coberturas'],
         g['total'] if g['total'] is not None else 'Sem valor informado',
         g['informado'], g['estimado'], g['sem_valor']) for g in c['causas']))
    _dinheiro(ws, (2, 3, 4))

    ws = wb.create_sheet('Por operação')
    _aba(ws, ['Cliente e contrato', 'Operação', 'Custo', 'Informado', 'Estimado',
              'Coberturas sem valor', 'Faltas', 'Faltas sem cobertura', 'Atrasos',
              'Dias com presença lançada', 'Valor de referência'],
         _limpas((g['grupo'], x['local'].name, _total(x), x['informado'], x['estimado'], x['sem_valor'],
           x['faltas'] if x['presencas'] else textos.SEM_DADOS,
           x['sem_cobertura'] if x['presencas'] else textos.SEM_DADOS,
           x['atrasos'] if x['presencas'] else textos.SEM_DADOS, x['dias_lancados'],
           x['local'].valor_cobertura if x['local'].valor_cobertura else 'Sem referência')
          for g in c['operacoes'] for x in g['linhas']))
    _dinheiro(ws, (2, 3, 4, 10))

    ws = wb.create_sheet('Faltas e coberturas')
    _aba(ws, ['Data', 'Operação', 'Posto', 'Quem faltou', 'Quem cobriu', 'Causa', 'Motivo',
              'Observação da presença', 'Valor', 'De onde veio o valor', 'Registrado por',
              'Registrado em'],
         _limpas((x['data'].strftime('%d/%m/%Y'), x['operacao'], x['posto'], x['faltou'],
           x['cobriu'] or 'Ninguém',
           prejuizo.rotulo_da_causa(x['causa']) if x['causa'] else '—',
           x['motivo'] or '', x['observacao'] or '',
           x['valor'] if x['valor'] is not None else prejuizo.ORIGENS[x['origem']],
           prejuizo.ORIGENS[x['origem']], x['registrado_por'] or '',
           tempo.fmt(x['registrado_em'])) for x in c['registros']))
    _dinheiro(ws, (8,))

    ws = wb.create_sheet('Saída de material')
    _aba(ws, ['Data', 'Operação', 'Material', 'Quantidade', 'Valor', 'Motivo', 'Registrado por'],
         _limpas((x['data'].strftime('%d/%m/%Y'), x['operacao'], x['material'], x['quantidade'],
                  x['valor'] if x['valor'] is not None else 'Sem preço', x['motivo'] or '',
                  x['registrado_por']) for x in c['material']['linhas']))
    _dinheiro(ws, (4,))

    saida = io.BytesIO()
    wb.save(saida)
    return saida.getvalue()
