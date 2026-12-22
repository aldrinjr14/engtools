# -*- coding: utf-8 -*-
"""Testes da geometria e da classificação (rodam fora do Revit).

Rodar na raiz do repositório:  python -m unittest discover tests
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "EngTools.extension", "lib"))

from engtools.eletrica import modelo as m  # noqa: E402

QUADRADO = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)]  # anti-horário, 4 x 3 m
TERMOS = {
    "molhada": [u"BWC", u"WC", u"Cozinha", u"Á. Serviço"],
    "seca": [u"Quarto", u"Sala", u"Escritório"],
}
ORDEM = ("molhada", "seca")


def amb(loops):
    return m.Ambiente(1, u"Sala", u"01", 10, u"Térreo", loops)


class TestGeometria(unittest.TestCase):
    def test_area_assinada(self):
        self.assertAlmostEqual(m.area_assinada(QUADRADO), 12.0)
        self.assertAlmostEqual(m.area_assinada(list(reversed(QUADRADO))), -12.0)

    def test_projecao_limita_ao_segmento(self):
        q, t, d = m.projetar_no_segmento((6.0, 1.0), (0.0, 0.0), (4.0, 0.0))
        self.assertEqual(q, (4.0, 0.0))
        self.assertEqual(t, 1.0)

    def test_encaixe_na_parede_mais_proxima(self):
        q, rot, info = m.encaixar_na_parede(amb([QUADRADO]), (1.0, 0.4))
        self.assertAlmostEqual(q[0], 1.0)
        self.assertAlmostEqual(q[1], 0.0)
        self.assertAlmostEqual(info[2], 1.0)  # distância ao início da parede
        self.assertAlmostEqual(info[3], 3.0)  # distância ao fim

    def test_normal_aponta_para_dentro_nos_dois_sentidos(self):
        for loop in (QUADRADO, list(reversed(QUADRADO))):
            a = amb([loop])
            q, rot, info = m.encaixar_na_parede(a, (2.0, 0.2))  # parede de baixo
            # Y local da família deve apontar para +Y (para dentro da sala)
            self.assertAlmostEqual(math.cos(rot + math.pi / 2), 0.0, places=6)
            self.assertAlmostEqual(math.sin(rot + math.pi / 2), 1.0, places=6)

    def test_normal_em_furo_aponta_para_fora_do_furo(self):
        pilar = [(1.0, 1.0), (1.0, 2.0), (2.0, 2.0), (2.0, 1.0)]  # horário
        a = amb([QUADRADO, pilar])
        q, rot, info = m.encaixar_na_parede(a, (1.5, 0.95))  # perto da face de baixo do pilar
        self.assertAlmostEqual(q[1], 1.0)
        # Interior do ambiente fica abaixo do pilar: Y local aponta para -Y
        self.assertAlmostEqual(math.sin(rot + math.pi / 2), -1.0, places=6)

    def test_transformacao_ida_e_volta(self):
        t = m.Transformacao((0.0, 0.0, 4.0, 3.0), 800, 600)
        for p in [(0.0, 0.0), (4.0, 3.0), (1.3, 2.2)]:
            back = t.para_planta(t.para_tela(p))
            self.assertAlmostEqual(back[0], p[0])
            self.assertAlmostEqual(back[1], p[1])
        # Y invertido: ponto mais alto da planta fica mais acima na tela
        self.assertLess(t.para_tela((0, 3.0))[1], t.para_tela((0, 0.0))[1])


class TestClassificacao(unittest.TestCase):
    def test_molhadas(self):
        for nome in [u"BWC", u"BWC Suíte", u"Cozinha", u"A. SERVIÇO", u"á. serviço", u"WC"]:
            self.assertEqual(m.classificar_ambiente(nome, TERMOS, ORDEM), "molhada", nome)

    def test_secas(self):
        for nome in [u"Quarto 01", u"Sala de Estar", u"ESCRITÓRIO"]:
            self.assertEqual(m.classificar_ambiente(nome, TERMOS, ORDEM), "seca", nome)

    def test_sem_casamento(self):
        self.assertIsNone(m.classificar_ambiente(u"Garagem", TERMOS, ORDEM))
        self.assertIsNone(m.classificar_ambiente(u"", TERMOS, ORDEM))

    def test_wc_nao_casa_dentro_de_outra_palavra(self):
        self.assertIsNone(m.classificar_ambiente(u"Bwcx", TERMOS, ORDEM))


class TestCotas(unittest.TestCase):
    def _tomada(self, x, y):
        return m.Ponto("tomada", x, y, 0.3, 1)

    def test_cadeia_na_parede(self):
        a = amb([QUADRADO])
        p1, p2 = self._tomada(1.0, 0.0), self._tomada(2.5, 0.0)
        cotas = m.cotas_de_parede(a, [p2, p1])
        valores = sorted(round(c.valor, 6) for c in cotas)
        self.assertEqual(valores, [1.0, 1.5, 1.5])  # canto-p1, p1-p2, p2-canto
        # Editar a cota canto-p1 para 0,60 move p1 para x = 0,60
        c = [c for c in cotas if c.ponto is p1 and abs(c.valor - 1.0) < 1e-9][0]
        self.assertAlmostEqual(c.nova_posicao(0.6)[0], 0.6)
        # A última cota (p2 até o canto) move p2 a partir do canto final
        c = [c for c in cotas if c.ponto is p2 and abs(c.fim[0] - 4.0) < 1e-9][0]
        self.assertAlmostEqual(c.nova_posicao(0.5)[0], 3.5)

    def test_cota_limitada_ao_comprimento(self):
        a = amb([QUADRADO])
        p1 = self._tomada(1.0, 0.0)
        c = [c for c in m.cotas_de_parede(a, [p1]) if c.ini == (0.0, 0.0)][0]
        self.assertAlmostEqual(c.nova_posicao(10.0)[0], 4.0)

    def test_raio(self):
        a = amb([QUADRADO])
        self.assertAlmostEqual(m.raio_ate_contorno(a, (1.0, 1.0), (1.0, 0.0)), 3.0)
        self.assertAlmostEqual(m.raio_ate_contorno(a, (1.0, 1.0), (0.0, -1.0)), 1.0)

    def test_cotas_de_teto(self):
        a = amb([QUADRADO])
        lum = m.Ponto("lum_teto", 1.0, 2.0, 0.0, 1)
        cotas = m.cotas_de_teto(a, lum)
        self.assertEqual(len(cotas), 2)
        cx = [c for c in cotas if abs(c.ini[1] - 2.0) < 1e-9][0]  # cota em X: parede x=0
        self.assertAlmostEqual(cx.valor, 1.0)
        self.assertAlmostEqual(cx.nova_posicao(2.0)[0], 2.0)
        cy = [c for c in cotas if abs(c.ini[0] - 1.0) < 1e-9][0]  # cota em Y: parede y=3
        self.assertAlmostEqual(cy.valor, 1.0)
        self.assertAlmostEqual(cy.nova_posicao(0.5)[1], 2.5)


class TestVistaParede(unittest.TestCase):
    def setUp(self):
        self.a = amb([QUADRADO])
        self.porta = m.Abertura("porta", (2.0, -0.07), (1.0, 0.0), 0.8, 0.0, 2.1)
        self.janela_lateral = m.Abertura("janela", (4.07, 1.5), (0.0, 1.0), 1.0, 1.1, 1.0)
        # Parede de baixo, (0,0) -> (4,0); quem está dentro olha para o sul.
        self.vista = m.VistaParede(self.a, (0.0, 0.0), (4.0, 0.0), 0, 2.8)

    def test_quem_olha_de_dentro_ve_a_parede_espelhada(self):
        self.assertTrue(self.vista.invertida)
        self.assertAlmostEqual(self.vista.s_de((1.0, 0.0)), 3.0)
        q = self.vista.ponto_de(3.0)
        self.assertAlmostEqual(q[0], 1.0)

    def test_aberturas_da_parede(self):
        faixas = self.vista.faixas([self.porta, self.janela_lateral])
        self.assertEqual(len(faixas), 1)  # a janela é de outra parede
        s0, s1, ab = faixas[0]
        self.assertAlmostEqual(s0, 1.6)
        self.assertAlmostEqual(s1, 2.4)
        self.assertIs(ab, self.porta)

    def test_ponto_sobre_porta(self):
        faixas = m.aberturas_no_segmento((0.0, 0.0), (4.0, 0.0), [self.porta])
        self.assertIs(m.ponto_em_abertura(2.0, 0.3, faixas), self.porta)
        self.assertIsNone(m.ponto_em_abertura(3.0, 0.3, faixas))
        self.assertIsNone(m.ponto_em_abertura(2.0, 2.5, faixas))

    def test_cotas_da_vista(self):
        tomada = m.Ponto("tomada", 1.0, 0.0, 0.3, 1)
        outra_parede = m.Ponto("tomada", 4.0, 1.0, 0.3, 1)
        cotas = self.vista.cotas([tomada, outra_parede], [self.porta])
        horizontais = [c for c in cotas if c.eixo == "h"]
        verticais = [c for c in cotas if c.eixo == "v"]
        self.assertEqual(len(horizontais), 4)  # canto-porta, porta, porta-tomada, tomada-canto
        self.assertEqual(len([c for c in horizontais if not c.editavel]), 2)
        self.assertEqual(len(verticais), 1)
        # Tomada a 0,15 m da borda da porta
        c = [c for c in horizontais if c.editavel and abs(c.ini[0] - 2.4) < 1e-9][0]
        self.assertAlmostEqual(c.nova_posicao(0.15)[0], 2.55)
        # Altura editada pela cota vertical
        self.assertAlmostEqual(verticais[0].nova_posicao(1.1)[1], 1.1)


class TestPontosExistentes(unittest.TestCase):
    def test_ponto_no_poligono(self):
        self.assertTrue(m.ponto_no_poligono((1.0, 1.0), QUADRADO))
        self.assertFalse(m.ponto_no_poligono((5.0, 1.0), QUADRADO))

    def test_contorno_conta_como_dentro(self):
        self.assertTrue(m.ambiente_contem(amb([QUADRADO]), (2.0, 0.02)))
        self.assertFalse(m.ambiente_contem(amb([QUADRADO]), (2.0, -0.2)))

    def test_furo_fica_de_fora(self):
        furo = [(1.0, 1.0), (1.0, 2.0), (2.0, 2.0), (2.0, 1.0)]
        self.assertFalse(m.ambiente_contem(amb([QUADRADO, furo]), (1.5, 1.5)))

    def test_luminaria_no_forro_acha_o_ambiente_de_baixo(self):
        terreo = m.Ambiente(1, u"Sala", u"01", 10, u"Térreo", [QUADRADO])
        superior = m.Ambiente(2, u"Quarto", u"02", 20, u"Superior", [QUADRADO])
        elev = {10: 0.0, 20: 3.0, 15: 2.8}  # 15 = nível do forro do térreo
        self.assertIs(m.ambiente_do_ponto([terreo, superior], (1.0, 1.0), 2.8, elev), terreo)
        self.assertIs(m.ambiente_do_ponto([terreo, superior], (1.0, 1.0), 3.0, elev), superior)
        self.assertIsNone(m.ambiente_do_ponto([terreo], (9.0, 9.0), 0.0, elev))

    def test_alterado(self):
        p = m.Ponto("tomada", 1.0, 0.0, 0.3, 1, 5, 10)
        self.assertFalse(p.alterado)  # ponto novo nunca é "alterado"
        p.elemento_id = 123
        p.marcar_original()
        self.assertFalse(p.alterado)
        p.altura = 1.1
        self.assertTrue(p.alterado)


if __name__ == "__main__":
    unittest.main()
