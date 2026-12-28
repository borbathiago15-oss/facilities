import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { CampoBusca, LISTA_LONGA, SemResultado, acha, useBusca } from './Busca';

describe('busca das listas longas', () => {
  it('acha sem olhar maiúsculas, acentos nem ordem das palavras', () => {
    expect(acha(['GL Armazém 1', 'Grupo GL'], 'armazem 1')).toBe(true);
    expect(acha(['GL Armazém 1', 'Grupo GL'], 'GRUPO armazém')).toBe(true);
    expect(acha(['GL Armazém 1'], 'swap')).toBe(false);
    expect(acha(['GL Armazém 1', null, undefined, 7], '7')).toBe(true);
    expect(acha(['GL Armazém 1'], '   ')).toBe(true);
  });

  function Lista({ nomes }: { nomes: string[] }) {
    const { busca, setBusca, achados } = useBusca(nomes, (n) => [n]);
    return (
      <div>
        <CampoBusca id="busca-teste" rotulo="Buscar operação" dica="Nome" busca={busca} aoMudar={setBusca}
          achados={achados.length} total={nomes.length} um="operação" varios="operações" />
        {achados.length === 0 && busca.trim()
          ? <SemResultado busca={busca} dica="nome" limpar={() => setBusca('')} />
          : <ul>{achados.map((n) => <li key={n}>{n}</li>)}</ul>}
      </div>
    );
  }

  it('lista curta não ganha o campo; lista longa ganha, com o contador', () => {
    const { unmount } = render(<Lista nomes={['Armazém 1', 'Swap']} />);
    expect(screen.queryByLabelText('Buscar operação')).toBeNull();
    unmount();
    const muitos = Array.from({ length: LISTA_LONGA + 2 }, (_, i) => `Armazém ${i + 1}`);
    render(<Lista nomes={muitos} />);
    const campo = screen.getByLabelText('Buscar operação');
    expect(screen.getByTestId('busca-teste-achados').textContent).toBe(`${muitos.length} operações`);
    fireEvent.change(campo, { target: { value: 'armazem 10' } });
    expect(screen.getByTestId('busca-teste-achados').textContent).toBe(`1 de ${muitos.length} operações`);
    expect(screen.getAllByRole('listitem')).toHaveLength(1);
  });

  it('vazio por causa da busca diz isso e deixa limpar', () => {
    const muitos = Array.from({ length: LISTA_LONGA }, (_, i) => `Armazém ${i + 1}`);
    render(<Lista nomes={muitos} />);
    fireEvent.change(screen.getByLabelText('Buscar operação'), { target: { value: 'hospital' } });
    expect(screen.getByTestId('busca-sem-resultado').textContent).toContain('Nada encontrado com “hospital”');
    fireEvent.click(screen.getByRole('button', { name: 'Limpar a busca' }));
    expect(screen.getAllByRole('listitem')).toHaveLength(muitos.length);
  });
});
