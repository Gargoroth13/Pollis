# Polis — Decisões pendentes do Game Director

Registro consolidado (mandato do GD de 2026-12-23). Cada item bloqueia **somente** o escopo indicado. Decisão tomada: remover daqui e registrar em `CHANGELOG_DEV.md` e no documento de design correspondente. Este arquivo não é fonte de regra: propostas e recomendações abaixo **não** estão aprovadas, e um valor ausente continua `NULL` (efeito desligado ou ação recusada), nunca zero.

## A. Obrigatórias para o primeiro Bot Test

| Id | Decisão | Regra anterior | Bloqueia |
|---|---|---|---|
| D-20 | **Abastecimento inicial de comida e saída da hospitalização por fome.** Alternativas: (A) o cenário dá comida inicial explícita a cada conta e empresas de alimento já em operação; (B) o hospital alimenta quem está internado, para que possa voltar a trabalhar; (C) as duas | `04` §14–17 (sem comida a Saúde chega a 0; hospitalizado não trabalha); `21` (dotação explícita de itens só é prevista para o Exército) | **todo o Bot Test:** nos ensaios, 100% dos Bots ficam hospitalizados a partir do 1º dia |
| D-01 | **Progressão de estrelas 1→5.** Proposta: custos 0,5/1/2/4 × o custo de fundação, natureza `COMPANY_UPGRADE`, destino União | `02` §14 (sem valores); `CHANGELOG_DEV.md` 2026-11-27 ("continua proposta") | melhoria de empresa; toda a cadeia de produtos ≥ 2★ |
| D-02 | **Mercado.** Propostas: imposto recolhido do vendedor; anúncio pelo Dono ou funcionário autorizado; reserva dura do estoque anunciado; recusa de quantidade indisponível; estorno só administrativo/contratual | `17`, `17a` (lacunas 1–6); `CHANGELOG_DEV.md` 2026-11-27 | P1.05b, P1.05c. **Sem mercado ninguém compra comida:** no ensaio técnico os Bots não conseguem se alimentar |
| D-05 | **Valores do cenário oficial:** dotação por jogador, União, Estado e Município; crédito de serviço inicial; mundo (estados/cidades) | `24` §24.11; `21` (cenário inicial). R$ 25/50/100 mil são experimentais | início oficial do Bot Test |
| D-06 | **Quem abre leilões de lotes públicos e com que lance mínimo** (G1). Hoje só ferramenta de sistema e cenário | `10` §4; `10a` | oferta contínua de terra |
| D-07 | **Números do sistema militar:** custo de fundação e upgrades de milícia, capacidades, Energia/ganho do treinamento, distância e Saúde mínimas, carga por combatente, alvo/duração das ações, cooldowns, horas de hospital | `19` §19.48 ("parâmetros de balanceamento") | fundação de milícia, treinamento, ações |
| D-08 | **Forma das funções de combate** (razão de poder → controle, baixas, aleatoriedade; eficiência da Especialização Militar) | `19` §19.20–19.27 ("a forma matemática exata é parâmetro") | resolução diária do confronto e deposição por ação |
| D-09 | **Escolas:** cursos, mensalidade, professor, diplomas, orçamento de escolas públicas | `03` (REVIEW), `03a` | P1.06b/c; diploma exigido do Presidente (`06` §06.3): hoje **ninguém** é elegível à Presidência, e o titular do cenário permanece |

## B. Ajustes e confirmações (o Bot Test roda sem elas)

| Id | Decisão | Como está hoje |
|---|---|---|
| D-03 | Taxa de troca de produção (1% do custo de fundação, `PRODUCTION_CHANGE_FEE`) | sem custo |
| D-04 | Pacotes de materiais da Construtora e consumo proporcional ao progresso (`10` §16, `02` §12) | obra sem consumo de materiais |
| D-10 | Início do relógio da inadimplência | idade da dívida vencida **mais antiga** do episódio (dívida cancelada no episódio ainda conta) |
| D-11 | Salário do Dono conta como dívida da empresa? | sim: é a última na fila e fica suspenso na insolvência; sozinho pode levar à falência uma empresa sem caixa |
| D-12 | Leilão de liquidação: um lote por produto (inteiro) e um por terreno; referência do imóvel = último preço pago; estoque só para empresas que usam o produto; sobra ao Dono como `REIMBURSEMENT` | implementado assim |
| D-13 | Ganho diário de Inteligência/Carisma do político e perda de mandato por inatividade (`06` §06.13, §06.27) | desligados (`NULL`) |
| D-14 | Leis à espera do sistema que regulam: subsídio, teto de preço, IPTU, controle de aluguel, campanhas (`11`) | fora do catálogo em vigor (listadas como pendentes) |
| D-15 | Presença física na sede de governo para inscrever candidatura (`19` §19.3.1) | não exigida: os locais institucionais ainda não existem |
| D-16 | Ranking de empregador = Dono; produção medida em preço-base do catálogo | implementado assim |
| D-17 | Varejista insolvente não gera capacidade de venda (o Trabalho está suspenso) | leitura literal de `25` §25.2 |
| D-18 | Exército e milícias: alistamento direto em vaga aberta; entrada na milícia por pedido aprovado pelo líder; capacidade orçamentária = um dia de soldos (com vagas) no caixa da União; soldo sem caixa vira obrigação | implementado assim (`19` não detalha) |
| D-19 | **Títulos públicos:** juros totais máximos, prazo máximo e bloqueio de nova emissão enquanto houver título vencido (`09` §21–23) | emissão recusada até haver os dois limites; bloqueio por atraso implementado |
