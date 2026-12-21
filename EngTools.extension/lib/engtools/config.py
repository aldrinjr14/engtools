# -*- coding: utf-8 -*-
"""Configurações do EngTools.

Duas camadas:
1. Padrões: EngTools.extension/config/<nome>.json (vem com o plugin e é
   substituído a cada atualização).
2. Preferências do usuário: %APPDATA%/EngTools-usuario/<nome>.json
   (fica FORA da pasta de instalação, então sobrevive às atualizações).
   Ex.: as últimas famílias escolhidas.

O resultado é a mistura das duas: o que o usuário salvou vence o padrão.
"""
import io
import json
import os

_PASTA_PADRAO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config"))
_PASTA_USUARIO = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "EngTools-usuario")


def _ler(caminho):
    if not os.path.exists(caminho):
        return {}
    with io.open(caminho, "r", encoding="utf-8") as f:
        return json.load(f)


def _misturar(base, extra):
    """Mistura dicionários recursivamente; os valores de `extra` vencem."""
    saida = dict(base)
    for chave, valor in extra.items():
        if isinstance(valor, dict) and isinstance(saida.get(chave), dict):
            saida[chave] = _misturar(saida[chave], valor)
        else:
            saida[chave] = valor
    return saida


def carregar(nome):
    padrao = _ler(os.path.join(_PASTA_PADRAO, nome + ".json"))
    usuario = _ler(os.path.join(_PASTA_USUARIO, nome + ".json"))
    return _misturar(padrao, usuario)


def salvar_preferencias(nome, dados):
    """Grava (mesclando) preferências do usuário em %APPDATA%/EngTools-usuario."""
    if not os.path.exists(_PASTA_USUARIO):
        os.makedirs(_PASTA_USUARIO)
    caminho = os.path.join(_PASTA_USUARIO, nome + ".json")
    atual = _misturar(_ler(caminho), dados)
    texto = json.dumps(atual, indent=2, ensure_ascii=False)
    if not isinstance(texto, type(u"")):
        texto = texto.decode("utf-8")
    with io.open(caminho, "w", encoding="utf-8") as f:
        f.write(texto)
