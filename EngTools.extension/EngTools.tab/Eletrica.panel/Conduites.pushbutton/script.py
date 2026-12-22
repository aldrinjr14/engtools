# -*- coding: utf-8 -*-
"""Conduítes entre dois elementos, por forro, piso ou parede.

1. Lê ambientes, pontos, quadros, conectores e tipos de conduíte (sem alterar nada).
2. Abre a pré-visualização; o usuário clica na origem e no destino de cada ligação.
3. Só se o usuário aprovar, modela tudo numa única transação.
"""
from pyrevit import forms, revit

from engtools import config
from engtools.eletrica import criacao, criacao_conduites, leitura_conduites
from engtools.eletrica.janela_conduites import JanelaConduites

TITULO = u"EngTools | Conduítes"

doc = revit.doc
cfg = config.carregar("eletrica")
dados = leitura_conduites.ler(doc, cfg.get("parametro_altura", criacao.PARAMETRO_ALTURA_PADRAO))

if not dados.tipos:
    forms.alert(u"Este modelo não tem nenhum tipo de conduíte.", title=TITULO, exitscript=True)
if sum(len(e) for e in dados.elementos.values()) < 2:
    forms.alert(
        u"São necessários pelo menos dois elementos (pontos dentro de ambientes ou quadros).\n"
        u"Use a ferramenta Pontos primeiro.",
        title=TITULO,
        exitscript=True,
    )

janela = JanelaConduites(dados, cfg)
janela.ShowDialog()

if janela.aprovado:
    try:
        config.salvar_preferencias("eletrica", {"conduite": {
            "tipo_escolhido": janela.tipo_nome,
            "so_90_por_tipo": janela.so90_por_tipo,
            "ultimo_diametro": janela._diametro()[0],
        }})
    except Exception:
        pass  # preferência é conveniência; não deve impedir a modelagem
    r = criacao_conduites.criar(doc, janela.todas(), dados)
    mensagem = (u"Ligações: {0} | Tubos: {1} | Curvas: {2}\n"
                u"Use Ctrl+Z para desfazer tudo, se precisar.").format(r.ligacoes, r.tubos, r.curvas)
    detalhes = []
    if r.erros:
        detalhes.append(u"Não modeladas:")
        detalhes.extend(r.erros[:20])
    if r.avisos:
        detalhes.append(u"Avisos:")
        detalhes.extend(r.avisos[:20])
        if len(r.avisos) > 20:
            detalhes.append(u"... e mais {0}.".format(len(r.avisos) - 20))
    if detalhes:
        forms.alert(mensagem, sub_msg=u"\n".join(detalhes), title=TITULO)
    else:
        forms.alert(mensagem, title=TITULO)
