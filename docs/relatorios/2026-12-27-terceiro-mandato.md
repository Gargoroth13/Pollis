# Terceiro mandato autônomo: relatório técnico (27 e 28 de dezembro de 2026)

Mandato: `docs/mandatos/2026-12-27-terceiro-mandato.md`. Decisões provisórias: `DECISOES_PROVISORIAS.md`. Pendências: `DECISOES_PENDENTES.md`. Simulações: `docs/simulacoes/2026-12-28-ensaios-finais.md`. Desempenho: `docs/simulacoes/desempenho.md`.

## 1. Estado inicial e final

| | Início (`main` no PR #64) | Fim |
|---|---|---|
| Sistemas do primeiro Bot Test com regra definida | Militar sem combate; escolas sem equipe; hospital sem comida; obras sem materiais; títulos recusados; governo vago parado | Todos implementados, com as lacunas fechadas por escolhas provisórias |
| Decisões do GD em aberto | P-01 a P-17 e D-04, 07, 08, 13, 18b e 19 | Nenhuma dessas travando o jogo; 41 escolhas provisórias para confirmar e 13 pendências (`DECISOES_PENDENTES.md`) |
| Testes | 2.492 | 2.616, sem falha no PostgreSQL e no SQLite |
| Decisões por segundo, 1.000 Bots, 2 núcleos | 61 | 108 |
| PRs mergeados | até o #64 | até o #75 |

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
| #74 | ensaios finais: correções, comparações e interface | `36ae3a5` |
| #75 | relatório e dados das simulações | — |

## 5. Correções e auditorias

| Severidade | Problema | Situação |
|---|---|---|
| Alta | Relatórios de ensaio contavam o dia do colapso a mais e juntavam falta de dinheiro com falta de produto | Corrigido, com errata nos relatórios antigos |
| Alta | O hospital dizia "não há comida" com comida à venda: só olhava o anúncio mais barato, mesmo que tivesse 1 unidade | Corrigido. Num ensaio, 40 de 40 pessoas ficaram internadas por mais de 30 dias por isso |
| Alta | O hospital sem ninguém servido aparecia para o Prefeito com "nada a repor" | Corrigido: quem não foi servido conta como procura |
| Alta | O imposto de vendas e de salário não era atribuído a cidade nenhuma, contra o `09` §45.5 | Corrigido (PV-40) |
| Alta | Trabalhar na obra quebrava quando o material estava anunciado no Mercado | Corrigido: a ação é recusada antes de gastar Energia |
| Alta (Bots) | Lojas com caixa cheio não compravam pão: tudo preso em ordens de compra | Corrigido no Bot. A regra do jogo não mudou |
| Alta (Bots) | Ações nunca feitas e sem alvo escondiam o que a situação pedia | Corrigido |
| Média | A auditoria de materiais acusava obras em ordem (dois casos: arquiteto e operários com o mesmo número de salário) | Corrigido |
| Média | Governante Bot quebrava a própria decisão ao tentar emitir título | Corrigido |
| Média | Deputado do cenário ocupava a cadeira 0 | Corrigido: 1 a N |
| Média | A escola particular aceitava usar material já prometido em venda | Corrigido |
| Média | A Presidência provisória continuava aberta até 10 minutos depois da posse do Presidente | Corrigido: acaba na posse |
| Baixa | A auditoria do bônus de professores acusava diferença de arredondamento | Corrigido |
| Baixa | Testes de viagem apagavam o modificador militar para os testes seguintes | Corrigido |

As 18 auditorias rodam no fim de cada ensaio. Na rodada final elas só acusaram o que os próprios choques fizeram por fora das regras (dois ensaios de estresse).

## 6. Resultados dos testes

| Momento | PostgreSQL | SQLite |
|---|---|---|
| #65 (`39a682a`) | 2.515 sem falha | 2.515 sem falha |
| #66 (`fbe3b26`) | 2.538: 2 falhas e 1 erro | 2.538: as mesmas |
| #69 (`0baabe1`) | 2.574: 1 falha | não rodou inteira |
| #71 (`6406a83`) | 2.588: 4 falhas | não rodou |
| Antes do merge de #66 a #73 (`5076b8a`) | 2.594 sem falha | 2.594 sem falha |
| Antes do merge de #74 (`36ae3a5`) | 2.616 sem falha | 2.616 sem falha |

As falhas intermediárias foram corrigidas antes de qualquer merge. No PostgreSQL 1 teste é pulado, e no SQLite 29, porque são só do outro banco. Os testes de concorrência rodam no PostgreSQL. A interface foi conferida em imagem, em 1.100 e 390 pixels de largura, com um mundo de 80 Bots.

## 7. Desempenho

| 1.000 Bots, PostgreSQL, 2 núcleos | Antes | Agora |
|---|---|---|
| Decisões por segundo, 2 processos | 61,2 | **108,1** |
| Tempo gasto ÷ tempo disponível | 1,62 | **0,81** |

Abaixo de 1, acompanha o relógio. **Essa folga não se confirmou.** No dia 28 repeti a medida quatro vezes, alternando o código antigo e o final: os dois ficaram entre 81 e 89 decisões por segundo, com razão de 0,99 a 1,09. O código final não é mais lento; a máquina virtual é que varia cerca de 20% de um dia para o outro. **Conclusão:** 1.000 Bots cabem em 2 núcleos no limite, sem margem garantida. **Não medido:** mais de 2 núcleos e um mundo de meses com 1.000 Bots.

## 8. Simulações executadas

Tudo em `docs/simulacoes/2026-12-28-ensaios-finais.md`. Em resumo:

- 40 Bots por 90 dias e 100 Bots por 70 dias, com no máximo 10 internados, sem erro e sem achado de auditoria. Os dois terminam em crise e não são sustentáveis.
- O pão subiu de R$ 16 para mais de R$ 80 em 90 dias, e o dinheiro mediano caiu de R$ 5.000 para R$ 76. O dinheiro termina nos governos.
- 13 configurações comparadas com a referência (três sementes), a maioria por 30 dias, 4 situações de estresse e populações de 250, 500 e 1.000.
- **Não alcançado:** 180 dias com 100 ou 250 Bots, e ensaio acima de 365 dias. A máquina não comporta isso numa sessão.

## 9. Decisões aprovadas aplicadas

As respostas a P-01 a P-17, D-04, D-07, D-08, D-13, D-18b e D-19 que o mandato trouxe. A coluna "Origem" de `DECISOES_PROVISORIAS.md` liga cada uma à implementação, e o `CHANGELOG_DEV.md` (2026-12-27) lista tudo por PR.

## 10. Decisões provisórias adotadas

41, em `DECISOES_PROVISORIAS.md`. Cada uma traz a origem, a regra que o GD deu, o que o Dev escolheu, onde mudar, a consequência e, quando há, uma alternativa. Para responder basta o código: "PV-08: aprovar; PV-11: rejeitar". `python manage.py provisional_values` lista todos os números.

| Bloco | Itens |
|---|---|
| Comércio e empresas | PV-01 a PV-05 |
| Dívida pública | PV-06 a PV-10 |
| Imóveis e capital | PV-11, PV-12 |
| Soldo e dinheiro inicial | PV-13, PV-14 |
| Saúde | PV-15 a PV-17 |
| Educação e profissões | PV-18 a PV-27 |
| Política | PV-28 a PV-32 |
| Obras | PV-33 |
| Militar e imposto por cidade | PV-34 a PV-40 |
| Subsídio | PV-41 |

## 11. Divergências na documentação

Em `DECISOES_PENDENTES.md`, seção final: leis do `11` que a D-14 deixava fora; "Suprimir" no `19` §19.17; destino do dinheiro das melhorias entre `02` e `19`; insumos militares sem canal de Varejo no `22`.

## 12. Pendências do Game Director

As principais, com recomendação em `DECISOES_PENDENTES.md`:

1. **Preço e circulação do dinheiro** (PV-03, PV-05, PV-41): os ensaios mostram que, como está, a comida encarece sem parar.
2. Aprovar, modificar ou rejeitar as outras escolhas provisórias.
3. Valores do cenário oficial (D-05).
4. Máquina do Bot Test (R-02) e autorização para começar (R-03).
5. IPTU, controle de aluguel, campanhas, mensagens e aluguel comercial (R-04 a R-08); hospital comprando da Indústria (R-11).

## 13. Prontidão para o Bot Test

**O sistema está pronto para ser testado; a economia ainda não está equilibrada.** Os sistemas do primeiro Bot Test com regra definida existem, passam nas auditorias e rodam por 90 dias sem erro. Se o teste começasse hoje, o provável é que os Bots empobrecessem em algumas semanas pelo encarecimento da comida. Recomendo decidir o item 1 acima, repetir 3 a 5 sementes de 60 dias com a escolha, e só então autorizar.

## 14. Ponto de retomada

- `main` com os PRs até o #75. Nenhum trabalho fora do repositório.
- Ordem: respostas em `DECISOES_PROVISORIAS.md` → aplicar (o arquivo de cada número está em "Onde muda") → ensaios com `--laws` e `--numbers` → balanceamento → `bot_benchmark` na máquina escolhida → autorização.
- Para recuperar o contexto: `AI_CONTINUITY_GUIDE.md`, seção 4.

## 15. Motivo do encerramento

Toda a implementação autorizada com regra definida está concluída e integrada. O que falta depende de decisão do GD (seção 12), e os ensaios mais longos dependem de uma máquina maior. O balanceamento definitivo, pelo próprio mandato, vem depois das suas respostas.
