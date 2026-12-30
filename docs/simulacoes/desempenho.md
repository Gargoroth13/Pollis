# Desempenho do Bot Test

## Medição de 2026-12-30

**Resposta curta:** em 2 núcleos, 1.000 Bots continuam no limite: de 77 a 101 decisões por segundo, para cerca de 92 necessárias. **A folga de 25% pedida (115 por segundo) não foi atingida nesta máquina.** Com 4 núcleos ela é provável, porque a vazão dobrou de 1 para 2 processos (40,7 → 83,2), mas isso não foi medido.

Mesmo comando das medições anteriores, com os ensaios em andamento pausados. As três primeiras linhas saíram na mesma meia hora:

| Código | Decisões por segundo | Consultas por decisão | CPU por decisão |
|---|---|---|---|
| Final do terceiro mandato (`36ae3a5`) | 99,7 | 88,4 | 12,5 ms |
| Bots novos (`980ec54`) | 83,2 | 91,2 | 14,8 ms |
| Com o preço da comida lido uma vez por passada (`4e84803`) | 101,3 | 90,1 | não anotada |
| O mesmo código, cinco repetições em seguida | 76,7 a 87,9 | 90,1 | 14,5 a 16,5 ms |

- **A máquina varia 20% ou mais de um minuto para o outro**, com o mesmo código e as mesmas decisões. Uma medida isolada, inclusive os 101,3 acima, não prova ganho nem perda.
- Os Bots novos custam mais por decisão (consultas e CPU): o Dono confere livros, preço e equipe.
- Num mundo com 90 dias de história, uma decisão caiu de 0,150 para 0,104 segundo (com medidor ligado) quando as contas do Dono passaram a ser lidas uma vez por decisão. As decisões saíram idênticas.
- Ajustar o coletor de memória do Python não mudou nada mensurável.

> **Atualização de 2026-12-28:** a folga abaixo não se confirmou. Quatro medidas no dia seguinte, alternando o código daquele dia (`5076b8a`) e o final (`36ae3a5`), deram de 81 a 89 decisões por segundo e razão de 0,99 a 1,09 nos dois códigos. A diferença é da máquina virtual, que varia cerca de 20%. Trate 2 núcleos como o limite para 1.000 Bots, sem margem.

**Resposta curta (2026-12-27):** com 1.000 Bots e o relógio acelerado (1 dia de jogo = 10 minutos reais), a mesma máquina de **2 núcleos, divididos entre os Bots e o PostgreSQL**, faz **108 decisões por segundo** e gasta 0,81 segundo real para cada segundo disponível. Acompanha o relógio com cerca de 20% de folga, já com todos os sistemas novos ligados. O processador fica 93% ocupado: uma máquina com 4 núcleos ainda é recomendada.

## Medição de 2026-12-27

Mesmo comando da medição anterior: `bot_benchmark --bots 1000 --workers 1 2 --rounds 3 --warmup 2 --seed 1`, PostgreSQL 16 local. Dados em `dados/capacidade-2026-12-27-*.json`.

| Medida (2 processos) | 24/12 | Com os sistemas novos, antes de otimizar | Leituras repetidas cortadas | Formas preparadas no servidor |
|---|---|---|---|---|
| Decisões por segundo | 85,0 | 61,2 | 74,0 | **108,1** |
| Latência média | 23,1 ms | 31,4 ms | 26,4 ms | 18,0 ms |
| P95 | 50,0 ms | 71,6 ms | 63,2 ms | 50,5 ms |
| Consultas por decisão | 73,3 | 97,5 | 85,9 | 86,2 |
| CPU do processo por decisão | 12,7 ms | 18,7 ms | 14,6 ms | 11,8 ms |
| Avanço do mundo por rodada | 0,8 s | 2,7 s | 0,9 s | 0,6 s |
| Tempo real gasto ÷ disponível | 1,03 | 1,62 | 1,18 | **0,81** |

Os sistemas novos (política, militar, saúde, escolas, materiais) tinham custado 28% da vazão. O que devolveu isso, sem mudar nenhuma regra (as três medições tomaram exatamente as mesmas 1.989 decisões):

- **Escopo estável** (`core.readscope.steady_scope`): emprego, cargo, residência, lei em vigor, capital e ações militares não mudam no meio de um Trabalhar ou Estudar; são lidos uma vez por ação. O retrato de QoL lê uma vez por lote o que é igual para todos.
- **Formas preparadas no PostgreSQL** (`core.prepared.execute`): cada consulta e gravação frequente é analisada uma vez por conexão (`PREPARE`) e depois só recebe valores. Forma que o servidor não aceite segue pelo caminho comum. Exige conexão direta ou pool por sessão: um pool **por transação** (PgBouncer `transaction`) não serve.

**Não medido:** mais de 2 núcleos; um mundo com meses de história nesta versão.

---

# Medição anterior (2026-12-24)

**Resposta curta:** com 1.000 Bots e o relógio acelerado (1 dia de jogo = 10 minutos reais), a máquina de medição, com **2 núcleos divididos entre os Bots e o PostgreSQL**, faz **85 decisões por segundo** e gasta 1,03 segundo real para cada segundo disponível. Fica no limite, sem folga. O Bot Test de 1.000 Bots precisa de uma máquina maior do que esta.

## Quanto é preciso

Um Bot decide cerca de 55 vezes por dia de jogo. Mil Bots são 55 mil decisões em 600 segundos reais: **cerca de 92 decisões por segundo**, mais o avanço do mundo (ciclos, folha, eleições, retrato de QoL), que um único processo faz.

## O que foi medido

Comando: `manage.py bot_benchmark --bots 1000 --workers 1 2 --rounds 3 --warmup 2 --seed 1`, PostgreSQL 16 local, banco descartável. Cada rodada anda 20 minutos de jogo e avalia todos os Bots vencidos. Dados em `dados/capacidade-antes.json` e `dados/capacidade-depois.json`.

| Medida | Antes, 1 processo | Antes, 2 processos | Depois, 1 processo | Depois, 2 processos |
|---|---|---|---|---|
| Decisões por segundo | 26,2 | 59,7 | 41,7 | **85,0** |
| Latência média | 38,2 ms | 32,9 ms | 24,0 ms | 23,1 ms |
| P95 | 55,1 ms | 51,4 ms | 40,3 ms | 50,0 ms |
| P99 | 95,6 ms | 85,1 ms | 80,1 ms | 75,1 ms |
| Consultas por decisão | 70,4 | 71,3 | 70,9 | 73,3 |
| CPU do processo por decisão | 22,6 ms | 21,6 ms | 12,5 ms | 12,7 ms |
| Uso da máquina inteira | 46% | 85% | 47% | 94% |
| Memória por processo | 122 MB | 123 MB | 128 MB | 128 MB |
| Avanço do mundo por rodada | 3,6 s | 3,7 s | 0,8 s | 0,8 s |
| Tempo real gasto ÷ disponível | 3,60 | 1,79 | 2,07 | **1,03** |

"Tempo gasto ÷ disponível" abaixo de 1 acompanha o relógio; acima de 1 atrasa.

## O que mudou

- **Consultas montadas uma vez** (`core/prepared.py`): montar o SQL no Django custava mais do que executá-lo. As leituras mais frequentes da decisão e as gravações de uma linha usam a forma já montada, com os mesmos conversores, restrições e travas. Modelo com `save()` próprio (validação, imutabilidade) é recusado.
- **Retrato de QoL**: capturava duas vezes cada jogador e desfazia a segunda; agora confere antes.
- **Corrida ao iniciar**: dois processos iniciados juntos podiam falhar ao criar o primeiro modelo. Corrigido, com teste no PostgreSQL.

**Nada do jogo mudou:** o mesmo ensaio (60 Bots, 1,2 dia, 3.948 decisões) deu as mesmas decisões, indicadores e economia antes e depois da mudança. Travas, atomicidade e ordem de processamento são as mesmas.

## O custo não cresce com o tempo de jogo

O ensaio de 90 dias mostrou uma leitura que varria todos os salários já pagos a cada Trabalhar. Com 300 mil salários no histórico (cerca de um mês de jogo com 1.000 Bots), no PostgreSQL:

| Leitura do salário político do dia | Tempo |
|---|---|
| Antes | 43,8 ms |
| Com índice por jogador e dia | 0,15 ms |

A pesquisa do Mercado tinha o mesmo defeito com os trabalhos de Vendedor e recebeu índice por dia. Um teste impede a volta.

## Limites e próximo passo

- O gargalo é CPU: com 2 processos a máquina fica 94% ocupada. A passagem de 1 para 2 processos dobrou a vazão.
- **Não foi medido** com mais de 2 núcleos. Uma máquina de 4 núcleos ou mais deve ter folga, mas isso é expectativa, não resultado: rode o mesmo comando com `--workers 2 3 4` na máquina escolhida antes de ligar o Bot Test.
- Se faltar folga, o intervalo entre avaliações (`bots/params.py`, `[PROV]`) é o ajuste mais barato: reduz decisões por dia sem mexer em regra do jogo.
- A medição de 1.000 Bots é num mundo novo, com minutos de jogo; a de um mundo de meses ainda não foi feita.
