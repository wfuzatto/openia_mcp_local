# Plano estratégico de integração

## Interface web entregue

O painel é servido pelo próprio FastAPI e reutiliza a fila SQLite e o processamento Codex. A interface permite enviar textos, acompanhar o estado e consultar respostas por UUID. O piloto é local e pode coexistir com o XAMPP. A publicação para múltiplos usuários permanece condicionada à autenticação e ao controle de acesso por pedido.

## Decisão e objetivo

O piloto atende um sistema de confiança operado pelo titular da conta no mesmo PC. O objetivo é eliminar a cópia manual de textos entre dois aplicativos. O sistema envia um pedido, mantém seu próprio identificador de negócio e recupera a resposta com o ID da ponte. O primeiro caso de uso recomendado é resumir ou classificar textos já autorizados, com revisão humana antes de qualquer ação de negócio.

O requisito que orienta a arquitetura é iniciar o processamento na chegada, com login ChatGPT e sem chave da plataforma OpenAI. O modo automático usa uma sessão Codex separada por pedido. O modo MCP mantém a possibilidade de atendimento assistido no Work. O chat atual não recebe notificações nem compartilha seu contexto com o consumidor local. Para disparos em uma conversa elegível na nuvem, avaliar em outro projeto [MCP Events](https://developers.openai.com/plugins/build/mcp-events), com autenticação, servidor acessível, assinaturas e aprovação do workspace.

## Escopo e critérios

| Área | Incluído no piloto | Condição para ampliar |
| --- | --- | --- |
| Comunicação | Texto em JSON, um cliente, uma máquina, respostas assíncronas | Mapear campos, volume, identidade e sigilo do sistema de origem |
| Processamento | Um atendimento por vez, sessão efêmera e tempo limite | Medir tempo por tarefa e consumo do plano com carga real |
| Persistência | SQLite local, reservas com vencimento e chaves idempotentes | Migrar para banco transacional compartilhado se houver múltiplos servidores |
| Operação | Cliente de referência, saúde, recuperação após queda, execução manual | Supervisão, cotas, alertas e autenticação adequadas antes de serviço contínuo |
| Segurança | Acesso local com segredo, isolamento lógico, sem ferramentas de shell solicitadas | Ambiente dedicado e revisão de permissões antes de qualquer integração externa |

Ficam fora da versão inicial o envio de arquivos, memória entre sessões, alterações em ERP, execução remota de comandos, acesso público, múltiplos clientes independentes e disponibilidade garantida. Um cliente autorizado pode consumir a franquia e consultar qualquer ID conhecido da instância. Não usar esta versão como serviço compartilhado.

## Fluxo e garantias

1. O sistema de origem escolhe uma chave opaca por operação e persiste a relação entre a chave e o pedido. Evitar dados pessoais nos identificadores.
2. A API verifica a origem, a autenticação e o formato. Uma transação SQLite registra a mensagem e uma impressão digital do conteúdo. A confirmação HTTP significa que a solicitação foi aceita.
3. Um sinal local acorda o consumidor. Uma transação reserva o pedido mais antigo e cria um ticket temporário. Se o processo cair entre a gravação e o sinal, a varredura de recuperação ou o reinício retoma a fila.
4. O consumidor confirma o login ChatGPT, envia o texto pela entrada padrão e coleta a saída final em uma pasta temporária. Somente o ticket válido pode registrar resultado ou erro. Cada pedido independe dos anteriores.
5. O cliente consulta por ID, valida o estado terminal e decide o uso da resposta. Respostas do modelo devem ser tratadas como dados não confiáveis. Em particular, nunca executar como código, SQL ou instrução administrativa.

A persistência impede duplicação normal durante a retenção. Uma queda após a inferência e antes do registro da resposta pode repetir o trabalho. Há no máximo três reservas por pedido e uma conclusão válida. Para efeitos externos futuros, o sistema de destino deverá garantir idempotência própria.

## Entregas e responsáveis propostos

| Etapa | Responsável | Entrega e critério de avanço |
| --- | --- | --- |
| 1. Protótipo local entregue | Desenvolvimento | API e MCP, cliente, testes automatizados, ciclo real com login ChatGPT e repetição sem novo processamento |
| 2. Adaptador do sistema, 1 a 2 dias úteis | Equipe do sistema | Definir campos e vinte exemplos sem dados sensíveis. Persistir chave e ID, tratar erros e mostrar estados ao operador. |
| 3. Piloto assistido, 5 dias úteis | Operador e produto | Avaliar precisão, tempo, falhas e consumo em amostra acordada. Rever manualmente todas as saídas. |
| 4. Servidor dedicado, 2 a 4 dias úteis após aprovação | Infraestrutura e segurança | Confirmar direitos de uso e identidade autorizada, isolar o usuário, validar túnel e interrupção, testar reinício e restauração |
| 5. Operação contínua | Responsável pelo serviço | Revisão semanal de qualidade e franquia, validação após cada troca de CLI e revisão mensal de acessos |

Os prazos são estimativas de planejamento. Dependem do acesso ao sistema de origem, da infraestrutura e da aprovação do uso. O repositório entrega o contrato e o cliente genérico. A adaptação ao sistema de origem depende de conhecer a tecnologia e o fluxo desse sistema.

## Indicadores e decisão de continuidade

Metas propostas para o piloto, ainda sem garantia de serviço.

| Indicador | Como verificar | Meta inicial |
| --- | --- | --- |
| Tempo de aceite | Medir o POST no cliente em loopback | p95 inferior a 500 ms |
| Início sem fila | Medir até a primeira leitura de running ou done em amostra com consultas de 200 ms | p95 inferior a 2 s |
| Conclusão de textos curtos | Medir até o estado terminal com menos de 1.000 caracteres de entrada | p95 inferior a 90 s |
| Qualidade | Operador marca respostas úteis sem correção | Ao menos 18 de 20 |
| Repetição e acesso | Repetir a chave e testar token errado | Mesma operação em todas as repetições e zero acessos indevidos |
| Consumo | Comparar o painel do plano antes e depois de lotes controlados | Permanecer no orçamento definido pelo titular |

O piloto deve ser interrompido se houver exposição de dados, ações inesperadas, cobrança não aprovada ou consumo incompatível com a franquia. Se o tempo médio for 15 segundos, um consumidor teria capacidade teórica de quatro itens por minuto, antes de limites e falhas. Medir com o caso real antes de dimensionar. O custo total inclui plano ou créditos aplicáveis, máquina, energia, rede, manutenção e revisão humana. Não se presume uso ilimitado.

## Riscos e decisões de controle

| Risco | Controle atual | Próximo controle |
| --- | --- | --- |
| Login vence ou a franquia se esgota | Falha explícita, sem trocar para chave de API | Pausar ingresso por falhas consecutivas e alertar o operador |
| Pedido tenta acessar o computador | Entrada via stdin, configuração restrita e pasta temporária | Máquina virtual dedicada sem documentos ou permissões extras |
| Acesso indevido ao banco | Loopback, token e exclusão do Git | ACL específica, criptografia do volume e política de retenção aprovada |
| Indisponibilidade | Fila persistente e retomada por reserva | Supervisor local e ensaio de recuperação |
| Resposta inadequada | Escopo de texto e revisão humana | Contratos de saída e validação por tipo de tarefa |
| Mudança da CLI | Testes e versão de referência documentada | Homologação em instância separada antes de atualizar |

A decisão de migrar exige aprovação dos indicadores, classificação dos dados, dono do serviço e revisão do método de autenticação. Para automação organizacional, verificar [autenticação do Codex](https://learn.chatgpt.com/docs/authentication) e as permissões do plano. Uma conta individual não deve ser compartilhada entre usuários.
