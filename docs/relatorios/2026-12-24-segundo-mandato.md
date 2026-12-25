# Segundo mandato autônomo: relatório técnico (24 e 25 de dezembro de 2026)

Mandato do Game Director de 2026-12-24. Decisões registradas em `CHANGELOG_DEV.md`; pendências em `DECISOES_PENDENTES.md`; ensaios em `docs/simulacoes/2026-12-25-ensaios.md`; desempenho em `docs/simulacoes/desempenho.md`; auditoria em `docs/auditoria/2026-12-24-conformidade-39-48.md`.

## A. Resumo executivo

- **Estado inicial:** `main` em `f6dcd82` (PR #48). Os ensaios paravam no primeiro dia, com todos os Bots hospitalizados e nenhuma venda.
- **Estado final:** as decisões D-01 a D-20 estão implementadas, ou prontas e desligadas onde ainda falta um número seu. A economia alimentar se sustentou por 80 dias com 100 Bots, com a comida do hospital ligada.
- **`main`:** todos os PRs do mandato estão mergeados (#45 e #49 a #64). Nenhum PR aberto. Suítes completas na ponta integrada: PostgreSQL e SQLite sem falha (seção C).
- **Prontidão para o Bot Test:** o jogo roda de ponta a ponta. Faltam as dez primeiras decisões da seção F, uma máquina com mais de 2 núcleos e a sua autorização.
- **Motivo do encerramento:** o que resta depende de decisão do Game Director (seção F) ou de uma máquina maior.

### Uma correção ao relatório anterior

O relatório de 2026-12-24 dizia que a economia parava no primeiro dia por falta de comida inicial. **A medida estava errada:** o banco dos ensaios não carregava o catálogo de produtos, então não havia nada para produzir nem vender. A decisão D-20 continua boa por outros motivos, mas aqueles números não valem.

## B. Desenvolvimento

### Decisões deste mandato aplicadas

| Decisão | Situação | PR |
|---|---|---|
| D-20 economia alimentar inicial, cesta de 3 dias, comida no hospital | Feita; hospital desligado (P-02) | #50 |
| D-02 Mercado com pesquisa e filtros; ordens de compra com reserva | Feita | #45, #52 |
| D-01 estrelas pagas | Feita | #52 |
| D-03 taxa de troca de produção | Calculada e mostrada; cobrança desligada (P-01) | #52 |
| D-10, D-11, D-12 relógio da inadimplência, renúncia do Dono, avaliação | Feitas; corrigem o PR #39 | #52 |
| D-15 sedes de governo e inscrição presencial | Feita | #53 |
| D-06 leilão de terreno público | Pronta e recusada até aprovar os números (P-05) | #53 |
| D-09 universidade, diplomas, Diretor e professores | Cursos ativos; equipe da escola desligada (P-10) | #54 |
| D-04, D-07, D-08, D-13, D-19 materiais, militar, política, títulos | Propostas com simulação, fora do jogo | #55 |
| D-05 dinheiro por jogador | Comparado (seção D) | #61 |
| D-14, D-16, D-17, D-18 | Conferidas; sem mudança necessária além do registrado na auditoria | #57 |

### Sistemas concluídos

Obras públicas, contratos governamentais (Exército e escolas) com estoque público, conflito de interesse do 06.23, universidade e diplomas, ordens de compra, melhorias de empresa, páginas de detalhe com gráficos, extrato e busca, explicação das contas na interface, auditoria unificada (`audit_all`), painel de integridade e economia para a equipe, comparação de ensaios e medição de capacidade.

### Parcialmente implementados

Militar (falta combate, treinamento e melhorias), escolas públicas (equipe desligada), títulos públicos (emissão recusada), obras (sem consumo de materiais), hospital (sem comida).

### Dependências resolvidas

Economia inicial → ensaios válidos → correção dos Bots → comparação de D-05. Universidade → diploma do Presidente. Estoque público → contratos do Exército e escolas. Consultas preparadas → capacidade para 1.000 Bots.

### Trabalho restante

Depois das suas respostas: ligar hospital, escolas e cobranças; militar P1.17b; materiais das obras; progressão política; títulos. Sem depender de você: repetir a medição de capacidade na máquina escolhida para o teste.

## C. Auditoria

A matriz dos PRs #39 a #48 está em `docs/auditoria/`. Problemas achados neste mandato, com a correção:

| Severidade | Problema | Situação |
|---|---|---|
| Alta | Ensaios sem catálogo de produtos: conclusões anteriores inválidas | Corrigido (#50) |
| Alta | Avaliação de falência usava o último preço pago, contra o 25 F2 | Corrigido (#52) |
| Alta | Dívida cancelada continuava empurrando a empresa para a falência | Corrigido (#52) |
| Alta | Nenhuma compra da União entrava no histórico do Mercado | Corrigido (#55) |
| Alta | Dois processos de Bots iniciados juntos podiam falhar ao criar o primeiro modelo | Corrigido, com teste no PostgreSQL (#60) |
| Alta | O aprendizado parava no quarto dia: a avaliação reprovava todo modelo novo | Corrigido (#60) |
| Alta | Cada Trabalhar varria todos os salários já pagos: 43,8 ms com 300 mil salários | Corrigido: 0,15 ms (#62) |
| Média | Ação administrativa do cargo não custava Energia, contra o 06 §06.12 | Corrigido (#57) |
| Média | Dois estoques públicos separados | Unificados (#57) |
| Média | Soldo, salário político e hospital apareciam "sem área" no orçamento | Corrigido (#55) |
| Média | Modelo de orçamento da escola era interpretação do Dev, não decisão sua | Desligado, virou P-10 (#57) |
| Baixa | Retrato de QoL capturava cada jogador duas vezes | Corrigido (#60) |
| Baixa | Códigos internos apareciam na tela do jogador | Corrigido, com teste que varre as páginas (#59) |

### Testes

| Momento | PostgreSQL | SQLite |
|---|---|---|
| Antes do merge de #50 a #52 (`eb77e6b`) | 2.401 sem falha | 2.401 sem falha |
| Antes do merge de #53 a #60 (`8457260`) | 2.489 sem falha | 2.489 sem falha (29 são só do PostgreSQL) |
| Relatório (#61, `e0dd3b5`) | 2.491 sem falha | 2.491 sem falha |
| Índices (#62, `cb3774f`) | 2.492 sem falha | 2.492 sem falha |
| Ponta final (#63) | 2.492 sem falha | 2.492 sem falha (29 são só do PostgreSQL) |

Uma rodada intermediária (`25c0268`) teve 2 falhas em cada banco, ambas de testes que conferiam o caminho de gravação antigo. Foram corrigidos os testes; a garantia (nada fica gravado pela metade) continua coberta nos dois caminhos. A árvore da `main` depois dos merges é idêntica à testada.

### Riscos residuais

- Loja sem Vendedor pode travar o país (decisão 6).
- Falências simultâneas na mesma cadeia param a produção por mais de uma semana.
- A internação cresce devagar ao longo dos meses, mesmo com comida no hospital.
- O aprendizado foi medido com duas sementes e não mostrou ganho consistente.
- Capacidade no limite em 2 núcleos; não medida em máquina maior.
- Combate militar, eleições com contas de idade normal (a partir do dia 90) e mundo com mais de 80 dias nunca rodaram em ensaio.

## D. Simulações econômicas

Configurações, tabela completa, comparações e limites: `docs/simulacoes/2026-12-25-ensaios.md`. Dados por ensaio: `docs/simulacoes/dados/ensaios.json`.

**Resultado principal:** 100 Bots por 80 dias, com o Município pagando a comida do hospital: no máximo 14 internados, nenhum colapso, nenhum erro. No ensaio irmão de 30 dias, com relatório completo: comida para 28 dias no fim, no máximo 6 internados, nenhuma falência e nenhum achado nas auditorias. Sem comida no hospital, 18 internados e gente que não sai mais.

- **Populações:** 40, 60, 100, 250, 500 e 1.000 (esta com 822 Bots nascidos). **Duração:** de meio dia a 80 dias.
- **O que não foi feito:** 250 Bots por 90 dias. Rodaram 3 dias com relatório completo, sem erro nem achado de auditoria. Na velocidade medida, 90 dias levariam bem mais de 9 horas. O de 100 Bots por 90 dias parou no 80º, por falta de memória.
- **Sustentabilidade:** a comida deixou de ser o limite; os riscos são Vendedor, hospital sem comida e cadeia com poucos produtores.
- **Estratégias que surgiram:** Bots migram para o produto em falta; fundam empresas em massa nos três primeiros dias; anunciam comida por até 1,5 vez o preço-base, o máximo que eles tentam; Donos cobrem dívida antes dos 30 dias, por isso ninguém faliu sozinho em 40 dias.
- **Aprendizado:** os Bots aprendem a comprar comida (12% a 22% das vezes contra 4% no controle), mas o resultado geral não melhorou nas duas sementes.
- **Balanceamento:** nenhum número do jogo foi alterado. As propostas estão na seção F.

## E. Desempenho

| Medida (1.000 Bots, PostgreSQL, 2 núcleos) | Antes | Agora |
|---|---|---|
| Decisões por segundo, 2 processos | 59,7 | **85,0** |
| Decisões por segundo, 1 processo | 26,2 | 41,7 |
| P95 e P99, 2 processos | 51 e 85 ms | 50 e 75 ms |
| Avanço do mundo por rodada | 3,7 s | 0,8 s |
| Tempo gasto ÷ tempo disponível | 1,79 | **1,03** |

- **Necessário:** cerca de 92 decisões por segundo. **Conclusão:** nesta máquina, 1.000 Bots ficam no limite, sem folga.
- **Gargalo:** CPU (94% ocupada com 2 processos). Mais núcleos devem resolver, porque a vazão dobrou de 1 para 2 processos; isso ainda precisa ser medido.
- As decisões dos Bots são idênticas antes e depois da otimização (comparação completa de um ensaio de 3.948 decisões).

## F. Decisões necessárias do Game Director

Cada decisão é independente. As que têm número provisório só entram depois da sua resposta; até lá o efeito fica desligado ou a ação é recusada.

### F.1 Obrigatórias para o primeiro Bot Test: economia e partida

**1. Dinheiro inicial por jogador (D-05)**
- **Contexto e referência:** D-05 (B) mandou comparar três valores; 24 §24.11. **Motivo:** o cenário oficial não começa sem ele.
- **A.** R$ 25 mil. Trabalho pesa mais; mais desigualdade (Gini 0,33 a 0,39); 14 e 2 internações.
- **B.** R$ 50 mil. Menor desigualdade (0,24 e 0,28); 0 e 27 internações.
- **C.** R$ 100 mil. Mais empresas; pior resultado nas duas sementes (12 e 106).
- **D.** R$ 5 mil, medido só para comparar: estável, mas ninguém funda empresa nos 10 primeiros dias.
- **Impacto e abuso:** define o peso do salário nos primeiros dias; muito dinheiro facilita comprar todos os terrenos no início.
- **Recomendação:** B. **Bloqueia:** cenário oficial. **Prioridade:** máxima.

**2. Empresas de alimento no início (D-05, D-20)**
- **Referência:** D-20, parte 1. **Motivo:** com uma empresa por etapa, a decisão de um único Dono parou a comida do país num ensaio de 30 dias.
- **A.** Pelo menos duas por etapa, em número proporcional à população. Mais resistente; ocupa mais gente no começo.
- **B.** Uma por etapa. Mais espaço para novos empresários; frágil.
- **C.** Pelo menos três por etapa. Mais segura; ocupa 42 pessoas logo no início.
- **Abuso:** quem recebe uma padaria no início parte na frente; o sorteio dos Donos é por semente.
- **Recomendação:** A. **Bloqueia:** cenário oficial. **Prioridade:** alta.

**3. Caixa inicial dos governos (D-05)**
- **Contexto:** nos ensaios, União R$ 5 milhões, Estado R$ 500 mil, Município R$ 200 mil. Gastaram R$ 4 mil por dia no país inteiro.
- **A.** Manter esses valores. Governo nunca quebra no teste; não testa má gestão.
- **B.** Um quinto disso. Testa orçamento de verdade; um Município sem receita atrasa salário em poucos dias (foi o que o ensaio de caixa zerado mostrou).
- **C.** Proporcional à população de cada território.
- **Abuso:** caixa grande dá ao primeiro Prefeito muito poder de compra pública.
- **Recomendação:** A no primeiro teste, junto com hospital e escolas ligados. **Bloqueia:** cenário oficial. **Prioridade:** alta.

**4. Quem paga a comida do hospital (P-02)**
- **Referência:** D-20, parte 3. **Motivo:** sem pagador ela fica desligada, e quem é internado sem comida não sai mais.
- **A.** O Município do hospital. Liga saúde ao Prefeito; Município pobre pode não pagar.
- **B.** A União. Nunca falta; tira a responsabilidade local.
- **C.** Só o paciente. Sem custo público; quem não tem dinheiro continua preso.
- **Impacto medido (A, 100 pessoas, 30 dias):** R$ 6.380 no total; internações de 819 para 228. **Abuso:** internar-se para comer de graça; por isso a decisão 5.
- **Recomendação:** A. **Bloqueia:** alimentação hospitalar. **Prioridade:** máxima.

**5. Quanto cabe ao paciente (P-02)**
- **Referência:** D-20: a internação não pode valer mais do que se alimentar.
- **A.** Até metade do custo, limitado ao que ele tem, sem gerar dívida. **B.** Nada. **C.** Tudo o que puder pagar.
- **Vantagens e abuso:** B abre espaço para viver no hospital; C é duro com quem já está quebrado; A fica no meio.
- **Recomendação:** A (foi a medida). **Bloqueia:** alimentação hospitalar. **Prioridade:** alta.

**6. Loja sem Vendedor (P-15)**
- **Referência:** 02 §11.2 (a capacidade de venda vem do Vendedor) e a regra de que o Dono não ocupa cargo pago. **Motivo:** num ensaio de 40 Bots, todos acabaram internados com 10 dias de comida em lojas sem Vendedor.
- **A.** O Dono pode Trabalhar como atendente da própria loja, sem salário e com metade da capacidade, só enquanto não houver Vendedor contratado. Evita o travamento; diminui um pouco a procura por Vendedor.
- **B.** Manter como está. Preserva o emprego; mantém o risco.
- **C.** Toda loja atende um mínimo por dia sem ninguém trabalhando. Mais simples; vende sem trabalho, o que contraria o 02 §11.2.
- **Abuso:** em A, o Dono dispensar o Vendedor para economizar; a metade da capacidade desestimula.
- **Recomendação:** A. **Bloqueia:** nada; é risco para o teste. **Prioridade:** alta.

**7. Cargo vago antes do dia 90 (P-16)**
- **Referência:** 06 §06.3, 11 (idade mínima de 90 dias, mínimo legal de 30) e o risco R-BT-01. **Motivo:** nos 90 primeiros dias ninguém pode se candidatar; no ensaio, três cargos ficaram vagos.
- **A.** O cenário começa com a lei em 30 dias, e o jogo a muda se quiser. **B.** Manter 90; o substituto indicado cobre a vaga. **C.** Contas do cenário nascem com idade reconhecida, como já se faz com a experiência política.
- **Vantagens:** A não cria exceção; B não mexe em nada, mas depende de haver substituto; C resolve por completo e cria duas classes de conta.
- **Abuso:** com idade menor, contas novas em massa podem votar e concorrer mais cedo. **Impacto econômico:** território sem Prefeito não gasta nem arrecada por decisão.
- **Recomendação:** A. **Bloqueia:** nada; é risco para o teste. **Prioridade:** média.

**8. Preço dos cursos universitários (P-08)**
- **Referência:** 03 §17 e §28 (custo previsto, valor em aberto). Hoje nada é cobrado.
- **A.** R$ 3.000 por curso. **B.** Gratuito. **C.** R$ 10.000.
- **Vantagens e impacto:** A equivale a 60 dias de salário mínimo e pesa sem excluir; B deixa o diploma de Presidente acessível a todos; C o reserva a quem já é rico. **Abuso:** curso grátis vira fila sem custo.
- **Recomendação:** A. **Bloqueia:** cobrança. **Prioridade:** média.

**9. Quem recebe o pagamento dos cursos (P-08)**
- **A.** O Município da universidade. **B.** A União.
- **Vantagens:** A liga educação à cidade e cria receita local; B evita concentrar dinheiro na capital. **Abuso:** Prefeito com universidade tem receita que outros não têm.
- **Referência e motivo:** 03 §28 não diz. **Recomendação:** A. **Bloqueia:** cobrança. **Prioridade:** média.

**10. Orçamento da escola pública (P-10)**
- **Referência:** 03 §28 (em aberto). **Motivo:** Diretor e professores estão prontos e desligados.
- **A.** O Prefeito fixa um teto de gasto diário por escola. **B.** Um valor único do Município, dividido pelas escolas. **C.** Cada contratação é aprovada pelo Prefeito.
- **Vantagens:** A é simples e dá autonomia ao Diretor; B dá menos trabalho e não distingue escolas; C controla tudo e depende de o Prefeito estar presente.
- **Impacto:** é um caminho de volta do dinheiro público. **Abuso:** nomear amigos como professores; a decisão 23 trata de títulos, não disto, e a lista de contratados já é pública.
- **Recomendação:** A. **Bloqueia:** Diretor, professores e bônus de qualidade. **Prioridade:** alta.

### F.2 Obrigatórias para o primeiro Bot Test: sistemas do escopo que esperam números

**11. Números do Exército e das milícias (D-07)**
- **Referência:** 19 §19.46-19.48; proposta em `design/19a`, tabelas 2 e 3. **Motivo:** treinamento, melhorias, produção e ações estão parados.
- **A.** Aprovar as tabelas como `[PROV]`. **B.** Aprovar com ajustes indicados por você. **C.** Adiar.
- **Impacto:** fundar milícia custa R$ 5 mil e melhorias de R$ 2,5 mil a R$ 160 mil saem de circulação. **Abuso:** milícia rica e pequena não vence (0% na simulação).
- **Recomendação:** A. **Bloqueia:** P1.17b. **Prioridade:** alta.

**12. Fórmulas de combate (D-08)**
- **Referência:** 19 §19.20-19.27; `design/19a`, tabela 1.
- **A.** Aprovar com a sorte proposta: força 2 vezes maior vence 97%. **B.** Aprovar com sorte dobrada: 79%, menos previsível. **C.** Pedir outra proposta.
- **Impacto:** a deposição é impossível contra governo normal e quase certa contra um muito negligente. **Abuso:** com pouca sorte, o lado forte ataca sem risco.
- **Recomendação:** A. **Bloqueia:** P1.17b. **Prioridade:** alta.

**13. Combatente sem arma ou armadura (D-08)**
- **Referência:** 19 §19.21, que, ao pé da letra, dá poder zero.
- **A.** Manter a regra literal. **B.** Piso de 25% em cada cobertura.
- **Vantagens:** A dá valor à produção militar; B permite revolta de desarmados. **Impacto:** A aumenta a demanda por armas. **Abuso:** B permite atacar em massa sem gastar.
- **Recomendação:** A. **Bloqueia:** combate. **Prioridade:** média.

**14. Destino da taxa de troca de produção (P-01)**
- **Referência:** D-03 aprovou 1% da fundação e não disse para quem vai. Hoje nada é cobrado.
- **A.** União, como a melhoria de empresa. **B.** Município da empresa. **C.** Sai de circulação.
- **Impacto:** pequeno (R$ 400 na Matriz, R$ 800 na Indústria por troca). **Abuso:** nenhum relevante; em B, Prefeito com muitas indústrias arrecada mais.
- **Recomendação:** A. **Bloqueia:** a cobrança. **Prioridade:** baixa.

**15. Avaliação para o leilão de terreno público (P-05)**
- **Referência:** D-06 (C) pediu avaliação objetiva; os números estão em `properties/params.py` (`VALUATION_*`).
- **A.** Aprovar a tabela como `[PROV]`. **B.** Usar só o preço mediano de negócios reais; sem negócios, não há leilão. **C.** Pedir outra tabela.
- **Impacto:** é o preço mínimo do terreno novo. **Abuso:** avaliação baixa transfere patrimônio público barato; por isso o valor não depende do Prefeito.
- **Recomendação:** A. **Bloqueia:** `open_public_auction`. **Prioridade:** média.

**16. Parente do Prefeito no leilão (P-05)**
- **Referência:** 06 §06.23 trata de contrato, não de leilão.
- **A.** Pode comprar, com a ligação publicada. **B.** Proibido para o Prefeito e as empresas dele. **C.** Sem regra.
- **Vantagens e abuso:** A confia no preço mínimo e na transparência; B fecha a porta e é contornável por amigo; C esconde.
- **Impacto:** quem compra terreno barato controla moradia e fábrica. **Recomendação:** B, pelo mesmo princípio do 06.23. **Bloqueia:** `open_public_auction`. **Prioridade:** média.

**17. Quantidade de material por obra (D-04)**
- **Referência:** D-04 (A); `design/10b`. **Motivo:** duas das três tabelas testadas travariam o jogo por dependência circular.
- **A.** Aprovar a tabela proposta, sem ciclo. **B.** Metade das quantidades. **C.** Pedir outra.
- **Impacto:** a obra passa a custar de 1,4 a 2 vezes o atual e cria demanda por Cimento, Aço e Vidro. **Abuso:** quem dominar o Cimento encarece todas as obras.
- **Recomendação:** A. **Bloqueia:** consumo de materiais. **Prioridade:** média.

**18. Quando ligar os materiais (D-04)**
- **A.** Quando a cadeia de Cimento e Madeira já produzir. **B.** Desde o primeiro dia. **C.** Desde o primeiro dia, com essas empresas no cenário.
- **Vantagens:** A não trava obras no início; B é igual para todos e pode parar tudo; C exige mais gente no cenário.
- **Referência, impacto e abuso:** `design/10b`; em A, quem constrói cedo paga menos. **Recomendação:** A. **Bloqueia:** consumo de materiais. **Prioridade:** baixa.

**19. Skill ganha no cargo político (D-13)**
- **Referência:** 06 §06.13; `design/06a`: Deputado +1, Prefeito +1,5, Governador +2, Presidente +3 por dia em Inteligência e Carisma.
- **A.** Aprovar. **B.** Metade. **C.** Sem ganho.
- **Impacto:** o Presidente ganha perto de um terço do que um dia de estudo e trabalho rende; skill maior eleva o teto salarial depois do mandato. **Abuso:** ficar no cargo só para ganhar skill; a decisão 20 limita.
- **Recomendação:** A. **Bloqueia:** progressão política. **Prioridade:** baixa.

**20. Perda de mandato por inatividade (D-13)**
- **Referência:** 06 §06.27; `design/06a`.
- **A.** 10 dias sem ação relevante e menos de 2 dias ativos. **B.** 14 dias. **C.** 7 dias.
- **Números simulados:** governante regular perde o cargo em 4%, 0% e 15% dos mandatos; quem não governa, em 98%, 86% e 100%. **Abuso:** ação falsa para não perder; só contam ações que mudam algo.
- **Atenção:** 10 dias de jogo são 100 minutos reais no teste acelerado. **Impacto econômico:** cargo parado é governo que não gasta.
- **Recomendação:** A. **Bloqueia:** vacância por inatividade. **Prioridade:** média.

**21. Juros e prazo dos títulos públicos (D-19)**
- **Referência:** 09 §19-23; `design/09b`.
- **A.** Até 5% por 30 dias, prazo de 7 a 60 dias. **B.** Até 10%. **C.** Sem limite.
- **Impacto:** com 5%, a dívida custa pouco; com 30%, tira 4,6% da receita por mês. **Abuso:** juros altos para premiar aliados.
- **Recomendação:** A. **Bloqueia:** emissão. **Prioridade:** média.

**22. Quanto um governo pode dever (D-19)**
- **Referência:** `design/09b`, simulação.
- **A.** 20% da receita de 30 dias, uma emissão por dia. **B.** 10%. **C.** 30%.
- **Números:** chance de atrasar em 30 dias: 7,6%, 0,1% e 24%. **Impacto:** é o tamanho máximo do mercado de títulos. **Abuso:** endividar no fim do mandato; a proposta proíbe emitir nos 3 últimos dias.
- **Recomendação:** A. **Bloqueia:** emissão. **Prioridade:** média.

**23. Quem não pode comprar títulos (D-19)**
- **A.** Ninguém em cargo executivo ou legislativo, nem as empresas deles. **B.** Só o governante que emitiu. **C.** Todos podem.
- **Vantagens e abuso:** A impede o governante de pagar juros a si mesmo e reduz os compradores; B deixa combinação entre governos; C é o abuso em si. **Impacto:** menos compradores, juros um pouco maiores. **Referência:** 09 §33.
- **Recomendação:** A. **Bloqueia:** nada; recomendada junto. **Prioridade:** média.

**24. O que um governo em atraso não pode fazer (D-19)**
- **Referência:** 09 §22 e §24 já proíbem emitir.
- **A.** Também não abre obra, contrato nem repasse voluntário. **B.** Só não emite.
- **Vantagens:** A protege o credor; B mantém serviços. **Impacto:** A corta gasto quando a economia já vai mal. **Abuso:** em B, gastar com aliados e dar calote.
- **Recomendação:** A. **Bloqueia:** nada. **Prioridade:** baixa.

### F.3 Balanceamento

**25. Perda máxima de Saúde por fome (P-14)**
- **Referência:** 04; ensaios. **Motivo:** quem só come com Nutrição abaixo de 10 perde Saúde sempre.
- **A.** Manter 8 por ciclo. **B.** Baixar para 6.
- **Evidência:** com 6, o ensaio de 30 dias não melhorou (336 internações contra 295). **Impacto:** menos pressão para comprar comida em B. **Abuso:** B facilita passar fome para economizar.
- **Recomendação:** A; **retiro** a recomendação anterior de 6. **Bloqueia:** nada. **Prioridade:** baixa.

**26. Dinheiro privado que se acumula nos governos (P-17)**
- **Contexto:** de 39% a 59% em 10 dias, por fundação de empresa e compra de terreno; o gasto público é quase só salário de político. **Referência:** 09; 24 §24.8 (destino das taxas).
- **A.** Ligar hospital e escolas (4, 5 e 10), medir de novo e só então mexer. **B.** Reduzir o custo de fundação à metade. **C.** Repasse automático da União aos Municípios.
- **Vantagens:** A testa o que já existe; B deixa dinheiro no mercado e enche o país de empresas vazias; C cria mecânica nova. **Abuso:** em C, Município vive de repasse.
- **Recomendação:** A. **Bloqueia:** nada. **Prioridade:** média.

**27. Quantos dias de soldo a União precisa ter para abrir vaga (D-18)**
- **Referência:** 19 §19.1.1 exige capacidade orçamentária e não diz o prazo. Hoje: 1 dia.
- **A.** 7 dias. **B.** 1 dia. **C.** 30 dias.
- **Impacto:** com 1 dia, o Exército cresce até o soldo virar dívida. **Abuso:** Presidente enche o quartel de aliados no último dia. **Vantagem de C:** segurança; desvantagem: quase nunca há vaga.
- **Recomendação:** A. **Bloqueia:** nada. **Prioridade:** baixa.

### F.4 Melhorias opcionais

**28. Esvaziar a empresa antes de falir (P-03)**
- **Referência:** 25 §25.3 e §25.8. **Motivo:** hoje o Dono inadimplente pode vender tudo barato a si mesmo.
- **A.** Na inadimplência, proibir venda a parte relacionada abaixo de 75% da referência. **B.** Desfazer essas vendas na falência. **C.** Deixar livre.
- **Vantagens:** A é simples e avisa na hora; B pega tudo e prejudica quem comprou de boa-fé; C deixa o credor sem nada. **Impacto:** quanto os credores recebem. **Abuso:** é o próprio tema; um amigo não relacionado ainda contorna A.
- **Recomendação:** A. **Bloqueia:** nada. **Prioridade:** média.

**29. Dono que renunciou ao salário pode voltar atrás? (P-04)**
- **Referência:** D-11, que não trata da volta. Hoje: não pode.
- **A.** Sim, depois de 30 dias. **B.** Nunca. **C.** A qualquer momento.
- **Abuso:** em C, renunciar quando falta dinheiro e voltar quando sobra. **Impacto:** pequeno. **Vantagem de B:** simples; desvantagem: pune para sempre uma ajuda à empresa.
- **Recomendação:** A. **Bloqueia:** nada. **Prioridade:** baixa.

**30. Qual cidade é a capital do país (P-06)**
- **Referência:** D-15: a candidatura a Presidente exige ir à Sede do Governo. Hoje: a capital do primeiro Estado.
- **A.** Campo explícito no cenário. **B.** Manter. **C.** A cidade mais populosa.
- **Impacto:** quem mora na capital viaja menos e é onde todos começam. **Abuso:** em C, mudar a capital movendo moradores.
- **Recomendação:** A. **Bloqueia:** nada. **Prioridade:** baixa.

**31. Efeito da qualidade da escola no aprendizado (P-11)**
- **Referência:** 01 §1.3 e 03 §8 preveem o efeito sem número. Hoje: neutro.
- **A.** De 0,5 a 1,5 vezes, com 1 na qualidade de uma escola 1★ cheia. **B.** Só bônus, de 1 a 1,5. **C.** Neutro.
- **Impacto:** dá motivo para o Prefeito investir. **Abuso:** concentrar todos na melhor escola; a capacidade limita. **Desvantagem de A:** cidade pobre aprende menos.
- **Recomendação:** B no primeiro teste, para ninguém ser punido por onde nasceu. **Bloqueia:** nada. **Prioridade:** média, depois da 10.

### F.5 Sugestões futuras

**32. Escola particular (P-09)**
- **Referência:** 03 §6 e §28 (fundação, conta, mensalidade e aluno expulso em aberto).
- **A.** Depois do primeiro Bot Test. **B.** Antes.
- **Impacto:** mais um negócio e concorrência com a escola pública. **Abuso:** mensalidade alta para aluno sem opção. **Motivo:** nenhum sistema depende dela.
- **Recomendação:** A. **Bloqueia:** escola particular. **Prioridade:** futura.

**33. Outros cursos, estrelas da escola e fim da fase escolar (P-12)**
- **Referência:** 03 §14-16 e §28. Hoje: os três cursos do 03 §18.
- **A.** Depois do primeiro Bot Test. **B.** Antes.
- **Impacto:** mais especialização; nenhum outro sistema espera por isso. **Abuso:** nenhum identificado sem as regras.
- **Recomendação:** A. **Bloqueia:** nada. **Prioridade:** futura.

### Lista para responder

Copie e troque as letras. As da linha são as recomendações.

```text
1B 2A 3A 4A 5A 6A 7A 8A 9A 10A
11A 12A 13A 14A 15A 16B 17A 18A 19A 20A 21A 22A 23A 24A
25A 26A 27A
28A 29A 30A 31B
32A 33A
```

O início do Bot Test continua dependendo de uma autorização sua, separada desta lista.

## G. Referências

| PR | Conteúdo |
|---|---|
| #45 | Mercado: ofertas, pesquisa e filtros |
| #49 | Registro das decisões D-01 a D-20 |
| #50 | D-20: economia alimentar inicial |
| #51 | Consultas preparadas |
| #52 | Estrelas, taxa de troca, insolvência, avaliação e ordens de compra |
| #53 | Sedes de governo, leilão público e obras públicas |
| #54 | Universidade, diplomas e equipe da escola |
| #55 | Contratos governamentais e propostas com simulação |
| #56 | Páginas de detalhe, gráficos, extrato e busca |
| #57 | Auditoria dos PRs #39 a #48 |
| #58 | Bots que percebem fome, ofertas e a própria empresa |
| #59 | A conta por trás dos números |
| #60 | Vazão para 1.000 Bots |
| #61 | Relatório, ensaios e choques |
| #62 | Índices: custo por decisão não cresce com o histórico |
| #63 | Ensaios longos em disco e fechamento deste relatório |

Para refazer um ensaio: `manage.py bot_rehearsal` com a semente e os parâmetros gravados em `docs/simulacoes/dados/ensaios.json`. Para medir capacidade: `manage.py bot_benchmark --bots 1000 --workers 1 2 4`.
