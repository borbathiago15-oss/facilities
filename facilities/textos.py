"""Os textos que se repetem em toda tela, escritos de um jeito só (teste 360,
27/12/2026). As telas em React têm a mesma regra em ``frontend/src/textos.ts``.

* ``SEM_DADOS`` — o que se escreve quando NÃO HÁ o dado (nota, média,
  percentual, tempo médio). Nunca "0,0", que é uma nota; nunca um campo vazio
  ou um "—", que não dizem se faltou dado ou se o sistema falhou. Zero só
  aparece quando o zero foi medido.
* ``plural`` — "1 aviso", "3 avisos", no lugar do "aviso(s)".
"""

SEM_DADOS = 'Sem dados'


def plural(n, um, varios, nenhum=None):
    """A contagem com a palavra no número certo. ``nenhum``: o texto do zero
    ("nenhum aviso"); sem ele, "0 avisos"."""
    n = n or 0
    if not n and nenhum is not None:
        return nenhum
    return f'{n} {um if n == 1 else varios}'


def palavra(n, um, varios):
    """Só a palavra, no número certo ("operação" / "operações")."""
    return um if n == 1 else varios


def ou_sem_dados(valor, sufixo=''):
    """O valor, ou "Sem dados" quando ele não existe (``None``, vazio ou o
    "—" antigo). Zero é dado: aparece."""
    if valor is None or valor == '' or valor == '—':
        return SEM_DADOS
    return f'{valor}{sufixo}'
