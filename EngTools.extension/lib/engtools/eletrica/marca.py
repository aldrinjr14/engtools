# -*- coding: utf-8 -*-
"""Marca invisível (Extensible Storage) nos pontos criados pelo EngTools.

Guarda o tipo do ponto (tomada, lógica, luminária de teto ou de parede) no
próprio elemento. Assim, ao abrir a ferramenta de novo, ela sabe exatamente o
que cada ponto é. Pontos sem a marca (criados antes da v0.4.1 ou à mão) têm o
tipo deduzido pela categoria e pela posição.
"""
import System
from Autodesk.Revit.DB.ExtensibleStorage import AccessLevel, Entity, Schema, SchemaBuilder

GUID = System.Guid("6f1d2a7c-4e3b-4c1a-9d6e-2b8f0c5a7e91")
NOME = "EngToolsPontoEletrico"
CAMPO = "tipo"


def _schema(criar=False):
    sc = Schema.Lookup(GUID)
    if sc is None and criar:
        b = SchemaBuilder(GUID)
        b.SetSchemaName(NOME)
        b.SetReadAccessLevel(AccessLevel.Public)
        b.SetWriteAccessLevel(AccessLevel.Public)
        b.AddSimpleField(CAMPO, System.String)
        sc = b.Finish()
    return sc


def ler_tipo(elemento):
    """Tipo gravado no elemento, ou None se ele não tiver a marca."""
    try:
        sc = _schema()
        if sc is None:
            return None
        ent = elemento.GetEntity(sc)
        if ent is None or not ent.IsValid():
            return None
        valor = ent.Get[System.String](CAMPO)
        return valor or None
    except Exception:
        return None


def gravar_tipo(elemento, tipo):
    """Grava o tipo (precisa estar dentro de uma transação). Falha em silêncio."""
    try:
        ent = Entity(_schema(criar=True))
        ent.Set[System.String](CAMPO, tipo)
        elemento.SetEntity(ent)
        return True
    except Exception:
        return False
