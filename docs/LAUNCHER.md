# Launcher desktop — 0.5.4-dev

Launcher experimental para configurar e operar o adaptador 3DS sem digitar
comandos repetidamente. Interface em português; Python 3.10+ e Tkinter.
Não incorpora o motor de renderização: ao executar um título, o backend
continua responsável pela janela do jogo, áudio, entrada e layout das telas.

## Ubuntu / Linux

No checkout do DualScreenNative:

```bash
sudo apt install python3-tk
python3 -m tools.launcher
```

O Tkinter não precisa de pip. Se já estiver disponível, não é preciso instalar
outro pacote. O recompilador continua sendo uma dependência externa; o
launcher não baixa nem modifica automaticamente o checkout do backend.

O padrão Linux é `nathsou`, com a pasta irmã `../3dsrecomp-linux` calculada
a partir do repositório, exatamente como nos comandos do adaptador.
No Windows, a opção `ctrnative` exige o checkout e as ferramentas
[documentadas aqui](BACKEND_3DS.md).

## Windows

Em um terminal PowerShell no checkout, use o Python oficial com Tcl/Tk:

```powershell
py -3 -m tools.launcher
```

Python de terceiros sem Tk não é suficiente. A interface não instala
automaticamente o backend. Ainda não há instalador EXE, pacote .deb ou APK.

## Teste do DSN Probe

No Linux, confira a pasta de uma instalação confiável do backend nathsou
e clique em **Baixar e testar homebrew**. O botão ignora qualquer jogo
selecionado e usa exclusivamente o DSN Probe do projeto. Não é preciso
baixar o ZIP de uma execução do Actions ou fazer login no GitHub.

- A primeira tentativa usa o [3DSX público](https://raw.githubusercontent.com/lfdjs/DualScreenNative/74f741eba3bac6db6595baf6c639e368e84c847d/homebrew/releases/probe-0.4.2/dsn_probe.3dsx)
  fixado em uma revisão. Sem rede, o launcher usa a cópia de
  `homebrew/releases/probe-0.4.2/dsn_probe.3dsx` recebida com o Git.
- O launcher valida tamanho, assinatura de formato e SHA-256. Ele reutiliza
  o cache validado em `~/.dualscreen-native/homebrew/a9485e0e7352/dsn_probe.3dsx`.
- O launcher inspeciona o arquivo e, com nathsou no Linux, executa doctor,
  build e run em sequência. Se uma etapa falhar, o processo para e registra o
  erro. **Parar** interrompe o teste. **Exportar log** salva o registro inteiro.
- Se aparecer a janela do Probe, confira o cubo na tela superior e os dados na
  inferior. Teste o mouse, a tecla X para áudio e Enter para sair. Uma saída
  sem erro não comprova a renderização. Consulte o [guia](HOMEBREW_3DS.md).
- No Windows ou com outro provedor, **Baixar e inspecionar homebrew** termina
  após conferir o arquivo. O backend CTRNative atual não recebe 3DSX.

## Pastas com espaços no Linux

Na versão 0.5.2, mantenha a pasta configurada e repita **Baixar e testar
homebrew**. Para outro arquivo, escolha **Recompilar** antes de **Executar**.
O executável anterior conserva o caminho usado pelo CMake. A primeira
recompilação usa espaço adicional em `~/.dualscreen-native/cache/nathsou/`.
O launcher reutiliza a revisão Git local e compartilha o diretório de saves
com o checkout original. Consulte os [detalhes técnicos](BACKEND_3DS.md).

## Conferência automática do ExHeader

Ao selecionar um arquivo ou clicar em **Inspecionar cabeçalho**, confira
**ExHeader · SHA-256** no painel **Inspeção do arquivo**. O launcher compara
o SHA-256 dos 1.024 bytes do ExHeader padrão, como estão no disco, com o
valor declarado no NCCH. A leitura é local e preserva o arquivo original.

| Resultado | Interpretação |
| --- | --- |
| CONFERE | Os 1.024 bytes correspondem ao hash declarado. A verificação não cobre o restante da imagem. |
| DIVERGE | Os valores diferem. O teste isolado não distingue criptografia, alteração dos dados ou erro de metadados. |
| Ausente | O NCCH declara tamanho zero para o ExHeader. |
| Sem hash, Tamanho atípico ou Fora dos limites | Não há como comparar com segurança. |
| Indisponível | O conteúdo externo do CIA impede a leitura do NCCH. |
| Não se aplica | O arquivo é um homebrew 3DSX. |

O campo `exheader_status` registra o resultado no log. A indicação de
**Criptografia declarada** continua independente. A conferência não muda
a disponibilidade de **Recompilar** e **Executar**.

## Diagnóstico aprofundado

1. Abra **Diagnóstico aprofundado** na coluna esquerda. Se já houver um
   arquivo selecionado, ele será o primeiro item.
2. Use **Adicionar arquivos** quantas vezes precisar, inclusive em pastas
   diferentes. **Remover da lista** preserva os arquivos no disco. Selecione
   uma linha para conferir o caminho local e o ID disponível.
3. Clique em **Analisar**. A janela mostra o progresso de cada item.
   A leitura integral pode demorar. **Parar** preserva as linhas concluídas.
   Um arquivo inválido ou ausente não interrompe os demais.
4. Use **Exportar relatório** para criar um novo arquivo de texto. Os itens
   seguem a ordem da tabela e incluem IDs de programa quando disponíveis.
   O relatório omite nomes, caminhos e hashes completos.

| Coluna | O que verificar |
| --- | --- |
| NCCH declara | Indicação de criptografia do cabeçalho interno. |
| ExHeader | Comparação dos 1.024 bytes com o hash declarado. |
| TMD · 0 | Conteúdo principal do CIA em relação ao hash do registro zero. |
| Tabela | Tabela de informações do TMD em relação ao hash do cabeçalho do TMD. |
| Registros | Grupo que contém o registro zero em relação ao hash da tabela. |
| G. ExH, G. NCCH, G. arq. | Grupos do ExHeader, do programa interno e do arquivo completo, respectivamente. |

Compare os grupos apenas na mesma coluna e execução. Dois arquivos podem
ter o mesmo grupo de NCCH e grupos diferentes de arquivo completo. Nesse
caso, o programa comparado é igual e os arquivos diferem fora dele.
O traço indica que a medição não está disponível ou não se aplica.
Os hashes do TMD são referências internas. A análise não autentica o
pacote nem determina a causa de uma divergência. Um resultado **CONFERE**
no ExHeader não libera a recompilação quando o NCCH declara criptografia.

## Fluxo

1. Selecione o arquivo local autorizado (.3ds, .cci, .cxi, .cia ou .3dsx).
   A inspeção de cabeçalho é automática e somente leitura.
2. Confira formato, criptografia, tamanho e Program/Title ID, se disponível.
   Ações de plan/build/run são bloqueadas para criptografia declarada ou
   formatos não aceitos pelo provedor/sistema selecionado.
3. Confira o checkout e escolha **Verificar ambiente** (doctor). O resultado
   verifica apenas pré-requisitos básicos.
4. **Planejar** imprime o comando preparado e os caminhos de saída. Não
   executa o backend. **Recompilar** inicia o build. **Executar** solicita a
   execução (no Linux é preciso ter concluído o build correspondente).
   Cada ação chama o adaptador CLI existente, que volta a verificar cabeçalho,
   checkout, host e demais condições aplicáveis. Não alteramos o runtime.
5. Leia stdout/stderr no console. **Parar** solicita interrupção da árvore
   do processo do launcher (POSIX: grupo de processos; Windows: taskkill).
   Processos que se destacarem do grupo, ou processos externos, podem
   precisar ser encerrados manualmente. Um build cancelado pode deixar cache
   parcial; não há exclusão automática.
6. **Exportar log** copia o log completo da última operação; limpar o
   console não apaga o arquivo. Após o run, contadores de linhas lazy e FPS
   observado do DSN Probe são mostrados quando disponíveis. Zero mensagens
   lazy não prova cobertura AOT de 100%; nenhuma métrica de FPS é inventada.

Os logs de cada operação ficam em `~/.dualscreen-native/logs`.
Podem conter caminhos locais, IDs e saída do backend. Não são enviados
automaticamente. **Salvar configuração** grava apenas os caminhos do backend
em `~/.dualscreen-native/launcher.json`, sem guardar o arquivo escolhido.
Não há solicitação de chaves, firmware ou material protegido.

## Validação

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
xvfb-run -a python3 -m tools.launcher --smoke-test
```

O teste de interface executa o adaptador de inspeção em cabeçalhos mínimos
originais sintéticos (não são homebrews executáveis). Confere a mudança de
layout de provedores, seleção do arquivo, estados do ExHeader e bloqueio por criptografia. Testes
de subprocesso cobrem logs, cancelamento e vetores de comando com espaços.
O CI testa a janela no Windows e no Linux e gera uma captura no Linux.
Nenhum teste de interface comprova gameplay comercial ou compatibilidade GPU.

Nintendo DS e Android continuam no roadmap. CIA e 3DSX estão habilitados
somente para nathsou/Linux, conforme os limites do adaptador. Contadores
exclusivos de instruções guest AOT ainda não estão disponíveis.
