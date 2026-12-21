# -*- coding: utf-8 -*-
"""Pontos elétricos (modo livre, pré-visualização em planta e por parede).

Fluxo:
1. Lê ambientes, níveis, quadros, portas, janelas, famílias e os pontos já
   modelados (sem alterar nada).
2. Abre a janela de pré-visualização; o usuário insere, ajusta e exclui pontos,
   inclusive os que já estavam no modelo.
3. Só se o usuário aprovar, aplica tudo numa única transação.
"""
from pyrevit import forms, revit

from engtools import config
from engtools.eletrica import criacao, leitura
from engtools.eletrica.janela_pontos import JanelaPontos

TITULO = u"EngTools | Pontos"

doc = revit.doc
cfg = config.carregar("eletrica")
NOME_ALTURA = cfg.get("parametro_altura", criacao.PARAMETRO_ALTURA_PADRAO)
dados = leitura.ler(doc, NOME_ALTURA)

if not dados.ambientes:
    forms.alert(
        u"Nenhum ambiente colocado e fechado foi encontrado neste modelo.\n"
        u"Crie os ambientes (Rooms) antes de usar a ferramenta.",
        title=TITULO,
        exitscript=True,
    )

janela = JanelaPontos(dados, cfg)
janela.ShowDialog()

# Guarda as famílias escolhidas para a próxima vez (fica fora da pasta do plugin).
ultimas = {}
for tipo, sid in janela.familia_escolhida.items():
    for i, nome in dados.simbolos.get(tipo, []):
        if i == sid:
            ultimas[tipo] = nome
try:
    config.salvar_preferencias("eletrica", {"ultimas_familias": ultimas})
except Exception:
    pass  # preferência é conveniência; não deve impedir a modelagem

if janela.aprovado:
    r = criacao.aplicar_alteracoes(doc, janela.pontos, janela.excluidos, dados, NOME_ALTURA)
    mensagem = (u"Criados: {0} | Atualizados: {1} | Excluídos: {2}\n"
                u"Use Ctrl+Z para desfazer tudo, se precisar.").format(r.criados, r.atualizados, r.excluidos)
    detalhes = []
    if r.erros:
        detalhes.append(u"Alguns pontos não foram processados:")
        detalhes.extend(r.erros[:20])
    if r.avisos:
        detalhes.append(u"Avisos:")
        detalhes.extend(r.avisos)
    if detalhes:
        forms.alert(mensagem, sub_msg=u"\n".join(detalhes), title=TITULO)
    else:
        forms.alert(mensagem, title=TITULO)
