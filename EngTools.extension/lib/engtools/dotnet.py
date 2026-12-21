# -*- coding: utf-8 -*-
"""Carregamento de bibliotecas .NET para o IronPython.

No Revit 2026 o pyRevit roda sobre o .NET 8. Ali, várias classes que no
.NET Framework vinham "de graça" ficam em assemblies separados e precisam
ser carregadas antes do `from System... import ...`. Exemplos:
- Process   -> System.Diagnostics.Process
- WebClient -> System.Net.WebClient

`carregar` tenta cada nome e ignora os que não existem, para o mesmo código
funcionar tanto no .NET 8 quanto no .NET Framework (Revits antigos).
"""
import clr


def carregar(*assemblies):
    for nome in assemblies:
        try:
            clr.AddReference(nome)
        except Exception:
            pass
