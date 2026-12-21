# -*- coding: utf-8 -*-
"""Leitura da versão instalada e da versão publicada no GitHub.

A versão fica num arquivo de texto simples, `VERSION`, na raiz do repositório
(ex.: 0.1.0). O botão Atualizar compara a versão local com a publicada.
"""
import os

REPO = "aldrinjr14/engtools"
BRANCH = "main"
URL_VERSAO_REMOTA = "https://raw.githubusercontent.com/{0}/{1}/VERSION".format(REPO, BRANCH)


def pasta_raiz():
    """Pasta que contém EngTools.extension, tools/ e VERSION.

    Este arquivo fica em <raiz>/EngTools.extension/lib/engtools/versao.py,
    então a raiz está três níveis acima da pasta dele.
    """
    aqui = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(aqui, "..", "..", ".."))


def versao_local():
    caminho = os.path.join(pasta_raiz(), "VERSION")
    if not os.path.exists(caminho):
        return None
    with open(caminho, "r") as arquivo:
        return arquivo.read().strip()


def versao_remota():
    """Baixa o arquivo VERSION do GitHub. Retorna None se não houver internet."""
    # WebClient é do .NET. No .NET 8 (Revit 2026) fica num assembly separado.
    from engtools.dotnet import carregar
    carregar("System.Net.WebClient", "System.Net", "System")
    from System.Net import WebClient
    cliente = WebClient()
    try:
        # Evita receber uma versão antiga em cache.
        cliente.Headers.Add("Cache-Control", "no-cache")
        return cliente.DownloadString(URL_VERSAO_REMOTA).strip()
    except Exception:
        return None
    finally:
        cliente.Dispose()


def para_tupla(versao):
    """'0.10.2' -> (0, 10, 2), para comparar versões corretamente."""
    try:
        return tuple(int(parte) for parte in versao.split("."))
    except Exception:
        return (0,)
