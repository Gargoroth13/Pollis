# 19a — Militar: números e fórmulas de combate (PROPOSTA)

Status: PROPOSTA. **Nada aqui está aprovado nem ligado no jogo.** Complementa o `19` (REVIEW), que já decidiu a estrutura. Pedida pelo GD em D-07 (A) e D-08 (A), 2026-12-24.

> **2026-12-27:** uso provisório autorizado pelo GD e implementado, com as diferenças registradas em PV-34 a PV-40 de `DECISOES_PROVISORIAS.md`.
Código e simulação: `simulations/military.py`. Resultados: `docs/simulacoes/propostas.json` (`python -m simulations.run` refaz tudo; 20.000 combates por cenário, semente 1).

## 1. Fórmulas

| Peça | Proposta | Por quê |
|---|---|---|
| Aptidão de um combatente | `f(F) = 100 · 2F ÷ (F + 100)` | 19.20 pede que um veterano extremo não distorça: vale 1 com Físico 100 e nunca passa de 2 |
| Poder Humano | `N × média de f(Físico) × (1 + 0,5 · e ÷ (e + 50))` | especialização rende até +50%, com retorno decrescente |
| Poder Operacional | Humano × cobertura de armas × cobertura de armaduras × QoL (milícia) × prontidão (Exército) | exatamente a estrutura do 19.22 |
| Resultado do dia | `x = ln(milícia ÷ Exército) + sorte`; sorte normal com desvio 0,35; vantagem `a = tanh(0,9 · x)` | 19.24: a força pesa muito e não decide sozinha |
| Controle | `+100 · a` por dia, nunca abaixo de zero | 19.27: cresce suave, fica parado no equilíbrio, recua na desvantagem |
| Baixas de um lado | `3% + 22% × desvantagem` por dia; cada kit evita uma, até metade | 19.25: contínua, pequena na vantagem pequena |
| Hospitalização | 6 a 24 horas, conforme a desvantagem do dia | 19.32: em horas; não reduz Saúde |
| Prontidão do Exército | −5 pontos por dia de ação, mínimo 50%; recuperação de 2 pontos por dia | 19.4 |

**Lacuna do próprio 19:** com cobertura literal, quem não tem arma **ou** não tem armadura tem poder zero. Alternativa simulada: piso de 25% em cada cobertura. Quase não muda os cenários em que há equipamento; decide se manifestantes desarmados podem combater. A proposta mantém a regra literal do 19.21.

## 2. Ação e objetivo

| Parâmetro | Proposta |
|---|---|
| Prazo | 3 a 10 dias: `3 + 2 · log10(1 + arrecadação de 30 dias ÷ R$ 10.000)` |
| Pontuação alvo | 50 por dia de prazo; Sede do Governo × 1,5 |
| Ação pacífica | Supressão começa em 50; por dia anda até 40 pontos, conforme `(3 × militares − manifestantes) ÷ (3 × militares + manifestantes)`; 0 = sucesso, 100 = reprimida |
| Descanso depois de ação reprimida | 7 dias |

## 3. Pessoal e estrutura

| Parâmetro | Proposta | Referência |
|---|---|---|
| Saúde mínima para mobilizar | 60 de 100 | hospitalização só com Saúde zero; 60 deixa margem |
| Distância máxima | mesmo Estado sem reforço; qualquer Estado com pedido ao Marechal; viagem no tempo normal | 19.2, 19.3 |
| Carga por combatente | 1 arma, 1 armadura, 1 kit | cobertura nunca passa de 100% |
| Custo de fundar milícia | R$ 5.000 | 100 dias de salário mínimo, dividido entre fundadores |
| Sede (membros) | 10 / 25 / 60 / 150 / 400 | upgrades R$ 2.500 · 10.000 · 40.000 · 160.000 |
| Arsenal (unidades) | 50 / 150 / 400 / 1.000 / 2.500 | mesmos custos |
| Logística (tempo de viagem) | −0 / 10 / 20 / 30 / 40% | mesmos custos |
| Produção na milícia | mesma regra das empresas (1 unidade-base por Trabalho, com a skill e a especialização de cada um) | 19.10 |
| Treinamento | custo de Energia do Estudar; Físico como o Estudar e Especialização Militar; eficiência × investimento por militar ÷ R$ 25 por dia, de 0,5 a 1,5 | 19.1.2, 19.5 |

## 4. O que a simulação mostrou

| Cenário do 19.46 | Razão de força | Milícia vence | Hospitalizados (milícia / Exército) |
|---|---|---|---|
| QoL alta (1,2), 40 civis contra 20 militares | 0,96 | 0,8% | 24% / 28% |
| QoL baixa (0,3), mesma gente | 1,62 | 77% | 14% / 55% |
| Exército pequeno e treinado (15) contra 30 | 0,72 | 0% | 40% / 16% |
| Exército grande e mal financiado (60) contra 40 | 3,50 | 96% | 11% / 56% |
| Milícia grande e pobre (120) | 0,28 | 0% | 55% / 15% |
| Milícia pequena e rica (12) contra 25 | 0,44 | 0% | 43% / 14% |
| Deposição, governo normal | 0,96 | 0% | 29% / 18% |
| Deposição, governo negligente (200 civis, QoL 0,3, Exército mal equipado) | 6,74 | 100% | 8% / 75% |

Probabilidade por razão de força (50 militares do outro lado): 0,75 → 0%; 1 → 1%; 1,25 → 19%; 1,5 → 61%; 2 → 97%.

**Leitura:** a QoL decide revoltas equilibradas, como o 19.42 quer. O equipamento pesa mais que o número. A deposição é impossível contra um governo normal e quase certa contra um muito negligente: a faixa intermediária é estreita. Com sorte maior (desvio 0,7) o equilíbrio sobe para 10% e a vantagem de 2× cai para 79%; é o botão para deixar o combate menos previsível.

**Limites:** combates isolados, sem deslocamento, reforço, abandono nem decisão de comando. O custo econômico real da campanha só aparece com o sistema implementado.

## 5. Decisões pedidas

- **D-07:** aprovar, ajustar ou recusar as tabelas 2 e 3.
- **D-08:** aprovar as fórmulas da tabela 1; escolher entre cobertura literal (recomendada) e piso de 25%.
