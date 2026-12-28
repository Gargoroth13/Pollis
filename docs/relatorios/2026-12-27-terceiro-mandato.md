# Terceiro mandato autônomo: relatório técnico (27 e 28 de dezembro de 2026)

Mandato: `docs/mandatos/2026-12-27-terceiro-mandato.md`. Decisões provisórias: `DECISOES_PROVISORIAS.md`. Pendências: `DECISOES_PENDENTES.md`. Simulações: `docs/simulacoes/2026-12-28-ensaios-finais.md`. Desempenho: `docs/simulacoes/desempenho.md`.

## 1. Estado inicial e final

| | Início (`68ba83b^`) | Fim |
|---|---|---|
| Sistemas do primeiro Bot Test com regra definida | Militar sem combate; escolas sem equipe; hospital sem comida; obras sem materiais; títulos recusados; governo vago parado | Todos implementados, com as lacunas fechadas por escolhas provisórias |
| Decisões do GD em aberto | 17 (P-01 a P-17) e as D-04, 07, 08, 13, 18b, 19 | 0 dessas; 41 escolhas provisórias para confirmar e 10 pendências novas, 5 delas de sistemas que não existem |
| Testes | 2.492 | @TESTES@ |
| Decisões por segundo, 1.000 Bots, 2 núcleos | 61 | 108 |
| `main` | PR #64 | @MAIN@ |

## 2. Implementações concluídas

- **Comércio:** loja que vende um mínimo sozinha; preço de referência dinâmico, com proteção contra manipulação; margens por lei, categoria e produto; teto por produto; subsídio setorial; taxa de troca de produção para o Município.
- **Dívida pública:** limite pela receita de 90 dias, juros e prazo por lei, oferta pública, conflito de interesse, inadimplência com bloqueios, responsabilidade de quem contratou separada da de quem administrou.
- **Saúde:** estoque do hospital, coparticipação, compra de emergência, Estado e União como último recurso com dívida do Município, benefício de QoL pelo que foi pago.
- **Educação:** orçamento de 30 dias por escola; sete cursos com preço municipal; escola particular; quatro modelos de aprendizado; fim da fase escolar; ampliação por Construtora; administradores de empresa com permissões; arquitetos.
- **Política:** administração e Presidência provisórias; perda do cargo por inatividade com avisos; ganho de skill por cargo; cidadãos com história antes do dia zero; histórico fiscal por mandato.
- **Obras:** materiais consumidos na proporção do progresso, com soma exata e sem ciclo.
- **Militar:** ações pacíficas e violentas, combate reproduzível, comando e reforço, hospitalização, deposição, treinamento, prontidão, produção, melhorias, Requisição Especial, imposto retido por cidade.
- **Interface:** primeiros passos, avisos, faixa de preço no anúncio, nenhum formulário em JSON; cada formulário só oferece o que a pessoa pode fazer, e o bloqueio aparece uma vez por motivo.
- **Bots e ensaios:** ver as seções 5 e 8.

## 3. Sistemas parcialmente implementados

| Sistema | O que falta | Por quê |
|---|---|---|
| Requisição Especial | conversa entre as partes | o jogo não tem mensagens (R-07) |
| Aluguel | empresa como inquilina | regra não definida (R-08) |
| Leis | IPTU, controle de aluguel, campanhas | os sistemas não existem ou falta o efeito (R-04 a R-06) |
| Presidência provisória | sanção de leis | escolha provisória: só o essencial (PV-29, R-09) |

## 4. PRs e commits

| PR | Conteúdo | Ponta |
|---|---|---|
| #65 | decisões rápidas, dívida pública, preço dinâmico | `39a682a` |
| #66 | saúde e educação | `fbe3b26` |
| #67 | política | `9c952b3` |
| #68 | materiais das obras | `f6280e3` |
| #69 | militar | `0baabe1` |
| #70 | ensaios, Bots e interface | `bdb9ee8` |
| #71 | desempenho | `6406a83` |
| #72 | subsídio setorial | `b9a411e` |
| #73 | documentação | `5076b8a` |
| #74 | ensaios finais: correções, comparações e interface | @HEAD@ |

## 5. Correções e auditorias

| Severidade | Problema | Situação |
|---|---|---|
| Alta | Relatórios de ensaio contavam o dia do colapso a mais e juntavam falta de dinheiro com falta de produto | Corrigido, com errata nos relatórios antigos |
| Alta | O imposto de vendas e de salário não era atribuído a cidade nenhuma, contra o `09` §45.5 | Corrigido (PV-40) |
| Alta | Trabalhar na obra quebrava quando o material estava anunciado no Mercado | Corrigido: a ação é recusada antes de gastar Energia |
| Alta (Bots) | Lojas com caixa cheio não compravam pão: tudo preso em ordens de compra | Corrigido no Bot. A regra do jogo não mudou |
| Alta (Bots) | Ações nunca feitas e sem alvo escondiam o que a situação pedia | Corrigido |
| Média | A auditoria de materiais acusava obras em ordem (dois casos: arquiteto e operários com o mesmo número de salário) | Corrigido |
| Média | Governante Bot quebrava a própria decisão ao tentar emitir título | Corrigido |
| Média | Deputado do cenário ocupava a cadeira 0 | Corrigido: 1 a N |
| Média | A escola particular aceitava usar material já prometido em venda | Corrigido |
| Baixa | Testes de viagem apagavam o modificador militar para os testes seguintes | Corrigido |

As 18 auditorias rodam no fim de cada ensaio. @AUDIT@

