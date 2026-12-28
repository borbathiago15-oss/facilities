// As regras da tela "Meu turno", sem tela: a situação de cada tarefa AGORA,
// a próxima da rota, o que falta no checklist. As mesmas da tela antiga
// (static/js/rotas-turno.js); ``agora`` e as marcas do aparelho entram por
// parâmetro, para os testes.
import { diaDe, diaRelativo, eHoje, hojeEmBrasilia } from '../../datas';
import { juntar, semRepetir, SEPARADOR } from '../../nomes';
import { plural } from '../../textos';
import type { DadosDoTurno, ItemDoChecklist, LocalDaCarteira, Chegada, Tarefa, Troca, Versao } from './tipos';
import type { Operador } from '../operador';

export type Situacao = { cod: string; rotulo: string };
/** As tarefas que este aparelho já guardou/enviou: id → rótulo. */
export type Feitas = Record<string, string>;

// ── As chaves do aparelho: as MESMAS da tela antiga, para as duas telas
// conviverem no mesmo celular. ───────────────────────────────────────────
export const chaveFeitas = (usuario: number) => `trino-turno-feitas-${usuario}`;
export const chaveChegada = (usuario: number | string) => `trino-turno-chegada-${usuario}`;
export const chaveTroca = (usuario: number) => `trino-turno-troca-${usuario}`;
// O motivo escolhido antes de ir ler o QR da outra área vale por 30 min.
export const VALIDADE_TROCA_MS = 30 * 60000;

export function lerJson<T = Record<string, unknown>>(chave: string): T {
  try { return JSON.parse(localStorage.getItem(chave) || '{}'); } catch { return {} as T; }
}
export function gravarJson(chave: string, v: unknown) {
  try { localStorage.setItem(chave, JSON.stringify(v)); } catch { /* aparelho sem espaço */ }
}
export function feitasNoAparelho(usuario: number): Feitas { return lerJson<Feitas>(chaveFeitas(usuario)); }
export function marcarFeita(usuario: number, id: number, rotulo: string) {
  const f = feitasNoAparelho(usuario);
  f[id] = rotulo;
  gravarJson(chaveFeitas(usuario), f);
}
export function desmarcarFeita(usuario: number, id: number) {
  const f = feitasNoAparelho(usuario);
  if (!(id in f)) return;
  delete f[id];
  gravarJson(chaveFeitas(usuario), f);
}
/** O servidor é a verdade: tarefa que ele já registrou perde a marca local
 * ("guardada" ou "enviada"). */
export function apagarMarcasVencidas(dados: DadosDoTurno) {
  dados.tarefas.forEach((t) => { if (t.status !== 'prevista') desmarcarFeita(dados.usuario, t.id); });
}

export function lerTroca(usuario: number, agora = Date.now()): Troca | null {
  try {
    const t = JSON.parse(sessionStorage.getItem(chaveTroca(usuario)) || 'null');
    return t && agora - t.em < VALIDADE_TROCA_MS ? t : null;
  } catch { return null; }
}
export function guardarTroca(usuario: number, t: Troca) {
  try { sessionStorage.setItem(chaveTroca(usuario), JSON.stringify(t)); } catch { /* sem espaço */ }
}
export function limparTroca(usuario: number) {
  try { sessionStorage.removeItem(chaveTroca(usuario)); } catch { /* nada a fazer */ }
}

// ── Horas ───────────────────────────────────────────────────────────────
// A hora e o dia que a tela escreve são os de BRASÍLIA, como em todo o
// sistema — não os do fuso do aparelho (teste 360, 27/12/2026: o celular
// com o fuso de outro estado escrevia a chegada com uma hora de diferença, e
// "hoje" virava à meia-noite do aparelho).
const HORA_DE_BRASILIA = new Intl.DateTimeFormat('pt-BR', {
  timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
/** ``HH:MM`` de Brasília de um instante ISO; sem ele, de agora. */
export function hora(iso?: string | null) {
  const d = iso ? new Date(iso) : new Date();
  return Number.isNaN(d.getTime()) ? '' : HORA_DE_BRASILIA.format(d);
}
/** O dia de hoje em Brasília, "aaaa-mm-dd" (`datas.ts`). O nome é o da tela
 * antiga; o dia nunca foi para ser o do fuso do aparelho. */
export function hojeLocal(d = new Date()) {
  return hojeEmBrasilia(d);
}
/** A partir de quando a tarefa pode ser feita (o previsto menos a tolerância). */
export function desdeQuando(t: Tarefa) {
  return hora(new Date(Date.parse(t.previsto) - t.tolerancia * 60000).toISOString());
}

// ── Locais e chegada ────────────────────────────────────────────────────
export function localDe(dados: DadosDoTurno, id: number | string | null | undefined) {
  return (dados.locais || []).filter((l) => String(l.id) === String(id))[0] || null;
}
// A chegada guardada no aparelho (sem sinal) vale pelo TURNO, não só até a
// meia-noite: quem chegou às 22h no turno da noite continua "chegado" à 1h.
export const VALIDADE_CHEGADA_MS = 12 * 60 * 60000;

/** A chegada no local: a do servidor, ou a guardada no aparelho (sem sinal)
 * hoje — ou ontem, há menos de ``VALIDADE_CHEGADA_MS`` (o turno que vira a
 * noite). ``agora``: para o teste. */
export function chegadaDe(usuario: number | string, local: LocalDaCarteira | null,
                          agora = Date.now()): Chegada | null {
  if (!local) return null;
  if (local.chegada) return local.chegada;
  const m = lerJson<Record<string, Chegada>>(chaveChegada(usuario))[local.id];
  if (!m) return null;
  if (m.data === hojeEmBrasilia(new Date(agora))) return m;
  return typeof m.em === 'number' && agora - m.em >= 0 && agora - m.em < VALIDADE_CHEGADA_MS ? m : null;
}
/** A chegada confirmada SEM SINAL: fica marcada no aparelho como guardada —
 * a tela diz que ainda não foi confirmada, até o servidor registrá-la. */
export function marcarChegadaLocal(usuario: number | string, localId: number, h: string, agora = Date.now()) {
  const c = lerJson<Record<string, Chegada>>(chaveChegada(usuario));
  c[localId] = { hora: h, data: hojeEmBrasilia(new Date(agora)), em: agora, guardada: true };
  gravarJson(chaveChegada(usuario), c);
}
/** O servidor recusou a chegada que estava só no aparelho: a marca sai, e a
 * pessoa volta a ter de confirmar. */
export function desmarcarChegadaLocal(usuario: number | string, localId: number) {
  const c = lerJson<Record<string, Chegada>>(chaveChegada(usuario));
  delete c[localId];
  gravarJson(chaveChegada(usuario), c);
}
/** "às 07:02" — ou "ontem às 22:05", quando a chegada guardada não é de hoje
 * (a do servidor traz só a hora). */
export function quandoChegou(ch: Chegada, agora = new Date()): string {
  const dia = ch.data ? diaRelativo(ch.data, agora) : 'hoje';
  return dia && dia !== 'hoje' ? `${dia} às ${ch.hora}` : `às ${ch.hora}`;
}
export function exigeChegada(usuario: number | string, local: LocalDaCarteira | null) {
  return !!(local && local.entrada && !chegadaDe(usuario, local));
}

// ── A situação de cada tarefa AGORA (a do servidor envelhece com a tela aberta)
export function situacao(t: Tarefa, situacoes: Record<string, string>, feitas: Feitas,
                         agora = Date.now()): Situacao {
  if (t.status !== 'prevista') return { cod: t.status, rotulo: situacoes[t.status] };
  const guardada = feitas[t.id];
  if (guardada) return { cod: 'guardada', rotulo: guardada };
  const prev = Date.parse(t.previsto);
  const tol = t.tolerancia * 60000;
  if (agora < prev - tol) return { cod: 'prevista', rotulo: 'Prevista' };
  if (agora <= prev + tol) return { cod: 'no_horario', rotulo: 'No horário' };
  if (agora > Date.parse(t.fim_turno)) return { cod: 'perdida', rotulo: 'Turno encerrado' };
  return { cod: 'atrasada', rotulo: 'Atrasada' };
}

// ── O celular compartilhado ─────────────────────────────────────────────
/** A quem pertence a chegada neste aparelho: à pessoa que o assumiu naquela
 * operação ou, sem ninguém escolhido, à conta. */
export function donoDaChegada(usuario: number, op: Operador | null, localId: number): number | string {
  return op && op.local_id === localId ? `${usuario}-${op.chave}` : usuario;
}
/** Os dados da tela vistos por quem assumiu o aparelho: "Sua" é a tarefa da
 * rota assumida, e a chegada é a da pessoa (não a da conta). Os registros já
 * feitos não mudam. */
export function comOperador(dados: DadosDoTurno, op: Operador | null): DadosDoTurno {
  if (!op) return dados;
  return {
    ...dados,
    // Na operação assumida a lista é SÓ a da pessoa: sem tarefa dela, não
    // aparecem as de outro turno no lugar.
    operando_local: op.local_id,
    preventivas: (dados.preventivas || []).map((x) => (dados.pontos[x.ponto]?.local_id !== op.local_id ? x : {
      ...x, minha: !!op.user_id && x.responsavel_id === op.user_id,
    })),
    tarefas: dados.tarefas.map((t) => (t.local_id !== op.local_id ? t : {
      ...t,
      minha: op.rota_id ? t.rota_id === op.rota_id
        : op.user_id ? t.user_id === op.user_id : t.funcionario_id === op.funcionario_id,
    })),
    locais: dados.locais.map((l) => (l.id !== op.local_id ? l : {
      ...l, chegada: l.chegadas_operadores?.[op.chave] ?? null,
    })),
    ocorrencias: (dados.ocorrencias || []).map((o) => (dados.pontos[o.ponto]?.local_id !== op.local_id ? o : {
      ...o, minha: !!op.user_id && o.responsavel_id === op.user_id,
    })),
  };
}

/** As regras que dependem dos dados da tela, do aparelho e da hora. */
export function regrasDoTurno(dados: DadosDoTurno, agora = () => Date.now()) {
  const feitas = () => feitasNoAparelho(dados.usuario);
  const sit = (t: Tarefa) => situacao(t, dados.situacoes, feitas(), agora());
  const podeFazer = (t: Tarefa) => { const s = sit(t).cod; return s === 'no_horario' || s === 'atrasada'; };
  const emAberto = (t: Tarefa) => {
    const s = sit(t).cod;
    return s === 'prevista' || s === 'no_horario' || s === 'atrasada';
  };
  const porHora = (a: Tarefa, b: Tarefa) => Date.parse(a.previsto) - Date.parse(b.previsto);
  const operando = (localId: number | string) => String(dados.operando_local ?? '') === String(localId);
  const tarefasDoLocal = (localId: number | string) =>
    dados.tarefas.filter((t) => String(t.local_id) === String(localId)).sort(porHora);
  return {
    situacao: sit,
    podeFazer,
    emAberto,
    tarefasDoLocal,
    /** Só as minhas tarefas (27/10/2026); as dos colegas, num toque. Sem
     * nenhuma minha no local (o supervisor), todas. */
    tarefasVisiveis(localId: number | string, verColegas: boolean) {
      const doLocal = tarefasDoLocal(localId);
      const minhas = doLocal.filter((t) => t.minha);
      // No celular compartilhado, quem assumiu não vê o turno dos outros
      // como se fosse o dele: as dos colegas, só num toque.
      const soMinhas = operando(localId) || minhas.length > 0;
      return { lista: soMinhas && !verColegas ? minhas : doLocal, minhas: minhas.length,
               todas: doLocal.length };
    },
    /** A próxima da rota depois de ``feita``: a atrasada ou a da hora
     * primeiro, senão a primeira que ainda vai chegar. */
    proximaTarefa(localId: number | string, feita: Tarefa | null): Tarefa | null {
      const abertas = tarefasDoLocal(localId).filter((t) => emAberto(t) && (!feita || t.id !== feita.id)
        && (!operando(localId) || t.minha));
      return abertas.filter(podeFazer)[0] || abertas[0] || null;
    },
    /** A tarefa da hora neste ponto, se é desta pessoa (ou sem dono): abre
     * direto no checklist. A de outra pessoa fica na tela do ponto. */
    tarefaDaHora(codigo: string): Tarefa | undefined {
      return dados.tarefas.filter((t) => t.ponto === codigo && podeFazer(t) && (t.minha || !t.escalado))
        .sort((a, b) => Number(b.minha) - Number(a.minha) || porHora(a, b))[0];
    },
    /** A próxima tarefa ainda fora da janela do horário neste ponto (desta
     * pessoa ou sem dono): a que "adiantar" conclui. */
    tarefaParaAdiantar(codigo: string): Tarefa | null {
      return dados.tarefas.filter((t) => t.ponto === codigo && sit(t).cod === 'prevista' && !feitas()[t.id] &&
        (t.minha || !t.escalado)).sort(porHora)[0] || null;
    },
  };
}
export type RegrasDoTurno = ReturnType<typeof regrasDoTurno>;

// ── Os textos da tela, de um jeito só ───────────────────────────────────
/** Onde é a tarefa (ou o aviso), numa linha e sem repetir nome: no cadastro
 * simplificado a área e o ponto têm o mesmo nome ("Banheiro 01 · Banheiro
 * 01"). Com ``onde`` pronto do servidor, é ele. */
export function ondeDe(x: { onde?: string | null; ambiente?: string | null; ponto_nome?: string | null }): string {
  return x.onde ? juntar(x.onde) : juntar(x.ambiente, x.ponto_nome);
}
/** O complemento do título de um ponto (área e operação), sem o que o
 * título já diz. */
export function ondeDoPonto(p: { nome?: string | null; ambiente?: string | null; local?: string | null }): string {
  return semRepetir(p.nome, p.ambiente, p.local);
}
/** Informações diferentes numa linha (a hora, o prazo, quem está escalado),
 * com o separador único e sem pedaço vazio. Nome de lugar passa por
 * ``ondeDe``/``juntar`` antes de entrar aqui. */
export function linha(...partes: (string | null | undefined | false)[]): string {
  return partes.filter((p): p is string => !!p && !!p.trim()).join(SEPARADOR);
}
/** O que dizer do chamado que nasceu de uma tarefa "não realizada": o número
 * e QUEM ficou responsável — ou que ficou sem responsável, e em que fila
 * (nenhum chamado nasce "de ninguém" em silêncio). ``x``: a resposta do
 * servidor; devolve '' quando não houve chamado. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function fraseDoChamado(x: Record<string, any> | null | undefined): string {
  if (!x) return '';
  const ch = x.chamado && typeof x.chamado === 'object' ? x.chamado : {};
  if (!(ch.id ?? x.chamado_id) && !ch.numero) return '';
  const numero = ch.numero ? ` ${ch.numero}` : '';
  const acomp = ch.acompanhamento ?? x.acompanhamento;
  const resp = acomp?.responsavel ?? ch.responsavel ?? x.responsavel;
  const fila = ch.fila_rotulo ?? x.fila_rotulo ?? ch.fila ?? x.fila;
  let nome: string | null = null;
  let regra = '';
  if (typeof resp === 'string') nome = resp.trim() || null;
  else if (resp && typeof resp === 'object' && resp.atribuido !== false) {
    nome = resp.nome || resp.rotulo || null;
    regra = resp.regra ? ` (${resp.regra})` : '';
  }
  if (nome) return `Chamado${numero} aberto. Responsável: ${nome}${regra}.`;
  if (resp !== undefined || fila) {
    return `Chamado${numero} aberto, ainda SEM responsável${fila ? `: está na fila ${fila}` : ''}. ` +
      'A gestão foi avisada para atribuir.';
  }
  return `Chamado${numero} aberto. Veja em Chamados quem ficou responsável.`;
}
/** A hora da tarefa — com o dia, quando ela NÃO é de hoje em Brasília (o
 * turno que começou ontem; a cópia de outro dia aberta sem sinal). */
export function horaComDia(t: Pick<Tarefa, 'hora' | 'previsto'>, agora = new Date()): string {
  if (!t.previsto || eHoje(t.previsto, agora)) return t.hora;
  const dia = diaRelativo(t.previsto, agora);
  return dia ? `${dia}, ${t.hora}` : t.hora;
}
/** Todas as tarefas da lista são de hoje (em Brasília)? Só então a tela
 * escreve "Tarefas de hoje". */
export function todasDeHoje(tarefas: Pick<Tarefa, 'previsto'>[], agora = new Date()): boolean {
  return tarefas.every((t) => !t.previsto || eHoje(t.previsto, agora));
}
/** De que dia são os dados da tela: "hoje" enquanto o dia em que o servidor
 * os mandou (``dados.agora``) for o de hoje; senão "ontem" ou "em
 * dd/mm/aaaa" — a cópia guardada aberta no dia seguinte não diz "hoje". */
export function diaDosDados(dados: Pick<DadosDoTurno, 'agora'>, agora = new Date()): string {
  const dia = dados.agora ? diaDe(dados.agora) : '';
  if (!dia || dia === hojeEmBrasilia(agora)) return 'hoje';
  const relativo = diaRelativo(dia, agora);
  return relativo === 'ontem' || relativo === 'amanhã' ? relativo : `em ${relativo}`;
}
/** "2 de 4 tarefas por fazer" / "Nenhuma tarefa da rota hoje". ``dia``: o de
 * ``diaDosDados``. Sem tarefa prevista não há "0 de 0". */
export function resumoDasTarefas(abertas: number, total: number, dia = 'hoje'): string {
  if (!total) return `Nenhuma tarefa da rota ${dia}`;
  return `${abertas} de ${plural(total, 'tarefa', 'tarefas')} por fazer`;
}
/** O número como se escreve em português: "1,5", não "1.5". */
export function numeroBr(n: number | string | null | undefined): string {
  return n === null || n === undefined ? '' : String(n).replace('.', ',');
}
/** "Aceitável: de 1 até 3", "Aceitável: a partir de 2", "Aceitável: até 9"
 * — ou null, sem limite nenhum. */
export function faixaAceitavel(minimo: number | string | null | undefined,
                               maximo: number | string | null | undefined): string | null {
  const tem = (v: unknown) => v !== null && v !== undefined && v !== '';
  if (!tem(minimo) && !tem(maximo)) return null;
  if (tem(minimo) && tem(maximo)) return `Aceitável: de ${numeroBr(minimo)} até ${numeroBr(maximo)}`;
  return tem(minimo) ? `Aceitável: a partir de ${numeroBr(minimo)}` : `Aceitável: até ${numeroBr(maximo)}`;
}

/** Os checklists (versões) de uma lista de ids, sem os que não vieram. */
export function versoesDe(dados: DadosDoTurno, ids: number[] | undefined): Versao[] {
  return (ids || []).map((vid) => dados.versoes[vid]).filter(Boolean);
}

// ── O checklist ─────────────────────────────────────────────────────────
/** A resposta "boa" de um item de marcar (o check verde). */
export function respostaFeito(it: ItemDoChecklist) {
  if (it.tipo === 'conforme') return 'conforme';
  return it.problema_se === 'sim' ? 'nao' : 'sim';
}
export function ehDeMarcar(it: ItemDoChecklist) { return it.tipo === 'sim_nao' || it.tipo === 'conforme'; }

export type EstadoDoChecklist = {
  respostas: Record<string, string>;
  fotos: Record<string, File | null>;
};

/** O item aparece? (a condição "mostrar se" de outro item) */
export function visivel(it: ItemDoChecklist, respostas: Record<string, string>) {
  const se = it.mostrar_se;
  if (!se) return true;
  return String(respostas[se.codigo] || '').toLowerCase() === String(se.valor || '').toLowerCase();
}

/** O que ainda falta para o "Pronto", na ordem da tela. */
export function faltantes(versao: Versao, e: EstadoDoChecklist) {
  const lista: string[] = [];
  if (versao.foto_antes && !e.fotos.antes) lista.push('a foto do antes');
  let n = 0;
  versao.itens.forEach((it) => {
    if (!visivel(it, e.respostas)) return;
    const r = String(e.respostas[it.codigo] || '').trim();
    if (!r) { n += 1; return; }
    if (it.exige_foto && r !== 'nao_feito' && !e.fotos['item:' + it.codigo]) n += 1;
  });
  if (n) lista.push(plural(n, 'item', 'itens'));
  if (versao.foto_depois && !e.fotos.depois) lista.push('a foto do depois');
  return lista;
}

/** "Faltam a foto do antes, 2 itens e a foto do depois" / "Tudo respondido." */
export function fraseDoQueFalta(f: string[]) {
  if (!f.length) return 'Tudo respondido.';
  const frase = f.length > 1 ? f.slice(0, -1).join(', ') + ' e ' + f[f.length - 1] : f[0];
  return 'Falta' + (f.length > 1 || /itens/.test(f[0]) ? 'm ' : ' ') + frase;
}
