# EngTools

Ferramentas para o Revit, reunidas num só pacote e separadas por áreas. É uma extensão do [pyRevit](https://github.com/pyrevitlabs/pyRevit).

- **Revit:** 2026
- **Requisito:** pyRevit instalado
- **Não precisa de:** Git nem permissão de administrador

## Instalação

1. Baixe o arquivo [`install.bat`](https://github.com/aldrinjr14/engtools/raw/main/install.bat).
2. Dê dois cliques nele. Se o Windows mostrar o aviso do SmartScreen, clique em **Mais informações > Executar assim mesmo**.
3. Abra o Revit. A aba **EngTools** aparece na ribbon.

O instalador baixa a versão mais recente, copia a extensão para `%APPDATA%\EngTools` e registra essa pasta no pyRevit. Você pode rodá-lo de novo a qualquer momento para reinstalar.

## Atualização

No Revit, use **EngTools > Sistema > Atualizar**. O botão compara a versão instalada com a publicada aqui, baixa a nova versão e recarrega o pyRevit.

## Ferramentas

| Painel | Botão | Status |
|--------|-------|--------|
| Elétrica | Pontos | modo livre: planta e vista por parede (com portas e janelas), cotas clicáveis, edição dos pontos já modelados. Modo NBR 5410: sugere o mínimo de tomadas e luz por ambiente (v0.5.0) |
| Elétrica | Conduítes | liga dois elementos por forro, piso ou parede: planta do pavimento, vista por parede, perfil da ligação, curvas e conexão com as famílias; tipo de eletroduto à escolha, com modo só de 90° para os rígidos (v0.7.0) |
| Sistema | Atualizar | pronto |

## Estrutura

```
EngTools.extension/
  EngTools.tab/
    Eletrica.panel/       # painel "Elétrica"
    Sistema.panel/        # painel "Sistema" (Atualizar)
  lib/engtools/           # código compartilhado entre os botões
  config/eletrica.json    # padrões editáveis (alturas, conduítes, ambientes)
tools/install.ps1         # instalação e atualização (usado pelo .bat e pelo botão)
install.bat               # instalador
VERSION                   # versão publicada (o botão Atualizar lê este arquivo)
```

## Desenvolvimento

No computador de desenvolvimento, registre a pasta do repositório direto no pyRevit, sem passar pelo instalador:

```
pyrevit extensions paths add "C:\caminho\para\engtools"
```

Assim, cada alteração aparece depois de um **Reload** no pyRevit.

**Para publicar uma versão nova:** suba o número em `VERSION` (ex.: `0.1.0` → `0.2.0`) e envie para a `main`. Os botões Atualizar passam a oferecer a nova versão.

> Repositório público: nunca versionar modelos de clientes, arquivos `.rvt`, credenciais ou dados pessoais.
