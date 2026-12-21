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

from engtools.eletrica import marca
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


def _aplicar_altura(doc, inst, nivel, altura_m, nome_parametro_altura, simbolo, sem_parametro):
    altura = altura_m / PES_PARA_M
    if _definir_altura_da_familia(inst, nome_parametro_altura, altura):
        _fixar_deslocamento(doc, inst, nivel, 0.0)
    else:
        if altura_m > 1e-9:
            sem_parametro.add(simbolo.FamilyName)
        _fixar_deslocamento(doc, inst, nivel, altura)


def _criar(doc, p, simbolo, nivel, nome_parametro_altura, sem_parametro):
    if not simbolo.IsActive:
        simbolo.Activate()
        doc.Regenerate()
    x = p.x / PES_PARA_M
    y = p.y / PES_PARA_M
    inst = doc.Create.NewFamilyInstance(XYZ(x, y, nivel.Elevation), simbolo, nivel, StructuralType.NonStructural)
    _aplicar_altura(doc, inst, nivel, p.altura, nome_parametro_altura, simbolo, sem_parametro)
    if abs(p.rotacao) > 1e-9:
        eixo = Line.CreateBound(XYZ(x, y, 0), XYZ(x, y, 1))
        ElementTransformUtils.RotateElement(doc, inst.Id, eixo, p.rotacao)
    marca.gravar_tipo(inst, p.tipo)
    return inst


def _atualizar(doc, inst, p, simbolo, nivel, nome_parametro_altura, sem_parametro):
    """Leva um ponto existente ao estado da pré-visualização (mesmo elemento)."""
    if inst.Symbol.Id != simbolo.Id:
        if not simbolo.IsActive:
            simbolo.Activate()
        inst.ChangeTypeId(simbolo.Id)
    doc.Regenerate()
    atual = inst.Location.Point
    x = p.x / PES_PARA_M
    y = p.y / PES_PARA_M
    if abs(atual.X - x) > 1e-7 or abs(atual.Y - y) > 1e-7:
        ElementTransformUtils.MoveElement(doc, inst.Id, XYZ(x - atual.X, y - atual.Y, 0))
    giro = p.rotacao - inst.Location.Rotation
    if abs(giro) > 1e-7:
        eixo = Line.CreateBound(XYZ(x, y, 0), XYZ(x, y, 1))
        ElementTransformUtils.RotateElement(doc, inst.Id, eixo, giro)
    _aplicar_altura(doc, inst, nivel, p.altura, nome_parametro_altura, simbolo, sem_parametro)
    marca.gravar_tipo(inst, p.tipo)


class Resultado(object):
    def __init__(self):
        self.criados = 0
        self.atualizados = 0
        self.excluidos = 0
        self.erros = []
        self.avisos = []


def aplicar_alteracoes(doc, pontos, excluidos, dados, nome_parametro_altura=PARAMETRO_ALTURA_PADRAO):
    """Cria os pontos novos, atualiza os existentes alterados e exclui os removidos.

    Tudo numa única transação: um Ctrl+Z desfaz todas as mudanças de uma vez.
    Se a luminária mudou de nível, o elemento é recriado no nível novo
    (o Revit não troca o nível de uma família baseada em nível com segurança).
    """
    r = Resultado()
    sem_parametro = set()
    t = Transaction(doc, u"EngTools: pontos elétricos")
    t.Start()
    try:
        for p in excluidos:
            el = dados.revit_elementos.get(p.elemento_id)
            if el is None or not el.IsValidObject:
                continue
            try:
                doc.Delete(el.Id)
                r.excluidos += 1
            except Exception as ex:
                r.erros.append(u"Excluir {0}: {1}".format(p.elemento_id, ex))
        for p in pontos:
            if p.existente and not p.alterado:
                continue
            simbolo = dados.revit_simbolos.get(p.simbolo_id)
            nivel = dados.revit_niveis.get(p.nivel_id)
            if simbolo is None or nivel is None:
                r.erros.append(u"Ponto sem família ou nível definido (ignorado).")
                continue
            try:
                if not p.existente:
                    _criar(doc, p, simbolo, nivel, nome_parametro_altura, sem_parametro)
                    r.criados += 1
                    continue
                inst = dados.revit_elementos.get(p.elemento_id)
                if inst is None or not inst.IsValidObject:
                    r.erros.append(u"Ponto {0} não existe mais no modelo.".format(p.elemento_id))
                    continue
                if p.original is not None and p.nivel_id != p.original[5]:
                    doc.Delete(inst.Id)
                    _criar(doc, p, simbolo, nivel, nome_parametro_altura, sem_parametro)
                else:
                    _atualizar(doc, inst, p, simbolo, nivel, nome_parametro_altura, sem_parametro)
                r.atualizados += 1
            except Exception as ex:
                r.erros.append(u"{0}: {1}".format(p.tipo, ex))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    r.avisos = [
        u'A família "{0}" não tem o parâmetro "{1}"; a altura foi aplicada como deslocamento do nível.'.format(f, nome_parametro_altura)
        for f in sorted(sem_parametro)
    ]
    return r
