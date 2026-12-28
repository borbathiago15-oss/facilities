// As duas vistas do painel: as notas (o que foi cumprido) e o "Prejuízo e
// causa" (quanto custou cobrir as faltas). O período vai junto na troca.
import { Ir } from '../cadastros/comum';

export function AbasDoPainel({ ativa, de, ate }: { ativa: 'notas' | 'prejuizo'; de: string; ate: string }) {
  const busca = `?de=${de}&ate=${ate}`;
  return (
    <ul className="nav nav-tabs mb-3">
      <li className="nav-item">
        <Ir className={`nav-link${ativa === 'notas' ? ' active' : ''}`} aria-current={ativa === 'notas' ? 'page' : undefined} href={`/novo/painel${busca}`}>Notas</Ir>
      </li>
      <li className="nav-item">
        <Ir className={`nav-link${ativa === 'prejuizo' ? ' active' : ''}`} aria-current={ativa === 'prejuizo' ? 'page' : undefined} href={`/novo/painel/prejuizo${busca}`}>Prejuízo e causa</Ir>
      </li>
    </ul>
  );
}
