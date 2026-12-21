# -*- coding: utf-8 -*-
"""Pontos elétricos (etapa 2a: modo livre, pré-visualização em planta).

Fluxo:
1. Lê ambientes, níveis, quadros e famílias do modelo (sem alterar nada).
2. Abre a janela de pré-visualização; o usuário insere e ajusta os pontos.
3. Só se o usuário aprovar, cria os pontos numa única transação.
"""
from pyrevit import forms, revit

from engtools import config
from engtools.eletrica import criacao, leitura
from engtools.eletrica.janela_pontos import JanelaPontos

TITULO = u"EngTools | Pontos"

doc = revit.doc
dados = leitura.ler(doc)

if not dados.ambientes:
    forms.alert(
        u"Nenhum ambiente colocado e fechado foi encontrado neste modelo.\n"
        u"Crie os ambientes (Rooms) antes de usar a ferramenta.",
        title=TITULO,
        exitscript=True,
    )

cfg = config.carregar("eletrica")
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
    criados, erros, avisos = criacao.criar_pontos(
        doc, janela.pontos, dados, cfg.get("parametro_altura", criacao.PARAMETRO_ALTURA_PADRAO)
    )
    mensagem = u"{0} ponto(s) criado(s). Use Ctrl+Z para desfazer, se precisar.".format(criados)
    detalhes = []
    if erros:
        detalhes.append(u"Alguns pontos não foram criados:")
        detalhes.extend(erros[:20])
    if avisos:
        detalhes.append(u"Avisos:")
        detalhes.extend(avisos)
    if detalhes:
        forms.alert(mensagem, sub_msg=u"\n".join(detalhes), title=TITULO)
    else:
        forms.alert(mensagem, title=TITULO)
