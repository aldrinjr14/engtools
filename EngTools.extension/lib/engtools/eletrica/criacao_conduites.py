# -*- coding: utf-8 -*-
"""Modelagem dos conduítes no Revit, depois da aprovação.

Uma única transação: um Ctrl+Z desfaz tudo. Dentro dela, cada ligação, curva e
conexão tem uma subtransação: se uma parte falhar, só ela é desfeita.
"""
from Autodesk.Revit.DB import BuiltInParameter, ElementId, SubTransaction, Transaction, XYZ
from Autodesk.Revit.DB.Electrical import Conduit
import System

from engtools.eletrica.leitura import PES_PARA_M

TOLERANCIA = 0.003  # pés (cerca de 1 mm)


class Resultado(object):
    def __init__(self):
        self.ligacoes = 0
        self.tubos = 0
        self.curvas = 0
        self.erros = []
        self.avisos = []


def _pes(p):
    return XYZ(p[0] / PES_PARA_M, p[1] / PES_PARA_M, p[2] / PES_PARA_M)


def _ponta(tubo, ponto):
    """Conector da ponta do tubo mais próxima do ponto."""
    return min(list(tubo.ConnectorManager.Connectors), key=lambda c: c.Origin.DistanceTo(ponto))


def _tentar(doc, acao):
    """Roda `acao` numa subtransação. Retorna None se deu certo ou a mensagem do erro."""
    st = SubTransaction(doc)
    st.Start()
    try:
        acao()
        doc.Regenerate()
        st.Commit()
        return None
    except Exception as ex:
        if st.HasStarted() and not st.HasEnded():
            st.RollBack()
        return u"{0}".format(ex)


def _conectar(doc, tubo, ponto, conector):
    """Liga a ponta do tubo ao conector da família, sem deixar nada sair do lugar."""
    dono = doc.GetElement(ElementId(System.Int64(conector.chave[0])))
    alvo = dono.MEPModel.ConnectorManager.Lookup(conector.chave[1])
    antes = alvo.Origin
    ponta = _ponta(tubo, ponto)
    ponta.ConnectTo(alvo)
    doc.Regenerate()
    alvo = dono.MEPModel.ConnectorManager.Lookup(conector.chave[1])
    if alvo.Origin.DistanceTo(antes) > TOLERANCIA:
        raise Exception(u"a conexão deslocaria a família")


def _criar_ligacao(doc, lig, nivel, r, nome):
    pts = [_pes(p) for p in lig.rota.pontos]
    tipo = ElementId(System.Int64(lig.tipo_id))
    tubos = []

    def criar_tubos():
        for p, q in zip(pts, pts[1:]):
            tubo = Conduit.Create(doc, tipo, p, q, nivel.Id)
            tubo.get_Parameter(BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM).Set(lig.diametro / PES_PARA_M)
            tubos.append(tubo)

    erro = _tentar(doc, criar_tubos)
    if erro:
        r.erros.append(u"{0}: {1}".format(nome, erro))
        return
    r.ligacoes += 1
    r.tubos += len(tubos)

    for k in range(len(tubos) - 1):
        def curva(k=k):
            doc.Create.NewElbowFitting(_ponta(tubos[k], pts[k + 1]), _ponta(tubos[k + 1], pts[k + 1]))
        erro = _tentar(doc, curva)
        if erro:
            r.avisos.append(u"{0}: curva {1} não criada ({2})".format(nome, k + 1, erro))
        else:
            r.curvas += 1

    for tubo, ponto, con, el in ((tubos[0], pts[0], lig.rota.inicio, lig.a),
                                 (tubos[-1], pts[-1], lig.rota.fim, lig.b)):
        if con.chave is None or con.superficie:
            continue  # já avisado na pré-visualização
        erro = _tentar(doc, lambda: _conectar(doc, tubo, ponto, con))
        if erro:
            r.avisos.append(u"{0}: sem conexão com {1} ({2})".format(nome, el.nome, erro))


def criar(doc, ligacoes, dados):
    """ligacoes: [(nivel_id, Ligacao)]. Só modela as que têm rota."""
    r = Resultado()
    t = Transaction(doc, u"EngTools: conduítes")
    t.Start()
    try:
        for nivel_id, lig in ligacoes:
            if lig.rota is None:
                continue
            nome = u"{0} - {1}".format(lig.a.nome, lig.b.nome)
            _criar_ligacao(doc, lig, dados.base.revit_niveis[nivel_id], r, nome)
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return r
