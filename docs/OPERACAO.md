# Operação do piloto

## Painel web

Com a ponte em execução, abra http://127.0.0.1:18741/ no navegador. O painel envia pedidos, acompanha a execução e consulta resultados por UUID. O endereço usa a porta da ponte, que pode ser alterada com `--port`.

O painel funciona ao lado do XAMPP. O FastAPI serve HTML, CSS e JavaScript. Não é necessário copiar arquivos para `htdocs` ou iniciar o Apache para usar o painel. O serviço Python precisa ficar ativo e o Codex deve estar autenticado. A porta 18741 não conflita com a porta padrão do Apache.

O acesso direto é limitado ao computador local. Qualquer usuário local com acesso ao endereço pode enviar pedidos e consultar IDs conhecidos. Para publicar na internet ou liberar acesso direto pela rede, será necessário implementar autenticação de usuários, autorização por pedido, HTTPS e limites por usuário. O túnel SSH abaixo continua disponível para acesso autorizado à API.

O painel utiliza sessão assinada e proteção CSRF. O histórico mostra os 50 pedidos mais recentes. Guarde o UUID para consultar uma resposta ainda retida no banco. Uma sessão expirada exige recarregar a página.

## Inicialização e diagnóstico

Execute os comandos na pasta do repositório. O ambiente de referência é o mesmo usuário que fez login ChatGPT no Codex CLI. O servidor não instala serviços, tarefas agendadas, regras de firewall ou inicialização automática.

```powershell
codex login status
.\.venv\Scripts\python.exe -m bridge
```

Em outro terminal, consulte a saúde sem imprimir o token.

```powershell
$headers = @{ Authorization = 'Bearer ' + (Get-Content -Raw .runtime/client.token).Trim() }
Invoke-RestMethod -Uri 'http://127.0.0.1:18741/health' -Headers $headers | ConvertTo-Json
```

Em modo automático, espere `worker_alive` verdadeiro. Use uma única instância por banco. Se a porta estiver ocupada, verifique se a instância já está em uso. Para outra porta, passe `--port 18742` ao servidor e ao cliente. Em modo Work, o consumidor é externo e `worker_alive` fica nulo.

| Sintoma | Procedimento |
| --- | --- |
| O POST caiu antes da resposta | Repetir a mesma chave e mensagem. Evitar gerar uma nova chave enquanto o resultado for incerto. |
| Muitos pedidos aguardando | Reduzir o envio. São aceitos até 100 ativos. Um consumidor executa um por vez. |
| `processing_failed` | Verificar login, acesso à internet, franquia, compatibilidade dos argumentos da CLI e limite da saída. Repetir com chave nova somente após corrigir a causa. |
| `timeout` | O limite da inferência é 300 s. Reduzir o texto ou dividir o pedido antes de reenviar. O tempo de fila é adicional. |
| `out_of_scope` | Pedido recusado pelo atendimento manual. Rever escopo. |
| `lease_expired` | Três reservas expiraram. Verificar reinícios e duração do atendimento. |
| `expired` | O pedido passou sete dias aguardando. Confirmar sua validade antes de reenviar. |
| O programa caiu | Reiniciar na mesma pasta. Pendências voltam automaticamente no modo automático. Uma reserva abandonada pode aguardar até 600 s e o próximo ciclo local de manutenção de até 30 s. |

## Dados e segredos

O diretório privado `.runtime` guarda o token e `jobs.sqlite3`. A API não envia prompts em URLs nem imprime corpos nos registros de acesso. As mensagens ficam em texto claro na fila até conclusão ou falha terminal. A ponte limpa o campo de entrada ao concluir, mas respostas, chaves, metadados e resumos criptográficos ficam no banco por até sete dias após o encerramento, com remoção na próxima manutenção. A remoção lógica não garante apagamento físico. Logs da CLI e retenção no provedor seguem suas próprias configurações.

Proteja a conta local, o diretório e os backups com controle de acesso e criptografia de disco. Evite segredos em argumentos de terminal e dados sensíveis em testes. O cliente demonstra o transporte. Para uso real, gere o JSON no backend e carregue o segredo por arquivo protegido ou cofre. Não inclua o token no frontend. O servidor recusa requisições com Origin e ignora cabeçalhos de proxy.

Para trocar o token, pare a API, revogue o acesso dos clientes anteriores, remova somente `.runtime/client.token` e reinicie. A ponte gera outro segredo. Atualize os clientes por um canal seguro. Em caso de suspeita de vazamento, suspenda também o envio, confira consumo e avalie o alcance do incidente.

## Migração para máquina dedicada

1. Use um computador ou VM privados, com usuário de baixo privilégio, acesso permitido pelo plano e sem arquivos pessoais. Instale o projeto a partir do commit homologado. Faça o login naquele host pelo fluxo oficial. Nunca copie a pasta de autenticação do PC.
2. Valide a saúde e o exemplo do README no próprio servidor. Mantenha o serviço em loopback. Para atender outro PC confiável, uma opção é um encaminhamento SSH autorizado até o host dedicado. Exige servidor SSH configurado e identidade exclusiva, preferencialmente limitada ao encaminhamento dessa porta.
3. No PC cliente, confirme a identidade do host e abra o túnel. Substitua o usuário e o nome do servidor pelos dados reais.

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18742:127.0.0.1:18741 usuario@servidor-interno
```

4. Com esse terminal aberto, use no cliente o token próprio da ponte do servidor, fornecido em arquivo protegido. O cliente precisa apenas do Python e de `client.py`.

```powershell
python client.py --port 18742 --token-file C:\Segredos\ponte.token "Responda apenas OK"
```

5. Confirme que não existe acesso direto pela rede à porta 18741. Encerre o túnel e verifique que o cliente perde o acesso. Teste reinício, limites e restauração antes de usar dados reais. O túnel e o servidor dedicado não fazem parte da instalação de teste.

## Retorno à versão anterior

Suspenda a origem, aguarde a fila esvaziar e pare API e MCP. Guarde uma cópia protegida do SQLite com os processos parados. Registre o commit e a versão da CLI. Prepare outra pasta com a versão anterior e seu próprio ambiente virtual. Restaure o banco compatível e mantenha apenas um consumidor ativo. Valide saúde e uma operação sintética antes de liberar a origem. Se restaurar um backup antigo, reconcilie IDs com o sistema de origem para evitar reprocessar pedidos já atendidos.
