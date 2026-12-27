# 06a — Skills por cargo e perda de mandato por inatividade (PROPOSTA)

Status: PROPOSTA (D-13). **Desligado no jogo.** O `06` §06.13 e §06.27 já decidiu a regra; faltam os números. Simulação: `simulations/politics.py`, 10.000 mandatos de 30 dias por linha.

> **2026-12-27:** uso provisório autorizado pelo GD e implementado, com as diferenças registradas em PV-30 e PV-31 de `DECISOES_PROVISORIAS.md`.

## 1. Ganho diário por cargo

| Cargo | Inteligência | Carisma |
|---|---|---|
| Deputado | 1,0 | 1,0 |
| Prefeito | 1,5 | 1,5 |
| Governador | 2,0 | 2,0 |
| Presidente | 3,0 | 3,0 |

Referência: 10 ações num dia, metade Estudar e metade Trabalhar, somam cerca de 20 pontos de skill; o Presidente ganha 6. O cargo ajuda e não substitui estudo e trabalho. O ganho cai uma vez por dia, na virada, para quem ocupa o cargo naquele instante; quem perdeu o mandato no dia não recebe. Multiplicadores de QoL e escola não se aplicam.

## 2. Perda de mandato

- **Ação relevante** (06.27): só conta a que **mudou** o estado do governo: repasse executado, plano confirmado com valores diferentes, obra ou contrato público criado, leilão aberto, nomeação ou dispensa de Diretor, vagas militares alteradas, título emitido, lei proposta, votada, sancionada ou vetada, material entregue.
- **Contra atividade falsa:** conta **dias** com ação relevante, não ações; a mesma decisão repetida, revertida ou sem efeito não conta; login, chat e páginas abertas não contam.
- **Perde** quem passa **10 dias** sem ação relevante **e** teve menos de **2 dias ativos** nesses 10 (as duas condições do 06.27).
- **Avisos** no 5º e no 8º dia, só para o ocupante; o estado "em risco" é público a partir do 8º.
- **Substituição:** a já implementada (06.24). Quem perde por inatividade não ganha crédito de experiência (06.4).
- **Obrigação com prazo:** o plano orçamentário mensal não confirmado conta como 3 dias a mais sem atividade.

| Janela | Dedicado | Regular (entra 70% dos dias, age em 60%) | Regular que viaja 5 dias | Entra todo dia e não governa | Abandonou |
|---|---|---|---|---|---|
| 5 dias | 0% | 27% | 65% | 100% | 100% |
| 7 dias | 0% | 15% | 48% | 100% | 100% |
| **10 dias** | 0% | **4%** | 19% | **98%** | 100% |
| 14 dias | 0% | 0% | 3% | 86% | 100% |

Recomendação: 10 dias. Com 7, um em cada sete governantes regulares perderia o mandato; com 14, o cargo passa metade do mandato parado antes de vagar.

**Atenção ao Bot Test:** os dias são de jogo. No relógio acelerado, 10 dias são cerca de 100 minutos; um humano que joga no meio dos Bots perderia o cargo numa noite de sono.

## 3. Decisões pedidas

- **D-13a:** ganho diário por cargo. **D-13b:** janela, dias mínimos, avisos e lista de ações relevantes. São independentes.
