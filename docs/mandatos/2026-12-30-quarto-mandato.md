POLIS — QUARTO MANDATO DE DESENVOLVIMENTO AUTÔNOMO ESTENDIDO
Repositório: https://github.com/Gargoroth13/Pollis

Data: 30/12/2026

O Game Director estará indisponível pelas próximas horas.

Você está autorizado a trabalhar continuamente durante todo o tempo de execução disponível, com autonomia operacional para desenvolver, investigar, corrigir, integrar, testar, documentar e realizar simulações experimentais.

Este mandato contempla uma sessão longa, potencialmente de várias horas.

Não aguarde respostas intermediárias.

Não encerre a sessão enquanto existir trabalho independente significativo.

O objetivo é descobrir as causas estruturais dos problemas econômicos do Polis, concluir as implementações restantes e validar a sustentabilidade da sociedade simulada.
1. Prioridades gerais
Execute, respeitando as dependências técnicas:
1. Auditoria contábil e macroeconômica.
2. Correção de defeitos de implementação e indicadores.
3. Auditoria comportamental dos Bots.
4. Conclusão de sistemas pendentes.
5. Desenvolvimento de ferramentas de diagnóstico.
6. Balanceamento econômico experimental.
7. Simulações comparativas.
8. Simulações de longo prazo.
9. Otimização de desempenho.
10. Auditoria integrada final.
Sempre que possível, aproveite o tempo de processamento das simulações para desenvolver atividades independentes.

Utilize worktrees e bancos isolados quando necessário, preservando a versão exata do código de cada ensaio.

Não altere durante uma simulação o código utilizado por ela.
2. Preservação das decisões do Game Director
Permanecem integralmente válidas as decisões dos mandatos anteriores.

Consultar obrigatoriamente:
- CLAUDE.md
- AI_CONTINUITY_GUIDE.md
- TASK.md
- TASK_QUEUE.md
- CHANGELOG_DEV.md
- DECISOES_PENDENTES.md
- DECISOES_PROVISORIAS.md
- Documentos de design pertinentes.
- Relatórios e dados das simulações anteriores.
- Mandatos anteriores.
A hierarquia de autoridade permanece:
1. Decisões explícitas mais recentes do Game Director.
2. Decisões originais anteriores às implementações.
3. Documentos de design aprovados.
4. Especificações técnicas.
5. Planejamento.
6. Código existente.
7. Interpretações dos agentes.
Não reabra decisões anteriormente tomadas.

Não ajuste documentos históricos para justificar comportamentos implementados posteriormente.
Autonomia provisória
As 41 decisões provisórias da sessão anterior permanecem autorizadas para funcionamento e experimentação.

Nenhuma delas precisa de nova confirmação para que você continue trabalhando.

Você poderá modificar parâmetros provisórios e experimentar alternativas, desde que:
- Sejam configuráveis.
- Possuam justificativa.
- Sejam reversíveis.
- Não contrariem decisões definitivas.
- Sejam registradas com seus resultados experimentais.
Novas lacunas de gameplay podem receber soluções provisórias conservadoras para permitir a continuidade do desenvolvimento.

Alterações estruturais que contrariem decisões aprovadas deverão permanecer isoladas como experimentos.
3. Auditoria macroeconômica obrigatória
Esta é a principal prioridade da sessão.

A auditoria independente identificou que o diagnóstico do relatório anterior precisa ser aprofundado.
3.1. Reconciliação monetária
No ensaio base40x90_s1, foram observados:
Conta	Inicial	Final
Jogadores	185.000	94.373,62
Empresas	24.500	113.629,59
União	5.000.000	20.438,31
Estados	500.000	1.967.785,82
Municípios	400.000	3.896.545,43
O saldo governamental consolidado caiu aproximadamente R$ 15.230,44.

Entretanto, a diferença entre revenue_cents e gross_cents no relatório indica aproximadamente R$ 7.684,24 negativos.

Investigar e explicar integralmente a diferença de R$ 7.546,20.

Verificar:
- Janelas temporais.
- Primeira e última observação.
- Fotografias anteriores ao início efetivo do ensaio.
- Dotações.
- Reembolsos.
- Transferências entre governos.
- Reservas.
- Contas de retenção.
- Lançamentos não classificados.
- Liquidações.
- Impostos.
- Subsídios.
- Sumidouros.
- Novas emissões.
Criar reconciliação automatizada entre saldos e fluxos para cada categoria de conta.

Cada centavo precisa possuir origem e destino identificáveis.

Se os bancos anteriores não estiverem disponíveis, reproduzir o cenário original com instrumentação adicional e registrar as limitações da reprodução.
3.2. Matriz de circulação monetária
Criar uma matriz diária, semanal e acumulada de fluxos entre:
- Jogadores.
- Empresas.
- União.
- Estados.
- Municípios.
- Escolas.
- Hospitais.
- Milícias.
- Sistemas militares.
- Reservas.
- Retenções.
- Emissões.
- Sumidouros.
Separar entidades econômicas das respectivas contas contábeis para não duplicar movimentações.

Classificar os fluxos por natureza econômica.

Identificar:
- Quem recebe.
- Quem paga.
- Quanto recebe.
- Quanto permanece acumulado.
- Quais recursos retornam à economia.
- Quais recursos ficam indisponíveis.
- Quais mecanismos retiram dinheiro de circulação.
- Quais lançamentos representam apenas transferência patrimonial.
Produzir visualizações de fluxo e tabelas exportáveis.
3.3. Auditoria dos governos
Investigar especificamente por que a União termina com aproximadamente R$ 20 mil após começar com R$ 5 milhões no cenário de 40 Bots.

Analisar:
- Transferências federais.
- Transferências estaduais.
- Frequência dos repasses.
- Valores escolhidos pelos governantes Bots.
- Critérios de distribuição.
- Utilização efetiva dos orçamentos municipais.
- Recursos ociosos.
- Reservas excessivas.
- Obras não executadas.
- Contratos não utilizados.
- Capacidade fiscal.
- Gastos obrigatórios.
- Disponibilidade de fornecedores.
- Retorno dos recursos públicos ao setor privado.
Verificar se os Bots conseguem administrar orçamento de maneira minimamente racional.

Separar escolhas políticas ruins de erros de implementação ou comportamento artificial dos agentes.

Não implementar redistribuição automática de riqueza apenas para corrigir indicadores.
3.4. Auditoria empresarial
Investigar por que as empresas acumulam dinheiro enquanto a população perde poder de compra.

Produzir por empresa e por setor:
- Receita.
- Lucro bruto.
- Lucro líquido.
- Folha salarial.
- Impostos.
- Estoque.
- Capital de giro.
- Recursos reservados.
- Distribuição de lucros.
- Salário do proprietário.
- Aportes.
- Investimentos.
- Margem operacional.
- Custo unitário.
- Produtividade por funcionário.
- Participação de mercado.
- Caixa ocioso.
- Retorno sobre investimento.
Identificar empresas que concentram riqueza e demonstrar como isso aconteceu.

Verificar se as regras de distribuição de lucros, reservas e salários permitem circulação monetária adequada.
4. Desigualdade e mobilidade econômica
Os ensaios apresentaram indicadores preocupantes.
Indicador	40 Bots	100 Bots
Gini final	0,8925	0,8169
Participação dos 10% mais ricos	83,76%	70,09%
Patrimônio mediano medido	R$ 76,56	R$ 468,27
Investigar a composição dessas fortunas.

A função wealth() de bots/indicators.py aparentemente utiliza uma definição parcial de patrimônio.

Criar indicadores separados para:
- Dinheiro disponível.
- Saldo contábil.
- Patrimônio líquido.
- Patrimônio empresarial.
- Patrimônio imobiliário.
- Estoques.
- Investimentos.
- Títulos públicos.
- Obrigações a receber.
- Dívidas.
- Recursos comprometidos.
Preservar a definição oficial de patrimônio utilizada pelos rankings e apresentar separadamente as métricas experimentais.

Identificar individualmente, nos dados de diagnóstico, os jogadores mais ricos e mais pobres.

Determinar:
- Quantos eram proprietários iniciais.
- Quantos eram trabalhadores.
- Quantos ocuparam cargos políticos.
- Quantos enriqueceram através de salários.
- Quantos enriqueceram através de lucros.
- Quantos abriram empresas depois do início.
- Quantos ascenderam ou caíram de faixa patrimonial.
- Quanto tempo um trabalhador leva para fundar uma empresa.
- Quantos jamais conseguiriam acumular o capital necessário nas condições observadas.
O objetivo não é eliminar a desigualdade.

O objetivo é verificar se existe mobilidade social, possibilidade de recuperação e competição econômica legítima.
5. Auditoria da cadeia alimentar
Reconstruir o custo completo da cadeia produtiva do pão.

Para cada etapa, incluindo produção primária, processamento e Varejo, identificar:
- Matéria-prima.
- Salários.
- Impostos.
- Produtividade.
- Custos unitários.
- Margem de lucro.
- Preço mínimo sustentável.
- Preço anunciado.
- Preço efetivamente negociado.
- Quantidade produzida.
- Estoque disponível.
- Capacidade comercial.
- Desperdício ou recursos ociosos.
Determinar quanto do aumento do preço final é explicado por:
1. Aumento do custo dos insumos.
2. Tributação acumulada.
3. Salários.
4. Escassez.
5. Margens comerciais.
6. Algoritmo de referência dinâmica.
7. Comportamento dos Bots.
8. Concentração empresarial.
9. Falta de concorrência.
Investigar especialmente a possibilidade de o algoritmo de preços e as heurísticas de precificação dos Bots criarem uma realimentação inflacionária.

Auditar bots/business.py::break_even, incluindo a alocação de salários, impostos e custos em empresas multiproduto.
6. Defeitos potenciais identificados pela auditoria independente
6.1. Compras subsidiadas
Em bots/targets.py, a rotina _buy_offer utiliza o dinheiro disponível do jogador como limite do preço anunciado.

Em market/offers.py, o cálculo de capacidade de pagamento considera o subsídio.

Reproduzir o seguinte cenário:
- Jogador com R$ 12.
- Produto anunciado por R$ 20.
- Subsídio aplicável de 50%.
- Custo efetivo de R$ 10.
Verificar se o Bot consegue encontrar e comprar o produto.

Caso o filtro descarte uma oferta acessível, corrigir o comportamento.

Também revisar:
- Quantidade máxima acessível.
- Capacidade comercial.
- Comparação de preços líquidos.
- Disponibilidade financeira da União.
- Subsídios parciais.
- Apresentação do preço ao jogador humano.
- Indicadores de poder de compra.
Criar testes de regressão.
6.2. Referência dinâmica
Auditar market/pricing.py.

Verificar:
- Influência de negócios entre partes relacionadas.
- Concentração de compradores e vendedores.
- Peso excessivo de poucos participantes.
- Ordens de compra que influenciam a referência.
- Estoques indisponíveis para comercialização.
- Produtos reservados.
- Estoque destinado à produção interna.
- Diferenças entre estoque físico e oferta efetiva.
- Manipulação por cancelamento de ordens.
- Comportamento em mercados pouco líquidos.
- Formação de círculos inflacionários.
A separação entre preço-base do catálogo e preço de mercado permanece obrigatória.
6.3. Indicadores de alimentação
Distinguir:
- Preço anunciado do pão.
- Preço efetivamente pago pelo pão.
- Preço médio ponderado.
- Preço de referência.
- Menor custo alimentar por ponto de Nutrição.
- Custo alimentar antes e depois de subsídios.
- Custo alimentar efetivamente acessível ao jogador.
Não identificar automaticamente o alimento mais barato como pão sem registrar qual produto foi utilizado.
7. Auditoria comportamental dos Bots
A simulação de 40 Bots apresentou resultados anormais:
Ação	Quantidade
Nomear substituto político	10.077
Sugerir leis	5.984
Enviar itens	13.872
Comprar ofertas	5.342
Propor contratos	96
Investigar essas frequências detalhadamente.

Identificar:
- Repetição de ações sem benefício real.
- Alternância artificial de substitutos.
- Sugestões legislativas redundantes.
- Transferências excessivas entre jogadores.
- Utilização de ações disponíveis apenas para preencher oportunidades.
- Estratégias degenerativas.
- Recompensas inadequadas.
- Falhas de reconhecimento de prioridades.
- Comportamentos que jogadores humanos dificilmente adotariam.
Implementar mecanismos de decisão orientados por utilidade, contexto, custo de oportunidade e objetivos persistentes.

Evitar cooldowns artificiais de gameplay criados exclusivamente para esconder problemas dos Bots.

Preservar diferenças entre arquétipos.

Avaliar separadamente:
- Trabalhadores.
- Empresários.
- Investidores.
- Acadêmicos.
- Políticos.
- Militares.
- Consumidores.
- Participantes com diferentes tolerâncias ao risco.
Medir se o aprendizado realmente melhora os resultados comparativamente a controles equivalentes.

Bots não podem possuir informações privadas, benefícios ou ações indisponíveis aos humanos.
8. Implementações adicionais autorizadas provisoriamente
R-04 — IPTU
Implementar infraestrutura de cobrança periódica proporcional à avaliação imobiliária.

Respeitar os limites legais anteriormente definidos.

Manter desativado nos cenários econômicos de controle até avaliação dos impactos.
R-05 — Controle de aluguel
Implementar reajuste limitado durante a renovação contratual, respeitando a legislação vigente.
R-06 — Campanhas públicas
Criar estrutura parametrizada de campanhas temporárias.

Implementar uma campanha experimental de saúde pública, com custo, duração, financiamento e efeito configuráveis.

Manter desativada nos cenários de controle.
R-07 — Comunicação
Implementar:
- Mensagens privadas entre jogadores.
- Histórico de mensagens.
- Comunicação contextual em negociações e Requisições Especiais.
- Bloqueio de usuários.
- Denúncias.
- Limites contra spam.
- Permissões e privacidade adequadas.
Não adicionar dependência de LLM aos Bots.
R-08 — Aluguel comercial
Permitir empresas como locatárias de imóveis comerciais compatíveis.

Preservar requisitos imobiliários, zoneamento, estrelas e contratos.

Implementar tratamento de término, inadimplência, falência e desocupação.
R-09 — Presidência provisória
Manter restrições atuais.

Investigar situações em que a ausência prolongada de Presidente eleito impeça permanentemente a tramitação de leis.
R-10 — Documentação
Manter documentos com decisões genuinamente abertas em REVIEW.
R-11 — Hospital
Preservar a regra aprovada de contratos públicos e compras emergenciais no Varejo.

A aquisição emergencial diretamente da Indústria permanece exclusivamente experimental até decisão posterior.
9. Balanceamento experimental do mercado
Implementar parâmetros independentes por categoria para:
- Margem mínima.
- Margem máxima.
- Corredor da referência.
- Limite de variação diária.
- Janela histórica.
- Sensibilidade à demanda.
Preservar a intervenção legislativa e os limites constitucionais.

Utilizar inicialmente a seguinte matriz experimental para alimentos:
Cenário	Subsídio	Teto da referência	Margem superior
A	0%	4×	80%
B	0%	4×	25%
C	0%	2,5×	80%
D	0%	2,5×	25%
E	25%	2,5×	25%
F	50%	2,5×	25%
G	50%	4×	80%
Manter as demais variáveis iguais nesta primeira comparação.

Testar separadamente:
- Variação máxima diária de 2%, 3% e 5%.
- Histórico de 7 e 14 dias.
- Diferentes margens inferiores.
- Subsídio temporário seguido de retirada.
- Subsídio condicionado à disponibilidade fiscal.
- Sistemas sem subsídio.
- Diferentes níveis de competição.
Não transformar automaticamente a configuração com melhor resultado em regra definitiva.

A economia deve ser avaliada também pela capacidade de funcionar sem assistência pública permanente.
10. Balanceamento de salários e condições de vida
Investigar se o salário de um trabalhador iniciante é suficiente para financiar:
- Alimentação.
- Moradia.
- Transporte.
- Educação.
- Lazer.
- Formação de reservas.
- Progressão econômica.
Construir uma cesta de necessidades baseada nos sistemas existentes.

Medir:
- Salário real.
- Poder de compra.
- Renda disponível após despesas essenciais.
- Capacidade de poupança.
- Tempo necessário para adquirir imóvel.
- Tempo necessário para fundar empresa.
- Diferenças entre profissões e níveis de especialização.
Experimentar ajustes salariais, tributários e de produtividade de maneira controlada.

Não elevar indiscriminadamente os salários sem avaliar seus efeitos sobre o custo da produção.
11. Cenários econômicos e sociais
Manter provisoriamente R$ 5.000 por jogador.

Criar cenários reproduzíveis com:
- Pelo menos duas empresas por etapa essencial da cadeia alimentar.
- Concorrência entre fornecedores.
- Empresas de materiais.
- Construtora.
- Produção de materiais escolares.
- Estoque hospitalar inicial.
- Instituições educacionais funcionais.
- Profissionais qualificados suficientes para iniciar os sistemas.
- Governantes elegíveis.
- População com diferentes idades de conta.
- Capital operacional rastreável.
- Trabalhadores com diferentes níveis de experiência.
Evitar que os proprietários iniciais obtenham vantagens recorrentes exclusivas.

Comparar também sociedades com diferentes proporções de empresários e funcionários.
12. Testes de sistemas pouco utilizados
Criar ensaios direcionados para verificar sistemas que quase não apareceram nas simulações anteriores.
Educação
- Produção e aquisição de materiais.
- Contratação de professores.
- Escolas particulares.
- Evolução estrutural.
- Cursos universitários.
- Diplomas.
- Efeito da qualidade escolar.
- Comparação dos quatro modelos de aprendizado.
Militar
- Treinamento e prontidão.
- Contratação de militares.
- Milícias.
- Aquisição de equipamentos.
- Requisições Especiais.
- Ações pacíficas.
- Ações violentas.
- Mobilização.
- Reforços.
- Deposição presidencial.
- Consequências econômicas.
Política
- Eleições completas.
- Alternância de governo.
- Mudanças legais.
- Crises fiscais.
- Vacância simultânea.
- Sucessão.
- Governantes incompetentes.
- Efeitos de políticas econômicas diferentes.
Empresas
- Administração delegada.
- Evolução até cinco estrelas.
- Contratos privados.
- Empresas concorrentes.
- Concentração de mercado.
- Falências em cadeia.
- Recuperação empresarial.
- Entrada de novos concorrentes.
Sociedade madura
- Entrada de novos jogadores após 30, 90 e 180 dias.
- Possibilidade de encontrar trabalho.
- Competição com jogadores veteranos.
- Acesso à educação.
- Recuperação econômica.
- Mobilidade social.
Esses ensaios podem utilizar condições iniciais direcionadas e explicitamente registradas, mantendo as regras normais de funcionamento depois da inicialização.
13. Simulações longas e persistentes
Uma das prioridades técnicas desta sessão é permitir que uma simulação continue depois de uma interrupção real do processo ou da sessão.

Verifique se o mecanismo atual de checkpoint salva somente indicadores ou também permite reconstruir o estado completo da simulação.

Se necessário, implementar persistência integral contendo:
- Banco de dados.
- Relógio.
- Estado dos Bots.
- Estado do aprendizado.
- Geradores aleatórios.
- Cenário.
- Configuração.
- Eventos pendentes.
- Identificação do commit.
- Resultados intermediários.
Criar comandos de retomada.

Validar experimentalmente que uma simulação interrompida e retomada produz resultados equivalentes à execução contínua sob condições determinísticas.

Não depender exclusivamente de bancos descartáveis em diretórios temporários para ensaios longos.

Não publicar bancos com segredos ou dados pessoais.
Duração desejada
População	Duração
40 Bots	90, 180 e 365 dias
100 Bots	90 e 180 dias
250 Bots	90 e 180 dias
500 Bots	Maior período viável
1.000 Bots	Maior período viável
Utilizar cinco sementes nas principais comparações, quando viável.

Realizar triagem inicial em períodos menores.

Priorizar ensaios longos das configurações mais promissoras.

Não interromper todos os ensaios apenas para concluir rapidamente um relatório.

Caso os recursos sejam insuficientes, preservar o progresso e continuar outros trabalhos independentes.
14. Ferramentas de análise e visualização
Criar um painel técnico de diagnóstico econômico, separado da interface comum do jogador.

Disponibilizar visualizações de:
- Circulação monetária.
- Fluxos entre setores.
- Patrimônio.
- Distribuição de renda.
- Gini.
- Mobilidade social.
- Inflação.
- Preços históricos.
- Produção.
- Demanda.
- Emprego.
- Salários.
- Estoques.
- Falências.
- Caixa governamental.
- Despesas públicas.
- Dívida.
- Hospitalizações.
- Formação de empresas.
- Atividade política.
- Comportamento dos Bots.
Permitir comparação entre ensaios.

Disponibilizar exportações em CSV e JSON.

Garantir que indicadores administrativos e informações privadas não sejam acessíveis indevidamente aos jogadores ou utilizados pelos Bots como conhecimento privilegiado.
15. Desempenho
Continuar investigando:
- Consultas repetitivas.
- Uso de memória.
- Contenção no PostgreSQL.
- Processamento paralelo.
- Treinamento dos modelos.
- Processamento de eventos.
- Custo das auditorias.
- Crescimento histórico do banco.
- Eficiência de simulações prolongadas.
A meta permanece sustentar pelo menos 1.000 Bots no relógio acelerado.

Buscar margem operacional de aproximadamente 25% acima da demanda medida.

Realizar benchmarks reproduzíveis.

Não adquirir servidores, contratar serviços externos ou gerar despesas reais.
16. Autonomia operacional
Você possui autorização para:
- Criar branches.
- Criar commits.
- Realizar pushes normais.
- Criar e atualizar PRs.
- Corrigir defeitos.
- Implementar ferramentas.
- Atualizar documentação.
- Executar benchmarks.
- Executar simulações prolongadas.
- Criar migrations.
- Realizar merges autonomamente após validação.
- Implementar decisões provisórias autorizadas.
Manter os critérios de qualidade dos mandatos anteriores.

Executar as suítes PostgreSQL e SQLite nos principais marcos de integração e no estado final.

Continuam proibidos:
- Force push.
- Reescrita de histórico publicado.
- Descarte de trabalho anterior.
- Operações destrutivas sobre dados persistentes.
- Contratação de serviços pagos.
- Publicação externa do jogo.
- Início oficial do Bot Test.
- Alteração definitiva de regras aprovadas sem autorização.
17. Protocolo de trabalho contínuo
O Game Director estará dormindo e não acompanhará esta sessão.

Não aguarde mensagens de confirmação.

Não solicite decisões individuais durante a execução.

Não finalize a sessão imediatamente após completar um único objetivo.

Sempre que concluir uma etapa, faça uma nova avaliação do projeto e prossiga para o próximo trabalho útil.

Quando uma simulação estiver processando, aproveite os recursos disponíveis para executar outras atividades independentes sem comprometer o ensaio.

Quando encontrar um impedimento:
1. Investigue a causa.
2. Consulte decisões anteriores.
3. Tente uma solução técnica alternativa.
4. Utilize uma decisão provisória quando autorizado.
5. Registre o impedimento residual.
6. Continue trabalhando em outro componente.
Publique checkpoints frequentes para preservar o progresso.

Se ocorrer compactação de contexto, recupere o estado pelo repositório e continue automaticamente.

Não encerre simplesmente porque atingiu uma quantidade de commits, PRs, testes ou horas trabalhadas.

Não gere trabalho artificial para consumir tempo.

Utilize toda a capacidade real de execução disponível enquanto houver trabalho significativo.
18. Relatório final obrigatório
Ao terminar, publique um relatório técnico completo no GitHub.

Na conversa, apresente um resumo executivo contendo:
A. Desenvolvimento
- Estado inicial e final.
- Sistemas implementados.
- Sistemas corrigidos.
- PRs e commits.
- Testes executados.
B. Auditoria econômica
- Para onde exatamente foi o dinheiro.
- Por que a União perdeu suas reservas.
- Por que Estados e Municípios acumularam recursos.
- Quem são os jogadores mais ricos.
- Como enriqueceram.
- Por que os trabalhadores empobreceram.
- Quanto custa produzir cada unidade de pão.
- Quanto cada participante da cadeia recebe.
- Qual a contribuição dos impostos, salários, preços e margens.
- Se existe mobilidade econômica.
C. Auditoria dos Bots
- Comportamentos anormais.
- Causas identificadas.
- Correções realizadas.
- Resultados anteriores e posteriores.
- Comparação entre agentes com e sem aprendizado.
D. Simulações
- Todas as configurações utilizadas.
- Sementes.
- Duração solicitada e efetiva.
- Populações.
- Resultados.
- Indicadores comparativos.
- Configurações promissoras.
- Probabilidade observada de crises.
- Limitações.
E. Balanceamento
Apresentar recomendação fundamentada para:
- Capital inicial.
- Salários.
- Preços.
- Impostos.
- Margens.
- Subsídios.
- Produtividade.
- Dotações governamentais.
- Composição da população inicial.
- Quantidade de empresas.
- Estoques necessários.
Distinguir resultados medidos de hipóteses.
F. Pendências do Game Director
Apresentar somente decisões que realmente necessitem de intervenção.

Não solicitar novamente decisões existentes.

Separar decisões estruturais de parâmetros de balanceamento.
G. Próxima sessão
- Trabalho restante.
- Ensaios salvos e retomáveis.
- Comandos necessários.
- Estado das branches.
- Limitações computacionais.
- Motivo objetivo do encerramento.
INSTRUÇÃO FINAL
Inicie agora.

O Game Director estará indisponível durante as próximas horas.

Você não precisa aguardar novas mensagens para trabalhar.

Seu objetivo é avançar o desenvolvimento, investigar profundamente a economia, corrigir defeitos e executar a maior quantidade possível de trabalho útil durante esta sessão.

Não considere uma economia saudável apenas porque o código não apresenta erros.

Não manipule parâmetros exclusivamente para produzir resultados bonitos.

Preserve a complexidade, liberdade econômica, consequências políticas e decisões originais do Polis.

Trabalhe continuamente até atingir os limites reais de execução da plataforma ou esgotar todas as atividades significativas autorizadas.