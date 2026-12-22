# -*- coding: utf-8 -*-
"""Janela da ferramenta Conduítes (planta do pavimento, vista por parede e perfil).

O usuário clica na origem e no destino; o traçado vem de `conduites.py`.
Nada aqui mexe no modelo: a janela só monta `self.ligacoes`.
"""
import os

from engtools.dotnet import carregar

carregar("PresentationFramework", "PresentationCore", "WindowsBase")
from System.Windows import FontWeights, Point as WPoint, Size  # noqa: E402
from System.Windows.Controls import Canvas, TextBlock  # noqa: E402
from System.Windows.Media import Color, DoubleCollection, PointCollection, SolidColorBrush  # noqa: E402
from System.Windows.Shapes import Ellipse, Line, Polygon, Polyline, Rectangle  # noqa: E402

from pyrevit import forms  # noqa: E402

from engtools.eletrica import conduites as c  # noqa: E402
from engtools.eletrica import modelo as m  # noqa: E402

XAML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "conduites.xaml")
CORES_PONTO = {
    "tomada": (215, 40, 40),
    "logica": (30, 100, 220),
    "lum_teto": (240, 150, 0),
    "lum_parede": (140, 60, 200),
    "quadro": (110, 110, 110),
}
CORES_MEIO = {"forro": (20, 140, 70), "piso": (150, 90, 40), "parede": (20, 90, 190)}
COR_ERRO = (210, 0, 0)
TOL_ELEMENTO = 10.0  # pixels
TOL_LIGACAO = 6.0
PASSO_ALTURA = 0.05    # arrastar na vista por parede arredonda a 5 cm
CORES_ABERTURA = {"porta": (190, 140, 90), "janela": (110, 170, 225)}
PE_DIREITO_PADRAO = 2.80


def _pincel(rgb):
    return SolidColorBrush(Color.FromRgb(rgb[0], rgb[1], rgb[2]))


def _num(texto):
    return float(texto.strip().replace(",", "."))


def _fmt(valor):
    return (u"%.2f" % valor).replace(u".", u",")


class JanelaConduites(forms.WPFWindow):

    def __init__(self, dados, cfg):
        forms.WPFWindow.__init__(self, XAML)
        self.dados = dados
        self.aprovado = False
        self.ligacoes = {}     # nivel_id -> [Ligacao]
        self.origem = None     # primeiro elemento clicado
        self.sel = None        # Ligacao selecionada
        self.transf = None
        self._carregando = True
        self._arrasto = None
        self._arrasto_altura = None  # y inicial ao arrastar o trecho horizontal na parede
        self.vista = None            # None = planta; modelo.VistaParede = uma parede de frente
        cond = cfg.get("conduite", {})
        self.profundidade = float(cond.get("profundidade_piso", 0.05))
        self.diametro_padrao = float(cond.get("ultimo_diametro") or c.polegadas(cond.get("diametro_padrao_pol", "3/4")))

        # Pavimentos: os níveis que têm ambientes ou elementos.
        usados = set(a.nivel_id for a in dados.base.ambientes) | set(dados.elementos)
        self.niveis = [n for n in dados.base.niveis if n[0] in usados]
        for _, nome, _ in self.niveis:
            self.cb_nivel.Items.Add(nome)
        for meio in c.MEIOS:
            self.cb_meio.Items.Add(c.NOMES_MEIO[meio])
        self.cb_meio.SelectedIndex = 0
        for _, nome in dados.tipos:
            self.cb_tipo.Items.Add(nome)
        nomes = [t[1] for t in dados.tipos]
        # Só repete um tipo que o usuário escolheu; nunca escolhe o primeiro da lista por conta própria.
        self.so90_por_tipo = dict(cond.get("so_90_por_tipo", {}))
        escolhido = cond.get("tipo_escolhido")
        self.cb_tipo.SelectedIndex = nomes.index(escolhido) if escolhido in nomes else -1
        self._listar_diametros(self.diametro_padrao)
        self._marcar_so90()
        self._paredes = {}  # nivel_id -> rede de paredes
        self._carregando = False
        if self.niveis:
            # Começa no pavimento com mais elementos.
            cheio = max(range(len(self.niveis)), key=lambda k: len(dados.elementos.get(self.niveis[k][0], [])))
            self.cb_nivel.SelectedIndex = cheio
        if dados.base.fora_de_ambiente:
            self._status(u"{0} ponto(s) fora de ambientes não aparecem aqui.".format(dados.base.fora_de_ambiente))
        if self.tipo_id is None:
            self._status(u"Escolha o tipo de eletroduto à direita antes de criar as ligações.")

    # Auxiliares ------------------------------------------------------------

    def _status(self, texto):
        self.txt_status.Text = texto or u""

    @property
    def nivel(self):
        return self.niveis[self.cb_nivel.SelectedIndex]

    @property
    def elementos(self):
        return self.dados.elementos.get(self.nivel[0], [])

    @property
    def lista(self):
        return self.ligacoes.setdefault(self.nivel[0], [])

    @property
    def tipo_id(self):
        k = self.cb_tipo.SelectedIndex
        return self.dados.tipos[k][0] if k >= 0 else None

    @property
    def tipo_nome(self):
        k = self.cb_tipo.SelectedIndex
        return self.dados.tipos[k][1] if k >= 0 else None

    def _marcar_so90(self):
        """Marca a opção de 90 graus: a última escolha para o tipo ou um palpite pelo nome."""
        nome = self.tipo_nome
        self.ck_90.IsChecked = bool(nome and self.so90_por_tipo.get(nome, c.parece_rigido(nome)))

    @property
    def meio(self):
        return c.MEIOS[self.cb_meio.SelectedIndex]

    def _listar_diametros(self, preferido):
        """Recarrega os diâmetros do tipo e seleciona o mais próximo do preferido."""
        opcoes = self.dados.diametros.get(self.tipo_id, [])
        self.cb_diametro.Items.Clear()
        for nominal, _ in opcoes:
            self.cb_diametro.Items.Add(u"{0} mm ({1} pol)".format(
                (u"%.1f" % (nominal * 1000)).replace(u".0", u"").replace(u".", u","), _fmt(nominal / 0.0254)))
        if opcoes:
            self.cb_diametro.SelectedIndex = min(range(len(opcoes)), key=lambda k: abs(opcoes[k][0] - preferido))

    def _diametro(self):
        return self.dados.diametros[self.tipo_id][self.cb_diametro.SelectedIndex]

    def _forro(self):
        """Cota do nível de cima; sem ele, o pé-direito padrão."""
        z = self.nivel[2]
        acima = [e for _, _, e in self.dados.base.niveis if e > z + 0.5]
        return min(acima) if acima else z + PE_DIREITO_PADRAO

    def _recalcular(self):
        n = self.nivel[0]
        if n not in self._paredes:
            ambientes = [a for a in self.dados.base.ambientes if a.nivel_id == n]
            self._paredes[n] = c.Paredes(ambientes, self.dados.base.aberturas, self.nivel[2])
        c.recalcular(self.lista, self.nivel[2], self._forro(), self.profundidade,
                     self.dados.base.aberturas, self._paredes[n])

    def _medida_digitada(self):
        texto = self.tb_medida.Text.strip()
        return _num(texto) if texto else None

    def _atualizar(self):
        self._recalcular()
        self._carregando = True
        self.lst_ligacoes.Items.Clear()
        for k, lig in enumerate(self.lista):
            estado = u"SEM CAMINHO" if lig.rota is None else u"{0} m".format(_fmt(lig.rota.comprimento))
            aviso = u" (!)" if lig.avisos else u""
            self.lst_ligacoes.Items.Add(u"{0}. {1} > {2}: {3}{4}".format(k + 1, lig.a.nome, lig.b.nome, estado, aviso))
        if self.sel in self.lista:
            self.lst_ligacoes.SelectedIndex = self.lista.index(self.sel)
        self._carregando = False
        self._mostrar_info()
        self._desenhar()
        self._desenhar_perfil()

    def _mostrar_info(self):
        lig = self.sel
        self.txt_modo.Text = u"Próxima ligação" if lig is None else u"Ligação selecionada"
        self.lbl_medida.Text = (u"Profundidade abaixo do piso (m)" if self.meio == "piso"
                                else u"Altura do trecho horizontal (m)")
        if lig is None:
            total = len([1 for ls in self.ligacoes.values() for x in ls if x.rota])
            self.txt_info.Text = u"{0} ligação(ões) pronta(s) para modelar.".format(total)
            return
        linhas = []
        if lig.rota is None:
            linhas.append(lig.erro)
        else:
            z = lig.rota.cota - self.nivel[2]
            linhas.append(u"Comprimento: {0} m | {1} curva(s)".format(_fmt(lig.rota.comprimento), lig.rota.curvas))
            if any(abs(p[0] - q[0]) + abs(p[1] - q[1]) > 0.01 for p, q in zip(lig.rota.pontos, lig.rota.pontos[1:])):
                linhas.append(u"Trecho horizontal: {0} m {1}".format(
                    _fmt(abs(z)), u"acima do piso" if z >= 0 else u"abaixo do piso"))
        linhas.extend(lig.avisos)
        self.txt_info.Text = u"\n".join(linhas)

    # Desenho ---------------------------------------------------------------

    def _limites(self):
        xs, ys = [], []
        for a in self.dados.base.ambientes:
            if a.nivel_id == self.nivel[0]:
                x0, y0, x1, y1 = a.limites()
                xs += [x0, x1]
                ys += [y0, y1]
        for e in self.elementos:
            xs.append(e.pos[0])
            ys.append(e.pos[1])
        return (min(xs), min(ys), max(xs), max(ys)) if xs else (0.0, 0.0, 1.0, 1.0)

    def _enquadrar(self):
        w, h = self.canvas.ActualWidth, self.canvas.ActualHeight
        if w <= 80 or h <= 80:
            self.transf = None
        elif self.vista is None:
            self.transf = m.Transformacao(self._limites(), w, h)
        else:  # sobra em cima e embaixo para o que passa pelo forro e pelo piso
            self.transf = m.Transformacao((0.0, -0.25, self.vista.comp, self.vista.pe_direito + 0.15), w, h, margem=45.0)

    def _ponto_na_vista(self, el):
        """Posição do elemento no desenho atual, em metros."""
        if self.vista is None:
            return el.pos[:2]
        return (self.vista.s_de(el.pos), el.pos[2] - self.nivel[2])

    def _elementos_visiveis(self):
        if self.vista is None:
            return self.elementos
        return [e for e in self.elementos if c.elemento_na_vista(e, self.vista)]

    def _polilinha(self, canvas, pts, rgb, espessura, tracejada=False, dica=None):
        pl = Polyline()
        pc = PointCollection()
        for x, y in pts:
            pc.Add(WPoint(x, y))
        pl.Points = pc
        pl.Stroke = _pincel(rgb)
        pl.StrokeThickness = espessura
        if tracejada:
            dc = DoubleCollection()
            dc.Add(4.0)
            dc.Add(3.0)
            pl.StrokeDashArray = dc
        if dica:
            pl.ToolTip = dica
        canvas.Children.Add(pl)

    def _texto(self, canvas, texto, x, y, rgb=(90, 90, 90), negrito=False):
        tb = TextBlock()
        tb.Text = texto
        tb.FontSize = 11
        tb.Foreground = _pincel(rgb)
        tb.IsHitTestVisible = False
        if negrito:
            tb.FontWeight = FontWeights.Bold
        tb.Measure(Size(1e4, 1e4))
        Canvas.SetLeft(tb, x - tb.DesiredSize.Width / 2.0)
        Canvas.SetTop(tb, y - tb.DesiredSize.Height / 2.0)
        canvas.Children.Add(tb)

    def _trechos_na_tela(self, lig):
        """Trechos da ligação no desenho atual: [(p, q)] em pixels."""
        if self.vista is None:
            pts = lig.rota.pontos if lig.rota else [lig.a.pos, lig.b.pos]
            trechos = list(zip(pts, pts[1:]))
        elif lig.rota:
            trechos = c.na_vista(lig.rota.pontos, self.vista, self.nivel[2])
        elif c.elemento_na_vista(lig.a, self.vista) and c.elemento_na_vista(lig.b, self.vista):
            trechos = [(self._ponto_na_vista(lig.a), self._ponto_na_vista(lig.b))]
        else:
            trechos = []
        return [(self.transf.para_tela(p), self.transf.para_tela(q)) for p, q in trechos]

    def _marca_saida(self, p, rgb):
        """Bolinha vazada: o conduíte entra ou sai da parede neste ponto."""
        e = Ellipse()
        e.Width = e.Height = 9
        e.Stroke = _pincel(rgb)
        e.StrokeThickness = 2
        e.Fill = _pincel((255, 255, 255))
        e.ToolTip = u"O conduíte sai da parede aqui"
        Canvas.SetLeft(e, p[0] - 4.5)
        Canvas.SetTop(e, p[1] - 4.5)
        self.canvas.Children.Add(e)

    def _desenhar(self):
        cv = self.canvas
        cv.Children.Clear()
        if self.transf is None:
            self._enquadrar()
        if self.transf is None or not self.niveis:
            return
        if self.vista is None:
            self._desenhar_ambientes()
        else:
            self._desenhar_parede()
        self._desenhar_existentes()
        for lig in self.lista:
            cor = CORES_MEIO[lig.meio] if lig.rota else COR_ERRO
            for p, q in self._trechos_na_tela(lig):
                if self.vista is not None and lig.rota and m.distancia(p, q) < 4:
                    self._marca_saida(p, cor)
                else:
                    self._polilinha(cv, [p, q], cor, 4.5 if lig is self.sel else 2.2, lig.rota is None)
        self._desenhar_elementos()
        if self.vista is not None:
            self._desenhar_alturas()

    def _desenhar_ambientes(self):
        cv = self.canvas
        t = self.transf
        for a in self.dados.base.ambientes:
            if a.nivel_id != self.nivel[0]:
                continue
            externo = a.indice_loop_externo()
            for i in [externo] + [k for k in range(len(a.loops)) if k != externo]:
                pg = Polygon()
                pc = PointCollection()
                for p in a.loops[i]:
                    s = t.para_tela(p)
                    pc.Add(WPoint(s[0], s[1]))
                pg.Points = pc
                pg.Stroke = _pincel((130, 130, 130))
                pg.StrokeThickness = 1.2
                pg.Fill = _pincel((243, 247, 251) if i == externo else (255, 255, 255))
                cv.Children.Add(pg)
            x0, y0, x1, y1 = a.limites()
            s = t.para_tela(((x0 + x1) / 2.0, (y0 + y1) / 2.0))
            self._texto(cv, a.rotulo(), s[0], s[1] + 16, (150, 150, 150))

    def _retangulo(self, s0, h0, s1, h1, borda, fundo, dica=None):
        a, b = self.transf.para_tela((s0, h1)), self.transf.para_tela((s1, h0))
        r = Rectangle()
        r.Width, r.Height = max(b[0] - a[0], 0.1), max(b[1] - a[1], 0.1)
        r.Stroke = _pincel(borda)
        r.StrokeThickness = 1.5
        r.Fill = _pincel(fundo)
        if dica:
            r.ToolTip = dica
        Canvas.SetLeft(r, a[0])
        Canvas.SetTop(r, a[1])
        self.canvas.Children.Add(r)

    def _desenhar_parede(self):
        v = self.vista
        piso = self.nivel[2]
        self._retangulo(0.0, 0.0, v.comp, v.pe_direito, (60, 60, 60), (246, 244, 238))
        for s0, s1, ab in v.faixas(self.dados.base.aberturas):
            if ab.cota is not None and abs(ab.cota - piso) > 1.0:
                continue  # porta ou janela de outro pavimento
            h0, h1 = min(ab.peitoril, v.pe_direito), min(ab.peitoril + ab.altura, v.pe_direito)
            self._retangulo(s0, h0, s1, h1, CORES_ABERTURA.get(ab.tipo, (150, 150, 150)), (255, 255, 255), ab.nome)
        topo = self.transf.para_tela((v.comp / 2.0, v.pe_direito))
        self._texto(self.canvas, u"{0} | parede {1} vista de dentro | {2} m".format(
            v.ambiente.rotulo(), self.cb_parede.SelectedIndex + 1, _fmt(v.comp)), topo[0], topo[1] - 30, (60, 60, 60), True)

    def _desenhar_existentes(self):
        z = self.nivel[2]
        cinza = (175, 175, 175)
        for p, q in self.dados.existentes:
            if not z - 0.6 < (p[2] + q[2]) / 2.0 < self._forro() + 0.5:
                continue
            trechos = [(p, q)] if self.vista is None else c.na_vista([p, q], self.vista, z)
            for u, v in trechos:
                a, b = self.transf.para_tela(u), self.transf.para_tela(v)
                if self.vista is not None and m.distancia(a, b) < 4:
                    self._marca_saida(a, cinza)
                else:
                    self._polilinha(self.canvas, [a, b], cinza, 2.5, False, u"Já no modelo")

    def _desenhar_alturas(self):
        """Altura de cada ponto e dos trechos horizontais da ligação selecionada."""
        for e in self._elementos_visiveis():
            s, h = self._ponto_na_vista(e)
            q = self.transf.para_tela((s, h))
            self._texto(self.canvas, u"h = {0}".format(_fmt(h)), q[0] + 32, q[1] + 11, (60, 60, 60))
        if self.sel is None or self.sel.rota is None:
            return
        for (s0, h0), (s1, h1) in c.na_vista(self.sel.rota.pontos, self.vista, self.nivel[2]):
            if abs(s1 - s0) > 0.3 and abs(h1 - h0) < 0.05:
                q = self.transf.para_tela(((s0 + s1) / 2.0, h0))
                self._texto(self.canvas, u"h = {0}".format(_fmt(h0)), q[0], q[1] - 11, CORES_MEIO[self.sel.meio], True)

    def _desenhar_elementos(self):
        cv = self.canvas
        t = self.transf
        z = self.nivel[2]
        for e in self._elementos_visiveis():
            s = t.para_tela(self._ponto_na_vista(e))
            forma = Rectangle() if e.tipo == "quadro" else Ellipse()
            r = 7.0 if e.tipo == "quadro" else 5.5
            marcado = e is self.origem or (self.sel is not None and e in (self.sel.a, self.sel.b))
            if marcado:
                r += 2.5
                forma.Stroke = _pincel((0, 0, 0))
                forma.StrokeThickness = 2.5
            forma.Width = forma.Height = 2 * r
            forma.Fill = _pincel(CORES_PONTO.get(e.tipo, (0, 0, 0)))
            forma.ToolTip = u"{0} | h = {1} m | {2}".format(
                e.nome, _fmt(e.pos[2] - z),
                u"{0} conector(es)".format(len(e.conectores)) if e.conectores else u"sem conector de conduíte")
            Canvas.SetLeft(forma, s[0] - r)
            Canvas.SetTop(forma, s[1] - r)
            cv.Children.Add(forma)

    def _desenhar_perfil(self):
        cv = self.canvas_perfil
        cv.Children.Clear()
        lig = self.sel
        w, h = cv.ActualWidth, cv.ActualHeight
        if lig is None or lig.rota is None or w < 100 or h < 80:
            if w >= 100 and h >= 80:
                self._texto(cv, u"Selecione uma ligação para ver o perfil dela.", w / 2.0, h / 2.0, (150, 150, 150))
            return
        piso = self.nivel[2]
        perfil = [(s, z - piso) for s, z in lig.rota.perfil()]
        teto = self._forro() - piso
        total = max(perfil[-1][0], 0.5)
        zmin = min([0.0] + [z for _, z in perfil])
        zmax = max([teto] + [z for _, z in perfil])
        t = m.Transformacao((0.0, zmin, total, zmax), w, h, margem=28.0)
        for z, nome in ((0.0, u"piso"), (teto, u"forro")):
            a, b = t.para_tela((0.0, z)), t.para_tela((total, z))
            ln = Line()
            ln.X1, ln.Y1, ln.X2, ln.Y2 = a[0] - 40, a[1], b[0] + 40, b[1]
            ln.Stroke = _pincel((190, 190, 190))
            cv.Children.Add(ln)
            self._texto(cv, nome, a[0] - 55, a[1], (150, 150, 150))
        self._polilinha(cv, [t.para_tela(p) for p in perfil], CORES_MEIO[lig.meio], 3)
        for (s, z), el, lado in ((perfil[0], lig.a, -1), (perfil[-1], lig.b, 1)):
            q = t.para_tela((s, z))
            e = Ellipse()
            e.Width = e.Height = 10
            e.Fill = _pincel(CORES_PONTO.get(el.tipo, (0, 0, 0)))
            Canvas.SetLeft(e, q[0] - 5)
            Canvas.SetTop(e, q[1] - 5)
            cv.Children.Add(e)
            self._texto(cv, u"h = {0}".format(_fmt(z)), q[0] + lado * 36, q[1] - 10, (60, 60, 60))

    # Eventos: planta -------------------------------------------------------

    def _elemento_na_tela(self, s):
        perto = None
        for e in self._elementos_visiveis():
            q = self.transf.para_tela(self._ponto_na_vista(e))
            d = m.distancia(q, s)
            if d <= TOL_ELEMENTO and (perto is None or d < perto[0]):
                perto = (d, e)
        return perto[1] if perto else None

    def _ligacao_na_tela(self, s):
        # A selecionada tem preferência quando há conduítes sobrepostos.
        for lig in [x for x in self.lista if x is self.sel] + self.lista[::-1]:
            for p, q in self._trechos_na_tela(lig):
                if m.projetar_no_segmento(s, p, q)[2] <= TOL_LIGACAO:
                    return lig
        return None

    def clicar(self, s):
        """Clique na planta, em pixels."""
        if self.transf is None:
            return
        el = self._elemento_na_tela(s)
        if el is None:
            self.origem = None
            self._selecionar(self._ligacao_na_tela(s))
            return
        if self.tipo_id is None:
            self._status(u"Escolha primeiro o tipo de eletroduto, à direita.")
            self.cb_tipo.Focus()
            return
        if self.origem is None:
            self.origem = el
            self._status(u"Origem: {0}. Clique no destino (ou de novo na origem para desistir).".format(el.nome))
            self._selecionar(None)
            return
        if el is self.origem:
            self.origem = None
            self._status(u"")
            self._desenhar()
            return
        if not self.dados.diametros.get(self.tipo_id):
            self._status(u"Este tipo de conduíte não tem diâmetros disponíveis.")
            return
        diametro, raio = self._diametro()
        lig = c.Ligacao(self.origem, el, self.meio, self.tipo_id, diametro, raio,
                         so90=bool(self.ck_90.IsChecked))
        self.origem = None
        self.lista.append(lig)
        self._selecionar(lig)
        self._status(lig.erro if lig.erro else u"Ligação criada na pré-visualização.")

    def _selecionar(self, lig):
        self.sel = lig
        self._carregando = True
        if lig is not None:
            self.cb_meio.SelectedIndex = c.MEIOS.index(lig.meio)
            self.cb_tipo.SelectedIndex = [t[0] for t in self.dados.tipos].index(lig.tipo_id)
            self._listar_diametros(lig.diametro)
            self.ck_90.IsChecked = lig.so90
        self.tb_medida.Text = _fmt(lig.medida) if lig is not None and lig.medida is not None else u""
        self._carregando = False
        self._atualizar()

    def canvas_down(self, sender, e):
        p = e.GetPosition(self.canvas)
        self.clicar((p.X, p.Y))
        if self.pode_arrastar((p.X, p.Y)):
            self._arrasto_altura = p.Y
            self.canvas.CaptureMouse()

    def canvas_up(self, sender, e):
        if self._arrasto_altura is not None:
            self._arrasto_altura = None
            self.canvas.ReleaseMouseCapture()

    def pode_arrastar(self, s):
        """O clique pegou o trecho horizontal da ligação selecionada, na vista por parede?"""
        if (self.vista is None or self.sel is None or self.origem is not None or self.transf is None
                or self.sel.meio != "parede" or self._elemento_na_tela(s) is not None):
            return False
        return any(abs(p[1] - q[1]) < 3 and abs(p[0] - q[0]) > 10 and m.projetar_no_segmento(s, p, q)[2] <= TOL_LIGACAO
                   for p, q in self._trechos_na_tela(self.sel))

    def arrastar_altura(self, y):
        """Leva o trecho horizontal para a altura do mouse, de 5 em 5 cm."""
        h = round(self.transf.para_planta((0.0, y))[1] / PASSO_ALTURA) * PASSO_ALTURA
        h = max(PASSO_ALTURA, min(self.vista.pe_direito - PASSO_ALTURA, h))
        if self.sel.medida is not None and abs(self.sel.medida - h) < 1e-6:
            return
        self.sel.medida = h
        self.tb_medida.Text = _fmt(h)
        self._atualizar()
        self._status(self.sel.erro or u"")

    def zoom(self, s, fator):
        """Zoom mantendo parado o ponto sob o cursor."""
        t = self.transf
        if t is None:
            return
        p = t.para_planta(s)
        t.escala = max(1.0, min(5000.0, t.escala * fator))
        t.ox = s[0] - (p[0] - t.xmin) * t.escala
        t.oy = t.altura - s[1] - (p[1] - t.ymin) * t.escala
        self._desenhar()

    def canvas_wheel(self, sender, e):
        p = e.GetPosition(self.canvas)
        self.zoom((p.X, p.Y), 1.2 if e.Delta > 0 else 1 / 1.2)

    def canvas_right_down(self, sender, e):
        p = e.GetPosition(self.canvas)
        self._arrasto = (p.X, p.Y)
        self.canvas.CaptureMouse()

    def canvas_move(self, sender, e):
        if self._arrasto_altura is not None and self.transf is not None:
            y = e.GetPosition(self.canvas).Y
            if self._arrasto_altura is True or abs(y - self._arrasto_altura) >= 4:
                self._arrasto_altura = True  # passou do clique simples
                self.arrastar_altura(y)
            return
        if self._arrasto is None or self.transf is None:
            return
        p = e.GetPosition(self.canvas)
        self.transf.ox += p.X - self._arrasto[0]
        self.transf.oy -= p.Y - self._arrasto[1]
        self._arrasto = (p.X, p.Y)
        self._desenhar()

    def canvas_right_up(self, sender, e):
        self._arrasto = None
        self.canvas.ReleaseMouseCapture()

    def canvas_size(self, sender, e):
        if self.niveis:
            self._enquadrar()
            self._desenhar()

    def perfil_size(self, sender, e):
        if self.niveis:
            self._desenhar_perfil()

    def enquadrar_click(self, sender, e):
        self._enquadrar()
        self._desenhar()

    # Eventos: painel -------------------------------------------------------

    def nivel_changed(self, sender, e):
        if self._carregando:
            return
        self.origem = None
        self.transf = None
        self.vista = None
        self._carregando = True
        self.ambientes = [a for a in self.dados.base.ambientes if a.nivel_id == self.nivel[0]]
        self.cb_parede.Items.Clear()
        self.cb_ambiente.Items.Clear()
        self.cb_ambiente.Items.Add(u"Planta do pavimento")
        for a in self.ambientes:
            self.cb_ambiente.Items.Add(a.rotulo())
        self.cb_ambiente.SelectedIndex = 0
        self.cb_parede.IsEnabled = False
        self._carregando = False
        self._selecionar(None)

    def ambiente_changed(self, sender, e):
        """Planta do pavimento ou um ambiente (abre na primeira parede)."""
        if self._carregando:
            return
        k = self.cb_ambiente.SelectedIndex
        self._carregando = True
        self.cb_parede.Items.Clear()
        self.segmentos = self.ambientes[k - 1].segmentos() if k > 0 else []
        for n, (a, b, _) in enumerate(self.segmentos):
            self.cb_parede.Items.Add(u"Parede {0} ({1} m)".format(n + 1, _fmt(m.distancia(a, b))))
        self.cb_parede.IsEnabled = k > 0
        self._carregando = False
        if self.segmentos:
            self.cb_parede.SelectedIndex = 0
        else:
            self._mudar_vista(None)

    def parede_changed(self, sender, e):
        k = self.cb_parede.SelectedIndex
        if self._carregando or k < 0:
            return
        amb = self.ambientes[self.cb_ambiente.SelectedIndex - 1]
        a, b, loop = self.segmentos[k]
        self._mudar_vista(m.VistaParede(amb, a, b, loop, amb.altura or (self._forro() - self.nivel[2])))

    def _mudar_vista(self, vista):
        """A origem já clicada continua valendo: dá para ligar pontos de paredes diferentes."""
        self.vista = vista
        self._enquadrar()
        self._desenhar()

    def opcao_changed(self, sender, e):
        """Caminho ou diâmetro: vale para a ligação selecionada ou para a próxima."""
        if self._carregando:
            return
        if self.tipo_nome:
            self.so90_por_tipo[self.tipo_nome] = bool(self.ck_90.IsChecked)
        lig = self.sel
        if lig is not None:
            lig.so90 = bool(self.ck_90.IsChecked)
            if lig.meio != self.meio:
                lig.meio = self.meio
                lig.medida = None  # altura e profundidade não se misturam
                self.tb_medida.Text = u""
            lig.tipo_id = self.tipo_id
            lig.diametro, lig.raio = self._diametro()
        self._atualizar()

    def tipo_changed(self, sender, e):
        if self._carregando:
            return
        self._carregando = True
        self._listar_diametros(self.sel.diametro if self.sel is not None else self.diametro_padrao)
        self._marcar_so90()
        self._carregando = False
        self._status(u"")
        if self.cb_diametro.SelectedIndex >= 0:
            self.opcao_changed(sender, e)

    def medida_click(self, sender, e):
        if self.sel is None:
            self._status(u"Selecione uma ligação para mudar a altura dela.")
            return
        try:
            valor = self._medida_digitada()
        except ValueError:
            self._status(u"Valor inválido. Use números, ex.: 2,60")
            return
        if valor is not None and valor < 0:
            self._status(u"Use um valor positivo.")
            return
        self.sel.medida = valor
        self._atualizar()
        self._status(self.sel.erro or u"")

    def ligacao_changed(self, sender, e):
        k = self.lst_ligacoes.SelectedIndex
        if self._carregando or k < 0:
            return
        self.origem = None
        self._selecionar(self.lista[k])

    def nova_click(self, sender, e):
        self.origem = None
        self._status(u"Clique na origem da nova ligação.")
        self._selecionar(None)

    def excluir_click(self, sender, e):
        if self.sel in self.lista:
            self.lista.remove(self.sel)
            self._selecionar(None)

    # Eventos: botões finais ------------------------------------------------

    def todas(self):
        """[(nivel_id, Ligacao)] de todos os pavimentos."""
        return [(n, lig) for n, ls in self.ligacoes.items() for lig in ls]

    def aprovar_click(self, sender, e):
        prontas = [lig for _, lig in self.todas() if lig.rota]
        if not prontas:
            self._status(u"Nenhuma ligação com caminho válido para modelar.")
            return
        texto = [u"{0} ligação(ões), {1} m de conduíte.".format(
            len(prontas), _fmt(sum(lig.rota.comprimento for lig in prontas)))]
        sem = len(self.todas()) - len(prontas)
        if sem:
            texto.append(u"{0} sem caminho NÃO serão modeladas.".format(sem))
        com_aviso = len([1 for lig in prontas if lig.avisos])
        if com_aviso:
            texto.append(u"{0} com avisos, marcadas com (!) na lista.".format(com_aviso))
        if forms.alert(u"Modelar os conduítes no Revit?", sub_msg=u"\n".join(texto),
                       yes=True, no=True, title=u"EngTools | Conduítes"):
            self.aprovado = True
            self.Close()

    def cancelar_click(self, sender, e):
        if self.todas() and not forms.alert(u"Descartar as ligações da pré-visualização?",
                                            yes=True, no=True, title=u"EngTools | Conduítes"):
            return
        self.Close()
