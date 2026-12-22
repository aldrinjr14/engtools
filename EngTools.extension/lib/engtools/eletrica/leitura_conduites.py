# -*- coding: utf-8 -*-
"""Leitura do modelo para a ferramenta Conduítes (não altera nada)."""
from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    ConnectorType,
    Domain,
    FilteredElementCollector,
    LocationCurve,
    LocationPoint,
)
from Autodesk.Revit.DB.Electrical import Conduit, ConduitSizeSettings, ConduitType

from engtools.eletrica import leitura
from engtools.eletrica import modelo as m
from engtools.eletrica.conduites import Conector, Elemento
from engtools.eletrica.leitura import PES_PARA_M, id_int


class DadosConduites(object):
    def __init__(self):
        self.base = None        # leitura.DadosModelo (ambientes, níveis, aberturas)
        self.elementos = {}     # nivel_id -> [Elemento]
        self.tipos = []         # [(id, nome)] tipos de conduíte
        self.diametros = {}     # tipo_id -> [(nominal_m, raio_de_curvatura_m)]
        self.existentes = []    # [((x, y, z), (x, y, z))] conduítes já no modelo
        self.revit_tipos = {}


def _xyz(p):
    return (p.X * PES_PARA_M, p.Y * PES_PARA_M, p.Z * PES_PARA_M)


def _donos(doc, el):
    """O elemento e as famílias compartilhadas dentro dele (podem ter os conectores)."""
    donos = [el]
    try:
        for sub in el.GetSubComponentIds():
            donos.append(doc.GetElement(sub))
    except Exception:
        pass
    return donos


def _conectores(doc, el):
    saida = []
    for dono in _donos(doc, el):
        try:
            conjunto = dono.MEPModel.ConnectorManager.Connectors
        except Exception:
            continue  # sem modelo MEP: não tem conectores
        for con in conjunto:
            try:
                if con.Domain != Domain.DomainCableTrayConduit:
                    continue
                superficie = con.ConnectorType != ConnectorType.End
                z = con.CoordinateSystem.BasisZ  # aponta para fora da caixa
                saida.append(Conector((id_int(dono.Id), con.Id), _xyz(con.Origin), (z.X, z.Y, z.Z),
                                      superficie or not con.IsConnected, superficie))
            except Exception:
                continue
    return saida


def _ler_elementos(doc, d):
    base = d.base
    elevacoes = dict((i, e) for i, _, e in base.niveis)
    por_id = dict((a.id, a) for a in base.ambientes)
    for p in base.existentes:
        amb = por_id[p.ambiente_id]
        el = base.revit_elementos[p.elemento_id]
        z = elevacoes[p.nivel_id] + p.altura
        nome = u"{0} {1} ({2})".format(m.NOMES_TIPO[p.tipo], p.elemento_id, amb.rotulo())
        d.elementos.setdefault(amb.nivel_id, []).append(
            Elemento(p.elemento_id, p.tipo, nome, (p.x, p.y, z), amb, p.rotacao, _conectores(doc, el)))

    quadros = FilteredElementCollector(doc).OfCategory(
        BuiltInCategory.OST_ElectricalEquipment).WhereElementIsNotElementType()
    for eq in quadros:
        loc = eq.Location
        if not isinstance(loc, LocationPoint):
            continue
        sala = doc.GetRoomAtPoint(loc.Point)
        amb = por_id.get(id_int(sala.Id)) if sala else None
        nivel_id = amb.nivel_id if amb else id_int(eq.LevelId)
        conectores = _conectores(doc, eq)
        pos = _xyz(loc.Point)
        if conectores:  # a altura dos conectores é mais fiel que a do ponto de inserção
            pos = (pos[0], pos[1], sum(c.pos[2] for c in conectores) / len(conectores))
        marca = leitura._texto_parametro(eq, BuiltInParameter.ALL_MODEL_MARK)
        nome = u"Quadro {0}".format(marca or id_int(eq.Id))
        d.elementos.setdefault(nivel_id, []).append(
            Elemento(id_int(eq.Id), "quadro", nome, pos, amb, 0.0, conectores))


def _ler_tipos(doc, d):
    tamanhos = {}  # norma -> [(nominal, raio)]
    for par in ConduitSizeSettings.GetConduitSizeSettings(doc):
        lista = []
        for t in par.Value:
            if t.UsedInSizeLists:
                lista.append((t.NominalDiameter * PES_PARA_M, t.BendRadius * PES_PARA_M))
        tamanhos[par.Key] = sorted(lista)
    todos = sorted(set(t for lista in tamanhos.values() for t in lista))
    for tipo in FilteredElementCollector(doc).OfClass(ConduitType):
        i = id_int(tipo.Id)
        nome = leitura._texto_parametro(tipo, BuiltInParameter.SYMBOL_NAME_PARAM) or u"?"
        familia = tipo.FamilyName or u"Conduíte"
        d.tipos.append((i, u"{0} : {1}".format(familia, nome)))
        d.revit_tipos[i] = tipo
        norma = None
        par = tipo.get_Parameter(BuiltInParameter.CONDUIT_STANDARD_TYPE_PARAM)
        if par is not None:
            norma = par.AsValueString()
        d.diametros[i] = tamanhos.get(norma) or todos
    d.tipos.sort(key=lambda t: t[1])


def ler(doc, nome_parametro_altura):
    d = DadosConduites()
    d.base = leitura.ler(doc, nome_parametro_altura)
    _ler_elementos(doc, d)
    _ler_tipos(doc, d)
    for c in FilteredElementCollector(doc).OfClass(Conduit):
        if isinstance(c.Location, LocationCurve):
            curva = c.Location.Curve
            d.existentes.append((_xyz(curva.GetEndPoint(0)), _xyz(curva.GetEndPoint(1))))
    return d
