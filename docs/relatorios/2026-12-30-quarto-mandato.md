# Quarto mandato autônomo: relatório técnico (30 e 31 de dezembro de 2026)

Mandato: `docs/mandatos/2026-12-30-quarto-mandato.md`. Auditoria: `docs/auditoria/2026-12-30-economia.md`. Ensaios: `docs/simulacoes/2026-12-30-ensaios.md`. Desempenho: `docs/simulacoes/desempenho.md`. Decisões provisórias: PV-42 a PV-49 em `DECISOES_PROVISORIAS.md`. Pendências: `DECISOES_PENDENTES.md`.

## Conclusões

1. **A contabilidade fecha.** Em todos os ensaios, as fotos batem com o registro monetário ao centavo. A diferença de R$ 7.546,20 era um erro do relatório, não do jogo.
2. **A crise econômica dos relatórios anteriores era, em grande parte, defeito dos Bots.** Corrigidos, com as mesmas regras, o pão deixa de ir de R$ 19 a R$ 95 e passa a cair.
3. **O problema que resta é de renda, e aparece tarde.** Depois de uns 100 dias há comida barata e gente sem dinheiro para comprá-la: em dois ensaios de 200 dias, o trabalhador mediano ganhou cerca de R$ 1.700 e R$ 2.100 e gastou de R$ 4.600 a R$ 5.400 em comida. Isso é estrutura, não preço: ver E-01 e E-02.
4. **O Bot Test não foi iniciado** e nenhuma regra aprovada mudou.

## A. Desenvolvimento

| PR | Conteúdo |
|---|---|
| #76 | contas por setor e finalidade, ensaios retomáveis, diagnóstico econômico, auditoria |
| #77 | compra subsidiada corrigida, Bots com propósito, IPTU, reajuste de aluguel, campanha de saúde, mensagens, empresa inquilina, mercado por categoria, painel econômico |
| #78 | aprendizado e gestão dos Bots corrigidos pelos ensaios longos |
| #79 e #80 | ensaios finais, leis fixadas nas comparações, este relatório |

- **Testes:** 2.707 testes. PostgreSQL: OK, 1 pulado. SQLite: OK, 29 pulados. Rodados sobre `ca1c8be`; depois dele só mudaram documentos.
- **Migrações novas:** `properties` 0008, `legislation` 0002, `players` 0002 e o app `messaging`.
- **Defeitos do jogo corrigidos:** compra subsidiada invisível para quem tem pouco; custo público dos ensaios subestimado em 0,5% a 10%.
- **Sistemas pendentes:** R-04 a R-08 estão implementados em regra provisória. IPTU e campanha de saúde ficam desligados. R-09 foi investigado e mantido. R-10 e R-11 ficaram como o mandato pede.

## B. Auditoria econômica

**Para onde foi o dinheiro, por que a União esvaziou e quem enriqueceu** (ensaio de 90 dias com os Bots antigos; detalhes na auditoria):

- **União:** não gastou, repassou. Foram 56 repasses, R$ 5.022.385, de 5% ou 15% do caixa por vez, sem ninguém perguntar quem precisava.
- **Estado e Municípios acumularam** porque não tinham em que gastar: 31 obras abertas e nenhuma Construtora. No fim, 96% do dinheiro do país estava parado em governos.
- **O jogador mais rico** era a Dona da única padaria: R$ 188.644 de patrimônio.
- **Os trabalhadores empobreceram** porque o pão subiu cinco vezes e o salário não.

**O preço do pão.** De R$ 18,93 a R$ 94,57: margem responde por 81% da subida (74 pontos só na padaria única), salários por 33%, impostos por 3%, e o estoque comprado mais barato antes desconta 18%.

**Hoje, com os Bots corrigidos** (40 Bots, semente 1, 60 dias), um pão de R$ 9,41 na última semana paga: salários R$ 5,64; Dono R$ 1,65; impostos R$ 0,83; sobra R$ 1,29.

**Mobilidade:** baixa entre a metade de baixo e a de cima. No ensaio de 60 dias, ninguém passou de uma para a outra. No de 200 dias, 14 pessoas abriram empresa depois do começo.

## C. Bots

| | Antes | Agora |
|---|---|---|
| Pão no fim (mesmo cenário e semente) | R$ 94,57 em 90 dias | R$ 9,41 em 60 dias |
| Desnutrições por 100 pessoas-mês | 749 e 1.432 (duas sementes) | 60 e 0 |
| Pior dia de internações | 10 e 40 de 40 | 1 e 0 |
| Leis aprovadas | nenhuma | 15 e 19 |
| Modelos novos aprovados | 1 em 20, nos últimos 20 dias | 18 a 20 em 20 |

**Aprendizado contra nenhum aprendizado.** Empate, em duas sementes de 60 dias: mesma ausência de crise, mesma faixa de fome, dinheiro e reward. O que melhorou os Bots foram os hábitos de gestão, não o modelo.

**O que ainda está errado nos Bots:** abrem lojas demais (até 10 para 56 pessoas), quase não usam mensagens, e num dos ensaios de 200 dias 17 de 25 eleições não tiveram candidato.

## D. Simulações

Detalhes, sementes e tabelas em `docs/simulacoes/2026-12-30-ensaios.md`. Com os Bots finais:

| Cenário | Pedido | Feito | Resultado |
|---|---|---|---|
| 40 Bots | 90, 180 e 365 dias | 60 dias (2 sementes) e **200 dias** (2 sementes) | uma sem crise; na outra, crise passageira a partir do 134º dia, por falta de renda |
| 100 Bots, cenário completo | 90 e 180 dias | 45 dias, e 30 com renúncias e cidades esvaziadas | sem crise |
| 250 Bots | 90 e 180 dias | 12 dias | sem crise |
| 500 e 1.000 Bots | o mais longo possível | 1.000 por 6 dias; 500 não rodou | sem crise |
| Matriz A a G | cinco sementes | 45 dias; A, D, F e G com 2 sementes, B, C e E com 1 | nenhuma diferença em fome ou crise |

**Nenhuma configuração foi escolhida.** A que parecia mais promissora em 45 dias, reduzir a produtividade a um quarto, deu **crise sistêmica** no ensaio de 200 dias.

- **Probabilidade de crise com os Bots finais:** com as regras de hoje ou variações delas, 30 ensaios, nenhuma crise de comida nos primeiros 60 dias. Nos de 200 dias com as regras de hoje, uma crise passageira em dois ensaios; com produtividade menor, crise sistêmica no único feito. Um outro ensaio aparece como crise por seis feridos de uma ação de milícia. É uma contagem, não uma estimativa: são poucas sementes e a maioria dos ensaios dura 45 dias.
- **Limites:** os maiores foram 250 Bots por 12 dias e 1.000 Bots por 6. Não houve 90, 180 e 365 dias para todos os tamanhos pedidos, nem cinco sementes em toda comparação: a máquina tem 2 núcleos.

## E. Recomendações de balanceamento

**Medido** quer dizer visto nos ensaios; **hipótese**, que ainda precisa de ensaio. Nenhum valor abaixo está aplicado.

| Item | Recomendação | Base |
|---|---|---|
| Capital inicial | manter R$ 5.000 | medido: basta para começar com qualquer tamanho testado. Mais dinheiro só adia a falta de renda (hipótese) |
| Salários | subir com a skill, junto com a E-03 | medido: a R$ 25 por Trabalhar a folha cobre a comida em 45 dias, mas a loja perde R$ 23 mil. Hipótese: ligado à skill, sobe conforme a empresa pode pagar |
| Produtividade | **não reduzir** | medido: a um quarto, melhora 45 dias e leva a crise sistêmica em 200 |
| Preços e margens | não mexer no teto (4×) nem na margem (80%) agora | medido: 2,5× e 25% não mudaram nada com os Bots atuais |
| Subsídio de alimentos | deixar em 0% e guardar como socorro | medido: 50% custa cerca de R$ 19 por pessoa por dia e não era necessário para evitar crise |
| Impostos | manter; IPTU desligado | medido: a 1% ao ano, o IPTU rendeu R$ 43 a duas cidades na primeira cobrança |
| Dotação dos governos | reduzir a da União ou dar a ela em que gastar | medido: de 94% a 98% dos R$ 5 milhões continuavam parados depois de 200 dias, com gente internada por fome |
| População inicial | 100 a 250, com o resto chegando aos poucos | medido: 100 e 250 passaram pela primeira semana. A entrada de 24 pessoas ao longo de 200 dias não desestabilizou nada |
| Empresas por etapa | duas de cada, com materiais e uma Construtora | medido: as obras públicas só saem com a Construtora. O efeito de duas contra uma no preço não foi medido |
| Estoque inicial | manter 2 dias na cadeia e a cesta de 8 pães | medido: a comida em reserva chega ao ponto mais baixo entre o 4º e o 6º dia, na maioria dos ensaios; não diminuir |

## F. Pendências do Game Director

Estrutura (sem elas, nenhum número resolve):

1. **E-01:** de onde vem a renda de quem não tem empresa nem cargo.
2. **E-02:** se o salário acompanha a skill.
3. **E-03:** uma referência de preço só para atacado e varejo.
4. **E-04:** não existe ação para mudar o salário de quem já está empregado.
5. **R-09:** uma lei aprovada pode esperar sem fim por um Presidente.

Balanceamento: D-05 (cenário oficial) e R-01 (confirmar PV-01 a PV-49). Máquina e autorização: R-02 e R-03.

## G. Próxima sessão

- **Continuar os ensaios:** em qualquer máquina com o repositório, `python manage.py bot_rehearsal --keep PASTA …` começa e `python manage.py bot_resume PASTA --days N` continua.
- **Mundos guardados:** os pontos de retomada dos ensaios desta sessão ficam só no ambiente de trabalho, que é temporário. O que fica no GitHub são os números (`docs/simulacoes/dados/ensaios-2026-12-30.json`) e os parâmetros exatos de cada ensaio, que o refazem.
- **Trabalho que resta, em ordem:**
  1. Depois da resposta à E-01 e à E-02, medir de novo por **200 dias**: em 45 a pior opção pareceu a melhor.
  2. Mais sementes na configuração escolhida (hoje são uma ou duas por configuração). Ficaram na fila, sem rodar: A nas sementes 3 a 5, D na 3, histórico de 14 dias, variação diária de 2%, subsídio condicionado ao caixa da União, salário de R$ 25 na semente 2 e 500 Bots.
  3. 250 e 1.000 Bots por 30 dias ou mais, na máquina do Bot Test.
  4. Bots: abrir menos lojas, candidatar-se a eleições sem candidato, vender terreno quando falta comida.
- **Branches:** `main` tem tudo. Não há PR aberto.
- **Por que a sessão terminou:** o que falta medir depende das respostas à E-01, à E-02 e à E-03, ou de uma máquina maior. Os ensaios que ficaram na fila repetem configurações que já não mostraram diferença.
