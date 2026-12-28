// O que os formulários e as listas de operação têm em comum (Cliente ›
// Contrato › Operação): o campo "Contrato", a marca "de teste" e o selo dela.
import { useState } from 'react';
import type { ContratoParaEscolher } from './tipos';

export function SeloDeTeste({ selo }: { selo?: string | null }) {
  return selo ? <span className="badge text-bg-warning">{selo}</span> : null;
}

/** A caixa "de teste" (fora dos indicadores). Vai sempre no envio ("1" ou
 *  "0"): caixa desmarcada não é enviada pelo navegador, e o servidor só mexe
 *  na marca quando o campo vem. */
export function CaixaDeTeste({ id, marcada, rotulo }: { id: string; marcada?: boolean; rotulo: string }) {
  const [valor, setValor] = useState(!!marcada);
  return (
    <div className="form-check">
      <input type="hidden" name="de_teste" value={valor ? '1' : '0'} />
      <input className="form-check-input" type="checkbox" id={id} checked={valor} onChange={(ev) => setValor(ev.target.checked)} />
      <label className="form-check-label small" htmlFor={id}>{rotulo}</label>
      <div className="form-text mt-0">Fica fora dos painéis e relatórios. Nada é apagado.</div>
    </div>
  );
}

const NOVO = 'novo';

/** O contrato da operação: um dos ativos do cliente ou um novo, criado junto.
 *  Sem escolha, o servidor mantém o atual ou usa o contrato único. */
export function CampoContrato({ id, contratos, atual }: {
  id: string; contratos: ContratoParaEscolher[]; atual?: { id: number | null; nome: string | null } | number | null;
}) {
  const escolhido = typeof atual === 'object' && atual ? atual : { id: atual ?? null, nome: null };
  const [valor, setValor] = useState(escolhido.id !== null ? String(escolhido.id) : '');
  return (
    <>
      <label className="form-label small fw-semibold" htmlFor={id}>Contrato</label>
      <select className="form-select" id={id} name={valor === NOVO ? undefined : 'contrato_id'} value={valor}
        onChange={(ev) => setValor(ev.target.value)}>
        <option value="">Contrato padrão do cliente</option>
        {/* O contrato atual desativado continua à vista: salvar não muda nada. */}
        {escolhido.id !== null && !contratos.some((k) => k.id === escolhido.id) && (
          <option value={escolhido.id}>{escolhido.nome} (desativado)</option>)}
        {contratos.map((k) => <option value={k.id} key={k.id}>{k.nome}</option>)}
        <option value={NOVO}>Novo contrato…</option>
      </select>
      {valor === NOVO && (
        <input className="form-control mt-1" name="contrato_novo" aria-label="Nome do contrato novo" required maxLength={120}
          placeholder="Nome do contrato novo" />
      )}
    </>
  );
}
