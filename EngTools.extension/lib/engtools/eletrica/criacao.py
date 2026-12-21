# -*- coding: utf-8 -*-
"""Criação dos pontos no Revit, depois da aprovação na pré-visualização.

Tudo acontece numa única transação: se algo der muito errado, nada é criado;
se der certo, um Ctrl+Z desfaz todos os pontos de uma vez.
"""
from Autodesk.Revit.DB import (
    BuiltInParameter,
    ElementTransformUtils,
    Line,
    Transaction,
    XYZ,
)
from Autodesk.Revit.DB.Structure import StructuralType

from engtools.eletrica.leitura import PES_PARA_M


def criar_pontos(doc, pontos, dados):
    """Cria os pontos. Retorna (quantidade_criada, [mensagens de erro])."""
    criados = 0
    erros = []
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
                # Altura acima do nível ("Elevação a partir do nível").
                elev = inst.get_Parameter(BuiltInParameter.INSTANCE_ELEVATION_PARAM)
                if elev is not None and not elev.IsReadOnly:
                    elev.Set(p.altura / PES_PARA_M)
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
    return criados, erros
