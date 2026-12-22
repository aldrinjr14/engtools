# -*- coding: utf-8 -*-
"""Leitura do modelo do Revit para a ferramenta Elétrica.

Converte o que interessa do Revit (em pés, a unidade interna da API) para os
objetos simples de `modelo.py` (em metros).
"""
from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    FamilyPlacementType,
    FamilySymbol,
    FamilyInstance,
    FilteredElementCollector,
    Level,
    LocationPoint,
    RevitLinkInstance,
    SpatialElementBoundaryOptions,
    StorageType,
    XYZ,
)

from engtools.eletrica import marca
from engtools.eletrica.modelo import TIPOS, Abertura, Ambiente, Ponto, ambiente_do_ponto, distancia_ao_contorno

PES_PARA_M = 0.3048

# Categorias onde procurar tipos de família para cada tipo de ponto.
CATEGORIAS_TIPO = {
    "tomada": [BuiltInCategory.OST_ElectricalFixtures],
    "logica": [
        BuiltInCategory.OST_DataDevices,
        BuiltInCategory.OST_CommunicationDevices,
        BuiltInCategory.OST_TelephoneDevices,
        BuiltInCategory.OST_ElectricalFixtures,
    ],
    "lum_teto": [BuiltInCategory.OST_LightingFixtures],
    "lum_parede": [BuiltInCategory.OST_LightingFixtures, BuiltInCategory.OST_LightingDevices],
}


def id_int(element_id):
    """Número de um ElementId. No Revit 2024+ é .Value; antes era .IntegerValue."""
    try:
        return element_id.Value
    except AttributeError:
        return element_id.IntegerValue


def _texto_parametro(elemento, bip):
    p = elemento.get_Parameter(bip)
    return p.AsString() if p else None


class DadosModelo(object):
    """Tudo o que a janela precisa, lido uma vez ao abrir a ferramenta."""

    def __init__(self):
        self.ambientes = []   # [Ambiente]
        self.niveis = []      # [(id, nome, elevacao_m)] em ordem de altura
        self.quadros = []     # [dict(nome, x, y, nivel_id, ambiente_id)]
        self.simbolos = {}    # tipo -> [(id, "Família : Tipo")]
        self.aberturas = []   # [Abertura] portas e janelas do modelo e dos vínculos
        self.avisos = []      # problemas de leitura que não impedem o uso
        self.existentes = []  # [Ponto] pontos que já estão no modelo
        self.fora_de_ambiente = 0  # pontos existentes que não caem em nenhum ambiente
        self.revit_elementos = {}  # id -> elemento, dos pontos existentes
        # Objetos do Revit por id, usados só na hora de criar os elementos.
        self.revit_niveis = {}
        self.revit_simbolos = {}


def ler(doc, nome_parametro_altura=u"Altura do Ponto"):
    dados = DadosModelo()
    _ler_niveis(doc, dados)
    _ler_ambientes(doc, dados)
    _ler_quadros(doc, dados)
    _ler_simbolos(doc, dados)
    _ler_aberturas(doc, dados)
    _ler_existentes(doc, dados, nome_parametro_altura)
    return dados


def _ler_niveis(doc, dados):
    niveis = list(FilteredElementCollector(doc).OfClass(Level))
    niveis.sort(key=lambda n: n.Elevation)
    for n in niveis:
        i = id_int(n.Id)
        dados.niveis.append((i, n.Name, n.Elevation * PES_PARA_M))
        dados.revit_niveis[i] = n


def _ler_ambientes(doc, dados):
    opcoes = SpatialElementBoundaryOptions()
    salas = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).WhereElementIsNotElementType()
    for sala in salas:
        # Ignora ambientes não colocados ou não fechados (área zero).
        if sala.Location is None or sala.Area <= 0:
            continue
        loops = []
        for contorno in sala.GetBoundarySegments(opcoes) or []:
            pts = []
            for seg in contorno:
                # Tessellate transforma arcos em vários pontos; retas dão só as pontas.
                tess = list(seg.GetCurve().Tessellate())
                for p in tess[:-1]:  # o último ponto é o início do próximo segmento
                    pts.append((p.X * PES_PARA_M, p.Y * PES_PARA_M))
            if len(pts) >= 3:
                loops.append(pts)
        if not loops:
            continue
        nivel = sala.Level
        try:
            pe_direito = sala.UnboundedHeight * PES_PARA_M
        except Exception:
            pe_direito = 0.0
        dados.ambientes.append(Ambiente(
            id=id_int(sala.Id),
            nome=_texto_parametro(sala, BuiltInParameter.ROOM_NAME) or u"",
            numero=sala.Number or u"",
            nivel_id=id_int(nivel.Id) if nivel else None,
            nivel_nome=nivel.Name if nivel else u"",
            loops=loops,
            altura=pe_direito if pe_direito > 0.1 else None,
        ))
    dados.ambientes.sort(key=lambda a: (a.nivel_nome, a.numero, a.nome))


def _ler_quadros(doc, dados):
    equipamentos = FilteredElementCollector(doc).OfCategory(
        BuiltInCategory.OST_ElectricalEquipment).WhereElementIsNotElementType()
    for eq in equipamentos:
        loc = eq.Location
        if not isinstance(loc, LocationPoint):
            continue
        pt = loc.Point
        sala = doc.GetRoomAtPoint(pt)
        nome = _texto_parametro(eq, BuiltInParameter.ELEM_FAMILY_AND_TYPE_PARAM) or u"Quadro"
        marca = _texto_parametro(eq, BuiltInParameter.ALL_MODEL_MARK)
        dados.quadros.append({
            "nome": u"{0} ({1})".format(marca, nome) if marca else nome,
            "x": pt.X * PES_PARA_M,
            "y": pt.Y * PES_PARA_M,
            "nivel_id": id_int(eq.LevelId),
            "ambiente_id": id_int(sala.Id) if sala else None,
        })


def _ler_simbolos(doc, dados):
    for tipo, categorias in CATEGORIAS_TIPO.items():
        lista = []
        vistos = set()
        for cat in categorias:
            simbolos = FilteredElementCollector(doc).OfClass(FamilySymbol).OfCategory(cat)
            for s in simbolos:
                i = id_int(s.Id)
                if i in vistos:
                    continue
                # Só famílias baseadas em nível (as do Aldrin não dependem de parede).
                if s.Family.FamilyPlacementType != FamilyPlacementType.OneLevelBased:
                    continue
                vistos.add(i)
                nome_tipo = _texto_parametro(s, BuiltInParameter.SYMBOL_NAME_PARAM) or u"?"
                lista.append((i, u"{0} : {1}".format(s.FamilyName, nome_tipo)))
                dados.revit_simbolos[i] = s
        lista.sort(key=lambda item: item[1])
        dados.simbolos[tipo] = lista


# Portas e janelas ----------------------------------------------------------

def _parametros(*nomes):
    """BuiltInParameters pelo nome, ignorando os que não existirem nesta versão do Revit."""
    return tuple(getattr(BuiltInParameter, n) for n in nomes if hasattr(BuiltInParameter, n))


LARGURA = _parametros("DOOR_WIDTH", "WINDOW_WIDTH", "FAMILY_WIDTH_PARAM", "FAMILY_ROUGH_WIDTH_PARAM")
ALTURA = _parametros("DOOR_HEIGHT", "WINDOW_HEIGHT", "FAMILY_HEIGHT_PARAM", "FAMILY_ROUGH_HEIGHT_PARAM")


def _valor_pes(elementos, bips):
    """Primeiro valor numérico positivo encontrado (instância antes do tipo)."""
    for el in elementos:
        if el is None:
            continue
        for bip in bips:
            try:
                p = el.get_Parameter(bip)
            except Exception:
                p = None
            if p is not None and p.HasValue:
                v = p.AsDouble()
                if v > 1e-6:
                    return v
    return None


def _medidas_pela_caixa(fi, doc_origem):
    """Largura, peitoril e altura pela caixa envolvente (quando faltam parâmetros)."""
    bb = fi.get_BoundingBox(None)
    if bb is None:
        return None, None, None
    mao = fi.HandOrientation
    cantos = [(x, y) for x in (bb.Min.X, bb.Max.X) for y in (bb.Min.Y, bb.Max.Y)]
    proj = [c[0] * mao.X + c[1] * mao.Y for c in cantos]
    largura = max(proj) - min(proj)
    base = 0.0
    nivel = doc_origem.GetElement(fi.LevelId)
    if nivel is not None:
        base = nivel.Elevation
    return largura, bb.Min.Z - base, bb.Max.Z - bb.Min.Z


def _abertura(fi, doc_origem, transformacao, tipo, origem):
    loc = fi.Location
    if not isinstance(loc, LocationPoint):
        return None
    centro = loc.Point
    mao = fi.HandOrientation
    if transformacao is not None:
        centro = transformacao.OfPoint(centro)
        mao = transformacao.OfVector(mao)
    simbolo = fi.Symbol
    largura = _valor_pes([fi, simbolo], LARGURA)
    altura = _valor_pes([fi, simbolo], ALTURA)
    peitoril = None
    p = fi.get_Parameter(BuiltInParameter.INSTANCE_SILL_HEIGHT_PARAM)
    if p is not None and p.HasValue:
        peitoril = p.AsDouble()
    if largura is None or altura is None or peitoril is None:
        l2, p2, a2 = _medidas_pela_caixa(fi, doc_origem)
        largura = largura or l2
        altura = altura or a2
        peitoril = peitoril if peitoril is not None else (p2 if tipo == "janela" else 0.0)
    if not largura or not altura:
        return None
    nome = u"{0} : {1}".format(fi.Symbol.FamilyName, fi.Name)
    if origem:
        nome = u"{0} [{1}]".format(nome, origem)
    cota = None  # z do nível da abertura, já na posição do vínculo
    nivel = doc_origem.GetElement(fi.LevelId)
    if nivel is not None:
        base = XYZ(0, 0, nivel.Elevation)
        cota = (transformacao.OfPoint(base) if transformacao is not None else base).Z * PES_PARA_M
    return Abertura(
        tipo,
        (centro.X * PES_PARA_M, centro.Y * PES_PARA_M),
        (mao.X, mao.Y),
        largura * PES_PARA_M,
        max(peitoril or 0.0, 0.0) * PES_PARA_M,
        altura * PES_PARA_M,
        nome,
        cota,
    )


def _coletar_aberturas(doc_origem, transformacao, origem, dados):
    for cat, tipo in ((BuiltInCategory.OST_Doors, "porta"), (BuiltInCategory.OST_Windows, "janela")):
        elementos = FilteredElementCollector(doc_origem).OfCategory(cat).OfClass(FamilyInstance)
        for fi in elementos:
            try:
                ab = _abertura(fi, doc_origem, transformacao, tipo, origem)
            except Exception:
                ab = None
            if ab is not None:
                dados.aberturas.append(ab)


def _ler_aberturas(doc, dados):
    """Portas e janelas do próprio modelo e dos modelos vinculados (Revit Link)."""
    _coletar_aberturas(doc, None, None, dados)
    for vinculo in FilteredElementCollector(doc).OfClass(RevitLinkInstance):
        try:
            doc_vinculo = vinculo.GetLinkDocument()
        except Exception:
            doc_vinculo = None
        if doc_vinculo is None:
            continue  # vínculo descarregado
        try:
            _coletar_aberturas(doc_vinculo, vinculo.GetTotalTransform(), u"vínculo", dados)
        except Exception as ex:
            dados.avisos.append(u"Vínculo {0}: {1}".format(vinculo.Name, ex))


# Pontos já modelados -------------------------------------------------------

CATEGORIAS_LOGICA = (
    BuiltInCategory.OST_DataDevices,
    BuiltInCategory.OST_CommunicationDevices,
    BuiltInCategory.OST_TelephoneDevices,
)
NA_PAREDE = 0.05  # m: ponto a até 5 cm do contorno é considerado de parede


def _categoria(el):
    try:
        return el.Category.BuiltInCategory  # Revit 2023 ou mais novo
    except Exception:
        return None


def _deduzir_tipo(el, sid, dados, perto_da_parede):
    """Tipo de um ponto sem marca do EngTools: pela categoria e pela posição."""
    cat = _categoria(el)
    if cat in CATEGORIAS_LOGICA:
        return "logica"
    if cat in (BuiltInCategory.OST_LightingFixtures, BuiltInCategory.OST_LightingDevices):
        return "lum_parede" if perto_da_parede else "lum_teto"
    if cat == BuiltInCategory.OST_ElectricalFixtures:
        return "tomada"
    for tipo in TIPOS:  # qualquer outra: o primeiro tipo que lista esta família
        if any(i == sid for i, _ in dados.simbolos.get(tipo, [])):
            return tipo
    return None


def _ler_existentes(doc, dados, nome_parametro_altura):
    """Pontos já no modelo, para editar, mover ou excluir na pré-visualização.

    Entram as instâncias das famílias que aparecem nas listas da ferramenta
    (baseadas em nível), do próprio modelo (não de vínculos), dentro de algum ambiente.
    """
    elevacoes = dict((i, e) for i, _, e in dados.niveis)
    vistos = set()
    categorias = set()
    for lista in CATEGORIAS_TIPO.values():
        categorias.update(lista)
    for cat in categorias:
        elementos = FilteredElementCollector(doc).OfCategory(cat).OfClass(FamilyInstance)
        for el in elementos:
            i = id_int(el.Id)
            if i in vistos:
                continue
            vistos.add(i)
            sid = id_int(el.Symbol.Id)
            if sid not in dados.revit_simbolos:
                continue  # família que a ferramenta não usa (ex.: hospedada em parede)
            loc = el.Location
            if not isinstance(loc, LocationPoint):
                continue
            nivel_id = id_int(el.LevelId)
            if nivel_id not in elevacoes:
                continue
            pt = loc.Point
            xy = (pt.X * PES_PARA_M, pt.Y * PES_PARA_M)
            amb = ambiente_do_ponto(dados.ambientes, xy, elevacoes[nivel_id], elevacoes)
            if amb is None:
                dados.fora_de_ambiente += 1
                continue
            perto = distancia_ao_contorno(amb, xy) <= NA_PAREDE
            tipo = marca.ler_tipo(el) or _deduzir_tipo(el, sid, dados, perto)
            if tipo is None:
                continue
            par = el.LookupParameter(nome_parametro_altura) if nome_parametro_altura else None
            if par is not None and par.StorageType == StorageType.Double:
                altura = par.AsDouble() * PES_PARA_M
            else:
                altura = pt.Z * PES_PARA_M - elevacoes[nivel_id]
            p = Ponto(tipo, xy[0], xy[1], altura, amb.id, sid, nivel_id, loc.Rotation)
            p.elemento_id = i
            p.marcar_original()
            dados.existentes.append(p)
            dados.revit_elementos[i] = el
