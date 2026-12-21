# -*- coding: utf-8 -*-
"""Janela de pré-visualização da ferramenta Pontos (etapa 2a: planta).

As posições são ajustadas pelas cotas da planta: clique no número de uma
cota, digite o novo valor e tecle Enter (Esc cancela).

Nada aqui mexe no modelo do Revit. A janela só monta a lista `self.pontos`.
Se o usuário aprovar, o script do botão chama `criacao.criar_pontos`.
"""
import math
import os

from engtools.dotnet import carregar

carregar("PresentationFramework", "PresentationCore", "WindowsBase")
from System.Windows import Point as WPoint, Size, Visibility  # noqa: E402
from System.Windows.Controls import Canvas, TextBlock, TextBox  # noqa: E402
from System.Windows.Input import Cursors, Key  # noqa: E402
from System.Windows.Media import Color, PointCollection, RotateTransform, SolidColorBrush  # noqa: E402
from System.Windows.Shapes import Ellipse, Line, Polygon, Rectangle  # noqa: E402

from pyrevit import forms  # noqa: E402

from engtools.eletrica import modelo as m  # noqa: E402

XAML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pontos.xaml")

CORES = {
    "tomada": (215, 40, 40),
    "logica": (30, 100, 220),
    "lum_teto": (240, 150, 0),
    "lum_parede": (140, 60, 200),
}
RAIO = 6.0          # raio do ponto na tela (pixels)
TOL_CLIQUE = 9.0    # distância para considerar que o clique pegou um ponto
TOL_COTA = 14.0     # distância para considerar que o clique pegou o número de uma cota
AFASTAMENTO_COTA = 18.0  # pixels entre a parede e a linha de cota
COR_COTA = (20, 70, 150)
AREAS = ("molhada", "seca", None)
NOMES_AREA = (u"Molhada", u"Seca", u"Não definido")


def _pincel(rgb):
    return SolidColorBrush(Color.FromRgb(rgb[0], rgb[1], rgb[2]))


def _num(texto):
    """Aceita vírgula ou ponto como separador decimal."""
    return float(texto.strip().replace(",", "."))


def _fmt(valor):
    return (u"%.2f" % valor).replace(u".", u",")


class JanelaPontos(forms.WPFWindow):

    def __init__(self, dados, cfg):
        forms.WPFWindow.__init__(self, XAML)
        self.dados = dados
        self.pontos = []
        self.aprovado = False
        self.amb = None
        self.sel = None
        self.arrastando = False
        self.transf = None
        self._carregando = False
        self.cotas_tela = []   # [(x, y, cota)] posição do número de cada cota na tela
        self.editor = None     # caixa de texto aberta sobre uma cota
        self.cota_editada = None
        self.alturas = cfg.get("alturas_parede", {"baixo": 0.30, "medio": 1.10, "alto": 2.10})
        self.ajuste = float(cfg.get("rotacao_ajuste_graus", 0.0))

        # Família inicial de cada tipo: a última usada (preferência salva) ou a primeira da lista.
        preferidas = cfg.get("ultimas_familias", {})
        self.familia_escolhida = {}
        for tipo in m.TIPOS:
            opcoes = dados.simbolos.get(tipo, [])
            escolhido = None
            for sid, nome in opcoes:
                if nome == preferidas.get(tipo):
                    escolhido = sid
            if escolhido is None and opcoes:
                escolhido = opcoes[0][0]
            self.familia_escolhida[tipo] = escolhido

        # Sugestão de área molhada/seca pelo nome (o usuário pode trocar).
        termos = cfg.get("tipos_ambiente", {})
        for a in dados.ambientes:
            a.tipo_area = m.classificar_ambiente(a.nome, termos)

        self._carregando = True
        for tipo in m.TIPOS:
            self.cb_tipo.Items.Add(m.NOMES_TIPO[tipo])
        for _, nome, elev in dados.niveis:
            self.cb_nivel.Items.Add(u"{0} ({1} m)".format(nome, _fmt(elev)))
        for nome in NOMES_AREA:
            self.cb_tipo_area.Items.Add(nome)
        for a in dados.ambientes:
            self.lst_ambientes.Items.Add(self._rotulo_ambiente(a))
        self._carregando = False

        self.cb_tipo.SelectedIndex = 0
        if dados.ambientes:
            self.lst_ambientes.SelectedIndex = 0
        self._atualizar_resumo()

    # Auxiliares ------------------------------------------------------------

    @property
    def tipo_atual(self):
        i = self.cb_tipo.SelectedIndex
        return m.TIPOS[i] if i >= 0 else "tomada"

    def _rotulo_ambiente(self, a):
        area = {"molhada": u" [molhada]", "seca": u" [seca]"}.get(a.tipo_area, u"")
        return u"{0}{1}  ({2})".format(a.rotulo(), area, a.nivel_nome)

    def _status(self, texto):
        self.txt_status.Text = texto or u""

    def _nivel_forro(self):
        k = self.cb_nivel.SelectedIndex
        if 0 <= k < len(self.dados.niveis):
            return self.dados.niveis[k][0]
        return self.amb.nivel_id

    def _nome_nivel(self, nivel_id):
        for i, nome, _ in self.dados.niveis:
            if i == nivel_id:
                return nome
        return u"?"

    def _nome_familia(self, p):
        for sid, nome in self.dados.simbolos.get(p.tipo, []):
            if sid == p.simbolo_id:
                return nome
        return u"?"

    def _pontos_do_ambiente(self):
        return [p for p in self.pontos if self.amb is not None and p.ambiente_id == self.amb.id]

    def _mover(self, p, xy):
        """Move o ponto. Pontos de parede grudam no contorno e giram para dentro."""
        if p.de_parede:
            r = m.encaixar_na_parede(self.amb, xy, self.ajuste)
            if r is not None:
                q, rot, _ = r
                p.x, p.y = q
                p.rotacao = rot
                return
        p.x, p.y = xy

    def _novo_ponto(self, xy):
        tipo = self.tipo_atual
        simbolo = self.familia_escolhida.get(tipo)
        if simbolo is None:
            self._status(u"Não há família baseada em nível para {0} neste modelo.".format(m.NOMES_TIPO[tipo]))
            return None
        if tipo in m.TIPOS_PAREDE:
            altura = float(self.alturas.get(m.ALTURA_PADRAO_TIPO[tipo], 0.30))
            nivel = self.amb.nivel_id
        else:
            altura = 0.0
            nivel = self._nivel_forro()
        p = m.Ponto(tipo, xy[0], xy[1], altura, self.amb.id, simbolo, nivel)
        self._mover(p, xy)
        self.pontos.append(p)
        self._status(u"")
        return p

    def _ponto_na_tela(self, s):
        for p in reversed(self._pontos_do_ambiente()):
            t = self.transf.para_tela((p.x, p.y))
            if (t[0] - s[0]) ** 2 + (t[1] - s[1]) ** 2 <= TOL_CLIQUE ** 2:
                return p
        return None

    # Desenho ---------------------------------------------------------------

    def _linha(self, a, b, espessura=1.0, rgb=COR_COTA):
        ln = Line()
        ln.X1, ln.Y1, ln.X2, ln.Y2 = a[0], a[1], b[0], b[1]
        ln.Stroke = _pincel(rgb)
        ln.StrokeThickness = espessura
        self.canvas.Children.Add(ln)

    def _desenhar_cota(self, cota):
        a = self.transf.para_tela(cota.ini)
        b = self.transf.para_tela(cota.fim)
        dx, dy = b[0] - a[0], b[1] - a[1]
        comp = math.hypot(dx, dy)
        if comp < 3:
            return
        ux, uy = dx / comp, dy / comp
        nx, ny = cota.normal[0], -cota.normal[1]  # na tela o Y é invertido
        off = AFASTAMENTO_COTA if cota.afastar else 0.0
        a2 = (a[0] + nx * off, a[1] + ny * off)
        b2 = (b[0] + nx * off, b[1] + ny * off)
        if cota.afastar:  # linhas de chamada da parede até a linha de cota
            self._linha(a, (a2[0] + nx * 4, a2[1] + ny * 4), 0.6)
            self._linha(b, (b2[0] + nx * 4, b2[1] + ny * 4), 0.6)
        self._linha(a2, b2, 0.8)
        tx, ty = (ux + nx) * 3.5, (uy + ny) * 3.5  # traço inclinado nas pontas
        for q in (a2, b2):
            self._linha((q[0] - tx, q[1] - ty), (q[0] + tx, q[1] + ty), 1.4)

        tb = TextBlock()
        tb.Text = _fmt(cota.valor)
        tb.FontSize = 11
        tb.Foreground = _pincel(COR_COTA)
        tb.Background = _pincel((255, 255, 255))
        tb.Cursor = Cursors.Hand
        tb.ToolTip = u"Clique para editar"
        tb.Measure(Size(1e4, 1e4))
        w, h = tb.DesiredSize.Width, tb.DesiredSize.Height
        cx = (a2[0] + b2[0]) / 2.0 + nx * 9
        cy = (a2[1] + b2[1]) / 2.0 + ny * 9
        ang = math.degrees(math.atan2(uy, ux))
        if ang > 90:
            ang -= 180
        elif ang <= -90:
            ang += 180
        tb.RenderTransform = RotateTransform(ang, w / 2.0, h / 2.0)
        Canvas.SetLeft(tb, cx - w / 2.0)
        Canvas.SetTop(tb, cy - h / 2.0)
        self.canvas.Children.Add(tb)
        self.cotas_tela.append((cx, cy, cota))

    def _desenhar_cotas(self):
        pts = self._pontos_do_ambiente()
        cotas = m.cotas_de_parede(self.amb, pts)
        for p in pts:
            if not p.de_parede:
                cotas.extend(m.cotas_de_teto(self.amb, p))
        for cota in cotas:
            self._desenhar_cota(cota)

    def _cota_na_tela(self, s):
        for cx, cy, cota in self.cotas_tela:
            if (cx - s[0]) ** 2 + (cy - s[1]) ** 2 <= TOL_COTA ** 2:
                return cx, cy, cota
        return None

    # Edição de cota --------------------------------------------------------

    def _abrir_editor(self, cx, cy, cota):
        tb = TextBox()
        tb.Width = 64
        tb.Text = _fmt(cota.valor)
        Canvas.SetLeft(tb, cx - 32)
        Canvas.SetTop(tb, cy - 11)
        tb.KeyDown += self._editor_tecla
        tb.LostKeyboardFocus += self._editor_saiu
        self.editor = tb
        self.cota_editada = cota
        self.canvas.Children.Add(tb)
        tb.Focus()
        tb.SelectAll()
        self._status(u"Digite o novo valor da cota (m) e tecle Enter. Esc cancela.")

    def _fechar_editor(self):
        tb = self.editor
        self.editor = None
        self.cota_editada = None
        if tb is not None and self.canvas.Children.Contains(tb):
            self.canvas.Children.Remove(tb)

    def _editor_tecla(self, sender, e):
        if e.Key == Key.Escape:
            self._fechar_editor()
            self._status(u"")
            e.Handled = True
        elif e.Key == Key.Enter or e.Key == Key.Return:
            cota = self.cota_editada
            try:
                valor = _num(sender.Text)
            except ValueError:
                self._status(u"Valor inválido. Use números, ex.: 1,25")
                e.Handled = True
                return
            self._fechar_editor()
            if cota is not None:
                self._mover(cota.ponto, cota.nova_posicao(valor))
                self.sel = cota.ponto
                if valor > cota.maximo + 1e-9:
                    self._status(u"A cota foi limitada a {0} m (fim do ambiente).".format(_fmt(cota.maximo)))
                else:
                    self._status(u"")
            self._atualizar_tudo()
            e.Handled = True

    def _editor_saiu(self, sender, e):
        if self.editor is sender:
            self._fechar_editor()

    def _redesenhar(self):
        c = self.canvas
        self.editor = None
        self.cota_editada = None
        self.cotas_tela = []
        c.Children.Clear()
        if self.amb is None or c.ActualWidth < 20 or c.ActualHeight < 20:
            return
        self.transf = m.Transformacao(self.amb.limites(), c.ActualWidth, c.ActualHeight)

        # Contorno externo primeiro (preenchido); furos depois (em branco).
        externo = self.amb.indice_loop_externo()
        ordem = [externo] + [i for i in range(len(self.amb.loops)) if i != externo]
        for i in ordem:
            poly = Polygon()
            pc = PointCollection()
            for p in self.amb.loops[i]:
                s = self.transf.para_tela(p)
                pc.Add(WPoint(s[0], s[1]))
            poly.Points = pc
            poly.Stroke = _pincel((60, 60, 60))
            poly.StrokeThickness = 2
            poly.Fill = _pincel((235, 242, 250)) if i == externo else _pincel((255, 255, 255))
            c.Children.Add(poly)

        for q in self.dados.quadros:
            if q["ambiente_id"] != self.amb.id:
                continue
            s = self.transf.para_tela((q["x"], q["y"]))
            r = Rectangle()
            r.Width = r.Height = 14
            r.Fill = _pincel((120, 120, 120))
            r.ToolTip = q["nome"]
            Canvas.SetLeft(r, s[0] - 7)
            Canvas.SetTop(r, s[1] - 7)
            c.Children.Add(r)

        for p in self._pontos_do_ambiente():
            s = self.transf.para_tela((p.x, p.y))
            raio = RAIO + (3 if p is self.sel else 0)
            e = Ellipse()
            e.Width = e.Height = 2 * raio
            e.Fill = _pincel(CORES[p.tipo])
            if p is self.sel:
                e.Stroke = _pincel((0, 0, 0))
                e.StrokeThickness = 2.5
            e.ToolTip = u"{0} | h = {1} m".format(m.NOMES_TIPO[p.tipo], _fmt(p.altura))
            Canvas.SetLeft(e, s[0] - raio)
            Canvas.SetTop(e, s[1] - raio)
            c.Children.Add(e)

        self._desenhar_cotas()

    def _mostrar_selecao(self):
        p = self.sel
        if p is None or self.amb is None:
            self.txt_sel.Text = u"Nenhum"
            self.tb_altura.Text = u""
            return
        self.tb_altura.Text = _fmt(p.altura)
        linhas = [m.NOMES_TIPO[p.tipo], self._nome_familia(p)]
        if p.de_parede:
            r = m.encaixar_na_parede(self.amb, (p.x, p.y), self.ajuste)
            if r is not None:
                info = r[2]
                linhas.append(u"Na parede: {0} m do início e {1} m do fim".format(_fmt(info[2]), _fmt(info[3])))
        else:
            linhas.append(u"Nível: {0}".format(self._nome_nivel(p.nivel_id)))
        self.txt_sel.Text = u"\n".join(linhas)

    def _atualizar_resumo(self):
        if not self.pontos:
            self.txt_resumo.Text = u"Nenhum ponto inserido."
            return
        linhas = []
        for tipo in m.TIPOS:
            n = len([p for p in self.pontos if p.tipo == tipo])
            if n:
                linhas.append(u"{0}: {1}".format(m.NOMES_TIPO[tipo], n))
        ambientes = len(set(p.ambiente_id for p in self.pontos))
        linhas.append(u"Total: {0} ponto(s) em {1} ambiente(s)".format(len(self.pontos), ambientes))
        self.txt_resumo.Text = u"\n".join(linhas)

    def _atualizar_tudo(self):
        self._redesenhar()
        self._mostrar_selecao()
        self._atualizar_resumo()

    # Eventos: listas -------------------------------------------------------

    def tipo_changed(self, sender, e):
        tipo = self.tipo_atual
        self._carregando = True
        self.cb_familia.Items.Clear()
        opcoes = self.dados.simbolos.get(tipo, [])
        selecionar = -1
        for k, (sid, nome) in enumerate(opcoes):
            self.cb_familia.Items.Add(nome)
            if sid == self.familia_escolhida.get(tipo):
                selecionar = k
        self.cb_familia.SelectedIndex = selecionar
        self._carregando = False
        vis = Visibility.Visible if tipo == "lum_teto" else Visibility.Collapsed
        self.lbl_nivel.Visibility = vis
        self.cb_nivel.Visibility = vis
        if not opcoes:
            self._status(u"Nenhuma família baseada em nível encontrada para {0}.".format(m.NOMES_TIPO[tipo]))
        else:
            self._status(u"")

    def familia_changed(self, sender, e):
        if self._carregando:
            return
        opcoes = self.dados.simbolos.get(self.tipo_atual, [])
        k = self.cb_familia.SelectedIndex
        if 0 <= k < len(opcoes):
            self.familia_escolhida[self.tipo_atual] = opcoes[k][0]

    def ambiente_changed(self, sender, e):
        k = self.lst_ambientes.SelectedIndex
        if k < 0 or self._carregando:
            return
        self.amb = self.dados.ambientes[k]
        self.sel = None
        # Nível do forro sugerido: o nível logo acima do nível do ambiente.
        ids = [n[0] for n in self.dados.niveis]
        if self.amb.nivel_id in ids:
            j = ids.index(self.amb.nivel_id)
            self.cb_nivel.SelectedIndex = min(j + 1, len(ids) - 1)
        self._carregando = True
        self.cb_tipo_area.SelectedIndex = AREAS.index(self.amb.tipo_area) if self.amb.tipo_area in AREAS else 2
        self._carregando = False
        quadros = [q["nome"] for q in self.dados.quadros if q["ambiente_id"] == self.amb.id]
        self.txt_quadros.Text = u"\n".join(quadros) if quadros else u"Nenhum"
        self._atualizar_tudo()

    def tipo_area_changed(self, sender, e):
        if self._carregando or self.amb is None:
            return
        k = self.cb_tipo_area.SelectedIndex
        self.amb.tipo_area = AREAS[k] if 0 <= k < len(AREAS) else None
        i = self.lst_ambientes.SelectedIndex
        self._carregando = True
        self.lst_ambientes.Items[i] = self._rotulo_ambiente(self.amb)
        self.lst_ambientes.SelectedIndex = i
        self._carregando = False

    # Eventos: planta -------------------------------------------------------

    def canvas_size(self, sender, e):
        self._redesenhar()

    def canvas_down(self, sender, e):
        if self.amb is None or self.transf is None:
            return
        pos = e.GetPosition(self.canvas)
        s = (pos.X, pos.Y)
        if self.editor is not None:
            self._fechar_editor()
        alvo = self._cota_na_tela(s)
        if alvo is not None:
            self._abrir_editor(*alvo)
            e.Handled = True
            return
        p = self._ponto_na_tela(s)
        if p is not None:
            self.sel = p
            self.arrastando = True
            self.canvas.CaptureMouse()
        else:
            self.sel = self._novo_ponto(self.transf.para_planta(s))
        self._atualizar_tudo()

    def canvas_move(self, sender, e):
        if not self.arrastando or self.sel is None:
            return
        pos = e.GetPosition(self.canvas)
        self._mover(self.sel, self.transf.para_planta((pos.X, pos.Y)))
        self._redesenhar()
        self._mostrar_selecao()

    def canvas_up(self, sender, e):
        if self.arrastando:
            self.arrastando = False
            self.canvas.ReleaseMouseCapture()

    # Eventos: painel do ponto ----------------------------------------------

    def aplicar_click(self, sender, e):
        p = self.sel
        if p is None:
            return
        try:
            h = _num(self.tb_altura.Text)
        except ValueError:
            self._status(u"Altura inválida. Use números, ex.: 1,10")
            return
        p.altura = h
        self._status(u"")
        self._atualizar_tudo()

    def _definir_altura(self, chave):
        if self.sel is None:
            return
        self.sel.altura = float(self.alturas.get(chave, self.sel.altura))
        self._atualizar_tudo()

    def baixo_click(self, sender, e):
        self._definir_altura("baixo")

    def medio_click(self, sender, e):
        self._definir_altura("medio")

    def alto_click(self, sender, e):
        self._definir_altura("alto")

    def excluir_click(self, sender, e):
        if self.sel is not None and self.sel in self.pontos:
            self.pontos.remove(self.sel)
            self.sel = None
            self._atualizar_tudo()

    # Eventos: botões finais ------------------------------------------------

    def aprovar_click(self, sender, e):
        if not self.pontos:
            self._status(u"Nenhum ponto para modelar.")
            return
        confirmar = forms.alert(
            u"Modelar os pontos no Revit?",
            sub_msg=self.txt_resumo.Text,
            yes=True,
            no=True,
            title=u"EngTools | Pontos",
        )
        if confirmar:
            self.aprovado = True
            self.Close()

    def cancelar_click(self, sender, e):
        if self.pontos:
            sair = forms.alert(
                u"Descartar os pontos inseridos?",
                yes=True,
                no=True,
                title=u"EngTools | Pontos",
            )
            if not sair:
                return
        self.Close()
