# -*- coding: utf-8 -*-
"""Botão Atualizar do EngTools.

Passo a passo:
1. Compara a versão instalada (arquivo VERSION) com a publicada no GitHub.
2. Se houver uma versão nova, pede confirmação.
3. Roda o mesmo tools/install.ps1 do instalador, que baixa e substitui os arquivos.
4. Recarrega o pyRevit para os botões novos aparecerem.
"""
import os
import shutil
import tempfile

from engtools.dotnet import carregar

# No .NET 8 (Revit 2026), Process fica num assembly separado.
carregar("System.Diagnostics.Process", "System.ComponentModel.Primitives", "System")
from System.Diagnostics import Process, ProcessStartInfo
from pyrevit import forms

from engtools import versao

TITULO = u"EngTools | Atualizar"

local = versao.versao_local() or u"desconhecida"
remota = versao.versao_remota()

if remota is None:
    forms.alert(
        u"Não consegui consultar o GitHub. Verifique a conexão com a internet.",
        title=TITULO,
    )
elif versao.para_tupla(remota) <= versao.para_tupla(local):
    forms.alert(u"O EngTools já está na versão mais recente ({0}).".format(local), title=TITULO)
else:
    confirmar = forms.alert(
        u"Versão nova disponível: {0} (instalada: {1}).\n\nAtualizar agora?".format(remota, local),
        title=TITULO,
        yes=True,
        no=True,
    )
    if confirmar:
        # Copia o script para a pasta temporária antes de rodar, porque a
        # atualização substitui a própria pasta tools/ onde ele está.
        origem = os.path.join(versao.pasta_raiz(), "tools", "install.ps1")
        script_temp = os.path.join(tempfile.gettempdir(), "engtools-install.ps1")
        shutil.copyfile(origem, script_temp)

        info = ProcessStartInfo(
            "powershell.exe",
            '-NoProfile -ExecutionPolicy Bypass -File "{0}"'.format(script_temp),
        )
        info.UseShellExecute = False
        info.CreateNoWindow = True
        info.RedirectStandardOutput = True
        info.RedirectStandardError = True
        processo = Process.Start(info)
        saida = processo.StandardOutput.ReadToEnd()
        erro = processo.StandardError.ReadToEnd()
        processo.WaitForExit()

        if processo.ExitCode == 0:
            forms.alert(
                u"EngTools atualizado para a versão {0}.\nO pyRevit será recarregado agora.".format(remota),
                title=TITULO,
            )
            from pyrevit.loader import sessionmgr
            sessionmgr.reload_pyrevit()
        else:
            forms.alert(
                u"A atualização falhou.",
                sub_msg=(saida + u"\n" + erro)[-1500:],
                title=TITULO,
            )
