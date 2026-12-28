// "Quem está operando": o celular é do armazém e passa de um turno para o
// outro. Quem pega escolhe o próprio nome e a rota/turno, sem sair do
// aplicativo — e os registros passam a sair no nome escolhido. Abre também sem
// sinal, com a lista guardada no aparelho.
import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';
import { chamar, type Eu } from '../api';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { SEPARADOR } from '../nomes';
import { CascaCampo } from './CascaCampo';
import {
  assumir, voltarParaAConta, useOperador, type ListaDeOperadores, type LocalDosOperadores,
} from './operador';
import type { LinksDoCampo } from './tipos';

function Escolha({ conta, local }: { conta: number; local: LocalDosOperadores }) {
  const op = useOperador(conta);
  const navegar = useNavigate();
  const { busca, setBusca, achados } = useBusca(local.pessoas, (p) => [p.nome, p.funcao]);
  const [chave, setChave] = useState('');
  const [rotaId, setRotaId] = useState(local.rotas.length === 1 ? local.rotas[0].id : 0);
  const [erro, setErro] = useState('');
  const [enviando, setEnviando] = useState(false);
  const pessoa = local.pessoas.find((p) => p.chave === chave);
  const rota = local.rotas.find((r) => r.id === rotaId) ?? null;

  async function confirmar() {
    if (!pessoa) { setErro('Toque no seu nome.'); return; }
    if (local.rotas.length && !rota) { setErro('Escolha a rota e o turno.'); return; }
    setEnviando(true);
    setErro('');
    try {
      await assumir(conta, local, pessoa, rota);
      navegar(`/app/turno?local=${local.id}`);
    } catch (e) {
      setErro((e as Error).message);
      setEnviando(false);
    }
  }

  if (!local.pessoas.length) {
    return (
      <div className="fc-cartao fc-vazio">
        Ninguém cadastrado na equipe desta operação. Peça ao encarregado para cadastrar os nomes em Equipe
        (não precisa de login).
      </div>
    );
  }
  return (
    <form onSubmit={(ev) => { ev.preventDefault(); void confirmar(); }}>
      <fieldset className="fc-cartao mb-3">
        <legend className="h6 fw-bold">1. Seu nome</legend>
        <CampoBusca id="busca-operador" rotulo="Buscar nome" dica="Nome ou função" busca={busca} aoMudar={setBusca}
          achados={achados.length} total={local.pessoas.length} um="pessoa" varios="pessoas" />
        {achados.length === 0 && busca.trim() ? (
          <SemResultado busca={busca} dica="o nome ou a função" limpar={() => setBusca('')} />
        ) : achados.map((p) => (
          <label className="d-flex gap-2 align-items-center border rounded p-2 mb-1" key={p.chave}>
            <input type="radio" className="form-check-input m-0" name="pessoa" value={p.chave}
              checked={chave === p.chave} onChange={() => setChave(p.chave)}
              disabled={op?.local_id === local.id && op.chave === p.chave && !local.rotas.length} />
            <span className="text-break">
              <span className="fw-semibold">{p.nome}</span>
              <span className="small text-muted d-block">{p.funcao}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {local.rotas.length > 0 && (
        <fieldset className="fc-cartao mb-3">
          <legend className="h6 fw-bold">2. Rota e turno</legend>
          {local.rotas.map((r) => (
            <label className="d-flex gap-2 align-items-center border rounded p-2 mb-1" key={r.id}>
              <input type="radio" className="form-check-input m-0" name="rota" value={r.id}
                checked={rotaId === r.id} onChange={() => setRotaId(r.id)} />
              <span className="text-break">
                <span className="fw-semibold">{r.nome}</span>
                <span className="small text-muted d-block">
                  {[r.turno, `${r.inicio} às ${r.fim}`].filter(Boolean).join(SEPARADOR)}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {erro && <div className="alert alert-warning" role="alert">{erro}</div>}
      <button type="submit" className="btn btn-primary btn-lg w-100 fc-app-acao" disabled={enviando}>
        {enviando ? 'Registrando…' : pessoa ? `Assumir o celular: ${pessoa.nome}` : 'Assumir o celular'}
      </button>
    </form>
  );
}

function Operador({ conta }: { conta: number }) {
  const q = useQuery({
    queryKey: ['campo', 'operadores'],
    queryFn: () => chamar<ListaDeOperadores>('/campo/operadores'),
    refetchOnReconnect: false,
  });
  const op = useOperador(conta);
  const navegar = useNavigate();
  const [localId, setLocalId] = useState<number | null>(null);
  const locais = q.data?.locais ?? [];
  const local = locais.find((l) => l.id === (localId ?? op?.local_id)) ?? locais[0];

  return (
    <>
      <h1 className="fc-titulo">Quem está operando</h1>
      <p className="fc-sub">
        Pegou o celular? Toque no seu nome e na sua rota. O que você registrar sai no seu nome; o que já foi
        registrado não muda.
      </p>
      {op && (
        <div className="alert alert-info" data-testid="operador-atual">
          <div className="text-break">
            Agora: <b>{op.nome}</b>{op.rota ? `, na rota ${op.rota}` : ''} ({op.local}).
          </div>
          <button type="button" className="btn btn-outline-primary btn-sm mt-2 bg-white"
            onClick={() => { void voltarParaAConta(conta); navegar('/app'); }}>
            Deixar de operar como {op.nome}
          </button>
        </div>
      )}
      {q.isPending && <p role="status">Carregando os nomes…</p>}
      {q.isError && (
        <div className="fc-cartao" role="alert">
          <p>{q.error.message}</p>
          <p className="small">Sem sinal, a lista só abre se este aparelho já a tiver carregado antes.</p>
          <button className="btn btn-primary" type="button" onClick={() => q.refetch()}>Tentar de novo</button>
        </div>
      )}
      {q.data && !local && (
        <div className="fc-cartao fc-vazio">Este acesso não registra no posto de nenhuma operação.</div>
      )}
      {locais.length > 1 && (
        <div className="mb-3">
          <label className="form-label fw-semibold" htmlFor="operador-local">Operação</label>
          <select className="form-select" id="operador-local" value={local?.id}
            onChange={(ev) => setLocalId(Number(ev.target.value))}>
            {locais.map((l) => <option value={l.id} key={l.id}>{l.nome}</option>)}
          </select>
        </div>
      )}
      {local && <Escolha conta={conta} local={local} key={local.id} />}
    </>
  );
}

export function PaginaOperador({ eu }: { eu: Eu }) {
  const links = useQuery({ queryKey: ['campo', 'links'], queryFn: () => chamar<LinksDoCampo>('/campo/links') });
  return (
    <CascaCampo eu={eu} links={links.data ?? null}>
      <Operador conta={eu.id} />
    </CascaCampo>
  );
}
