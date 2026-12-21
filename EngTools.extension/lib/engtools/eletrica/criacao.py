# -*- coding: utf-8 -*-
"""Criação dos pontos no Revit, depois da aprovação na pré-visualização.

Tudo acontece numa única transação: se algo der muito errado, nada é criado;
se der certo, um Ctrl+Z desfaz todos os pontos de uma vez.
"""
from Autodesk.Revit.DB import (
    BuiltInParameter,
    ElementTransformUtils,
    Line,
    StorageType,
    Transaction,
    XYZ,
)
from Autodesk.Revit.DB.Structure import StructuralType

from engtools.eletrica.leitura import PES_PARA_M


PARAMETRO_ALTURA_PADRAO = u"Altura do Ponto"
# Parâmetros de "deslocamento a partir do nível" que o Revit usa, conforme a família.
PARAMETROS_DESLOCAMENTO = (
    BuiltInParameter.INSTANCE_ELEVATION_PARAM,
    BuiltInParameter.INSTANCE_FREE_HOST_OFFSET_PARAM,
)


def _definir_altura_da_familia(inst, nome_parametro, altura_pes):
    """Grava a altura no parâmetro da família (ex.: "Altura do Ponto"). True se conseguiu."""
    if not nome_parametro:
        return False
    par = inst.LookupParameter(nome_parametro)
    if par is None or par.IsReadOnly or par.StorageType != StorageType.Double:
        return False
    return bool(par.Set(altura_pes))


def _fixar_deslocamento(doc, inst, nivel, deslocamento_pes):
    """Deixa o ponto exatamente a `deslocamento_pes` acima do nível.

    Zera/ajusta o parâmetro de deslocamento e confere a posição real depois:
    se ainda sobrar diferença (algumas famílias somam a cota do nível duas vezes),
    move o elemento na vertical para corrigir.
    """
    for bip in PARAMETROS_DESLOCAMENTO:
        par = inst.get_Parameter(bip)
        if par is not None and not par.IsReadOnly:
            par.Set(deslocamento_pes)
    doc.Regenerate()
    local = inst.Location
    ponto = getattr(local, "Point", None)
    if ponto is None:
        return
    diferenca = (nivel.Elevation + deslocamento_pes) - ponto.Z
    if abs(diferenca) > 1e-6:
        ElementTransformUtils.MoveElement(doc, inst.Id, XYZ(0, 0, diferenca))


def criar_pontos(doc, pontos, dados, nome_parametro_altura=PARAMETRO_ALTURA_PADRAO):
    """Cria os pontos. Retorna (quantidade_criada, [mensagens de erro], [avisos]).

    Altura: se a família tiver o parâmetro `nome_parametro_altura` (instância),
    a altura vai nele e o ponto fica no nível (deslocamento zero). Se não tiver,
    a altura vira o deslocamento a partir do nível.
    """
    criados = 0
    erros = []
    sem_parametro = set()
    t = Transaction(doc, u"EngTools: pontos elétricos")
    t.Start()
    try:
        for p in pontos:
            simbolo = dados.revit_simbolos.get(p.simbolo_id)
            nivel = dados.revit_niveis.get(p.nivel_id)
            if simbolo is None or nivel is None:
                erros.append(u"Ponto sem família ou nível definido (ignorado).")
                continue
            try:
                if not simbolo.IsActive:
                    simbolo.Activate()
                    doc.Regenerate()
                x = p.x / PES_PARA_M
                y = p.y / PES_PARA_M
                inst = doc.Create.NewFamilyInstance(XYZ(x, y, nivel.Elevation), simbolo, nivel, StructuralType.NonStructural)
                altura = p.altura / PES_PARA_M
                if _definir_altura_da_familia(inst, nome_parametro_altura, altura):
                    _fixar_deslocamento(doc, inst, nivel, 0.0)
                else:
                    if p.altura > 1e-9:
                        sem_parametro.add(simbolo.FamilyName)
                    _fixar_deslocamento(doc, inst, nivel, altura)
                if abs(p.rotacao) > 1e-9:
                    eixo = Line.CreateBound(XYZ(x, y, 0), XYZ(x, y, 1))
                    ElementTransformUtils.RotateElement(doc, inst.Id, eixo, p.rotacao)
                criados += 1
            except Exception as ex:
                erros.append(u"{0}: {1}".format(p.tipo, ex))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    avisos = [
        u'A família "{0}" não tem o parâmetro "{1}"; a altura foi aplicada como deslocamento do nível.'.format(f, nome_parametro_altura)
        for f in sorted(sem_parametro)
    ]
    return criados, erros, avisos
