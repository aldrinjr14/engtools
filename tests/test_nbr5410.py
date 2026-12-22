# -*- coding: utf-8 -*-
"""Testes do modo NBR 5410 (rodam fora do Revit)."""
import io
import json
import math
import os
import sys
import unittest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "EngTools.extension")
sys.path.insert(0, os.path.join(RAIZ, "lib"))

from engtools.eletrica import modelo as m  # noqa: E402
from engtools.eletrica import nbr5410 as nbr  # noqa: E402

with io.open(os.path.join(RAIZ, "config", "eletrica.json"), "r", encoding="utf-8") as f:
    CFG = json.load(f)

SALA = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)]  # 4 x 3 m, perímetro 14 m


def amb(*loops):
    return m.Ambiente(1, u"Sala", u"01", 10, u"Térreo", list(loops))


def tomada(x, y, altura=0.3):
    return m.Ponto("tomada", x, y, altura, 1)


class TestQuantidades(unittest.TestCase):
    def test_area_e_perimetro(self):
        pilar = [(1.0, 1.0), (1.0, 2.0), (2.0, 2.0), (2.0, 1.0)]
        self.assertAlmostEqual(nbr.area(amb(SALA, pilar)), 11.0)
        self.assertAlmostEqual(nbr.perimetro(amb(SALA, pilar)), 14.0)

    def test_por_tipo(self):
        t = nbr.tomadas_minimas
        self.assertEqual(t("banheiro", 12.0, 14.0), 1)
        self.assertEqual(t("varanda", 12.0, 14.0), 1)
        self.assertEqual(t("cozinha_servico", 12.0, 14.0), 4)   # 14 / 3,5 exato
        self.assertEqual(t("cozinha_servico", 12.0, 14.1), 5)   # ou fração
        self.assertEqual(t("sala_dormitorio", 12.0, 14.0), 3)
        self.assertEqual(t("sala_dormitorio", 5.0, 9.0), 2)

    def test_outros_depende_da_area(self):
        self.assertEqual(nbr.tomadas_minimas("outros", 6.0, 14.0), 1)
        self.assertEqual(nbr.tomadas_minimas("outros", 6.1, 14.0), 3)

    def test_arredondamento_da_conversao_de_pes(self):
        self.assertEqual(nbr.tomadas_minimas("sala_dormitorio", 6.0, 10.0000000001), 2)


class TestTomadas(unittest.TestCase):
    def conferir(self, a, posicoes, altura, aberturas=()):
        for x, y, _ in posicoes:
            self.assertLess(m.distancia_ao_contorno(a, (x, y)), 1e-9)
            for s, t, _l in a.segmentos():
                q, _t, d = m.projetar_no_segmento((x, y), s, t)
                if d < 1e-9:
                    faixas = m.aberturas_no_segmento(s, t, aberturas)
                    self.assertIsNone(m.ponto_em_abertura(m.distancia(s, q), altura, faixas))

    def test_espacamento_uniforme(self):
        a = amb(SALA)
        pos = nbr.posicoes_tomadas(a, 3, 0.3)
        self.assertEqual(len(pos), 3)
        self.conferir(a, pos, 0.3)
        for i in range(3):
            for j in range(i):
                self.assertGreater(m.distancia(pos[i][:2], pos[j][:2]), 2.0)

    def test_nos_dois_sentidos_de_contorno_vira_para_dentro(self):
        for loop in (SALA, list(reversed(SALA))):
            a = amb(loop)
            for x, y, rot in nbr.posicoes_tomadas(a, 4, 0.3):
                p = (x + 0.1 * math.cos(rot + math.pi / 2), y + 0.1 * math.sin(rot + math.pi / 2))
                self.assertTrue(m.ponto_no_poligono(p, loop))

    def test_desvia_de_porta_e_janela(self):
        a = amb(SALA)
        porta = m.Abertura("porta", (2.0, -0.07), (1.0, 0.0), 3.0, 0.0, 2.1)
        janela = m.Abertura("janela", (4.07, 1.5), (0.0, 1.0), 2.0, 1.0, 1.1)
        for altura in (0.3, 1.1):
            pos = nbr.posicoes_tomadas(a, 6, altura, [porta, janela])
            self.assertEqual(len(pos), 6)
            self.conferir(a, pos, altura, [porta, janela])

    def test_pode_ficar_sob_a_janela(self):
        a = amb(SALA)
        janela = m.Abertura("janela", (2.0, -0.07), (1.0, 0.0), 4.0, 1.0, 1.1)
        paredes_baixo = [t for t in nbr.trechos_livres(a, 0.3, [janela]) if t[0][1] == t[1][1] == 0.0]
        paredes_medio = [t for t in nbr.trechos_livres(a, 1.1, [janela]) if t[0][1] == t[1][1] == 0.0]
        self.assertEqual(len(paredes_baixo), 1)
        self.assertEqual(paredes_medio, [])

    def test_completa_longe_das_existentes(self):
        a = amb(SALA)
        pos = nbr.posicoes_tomadas(a, 1, 0.3, tomadas=[tomada(2.0, 0.0)])
        self.assertEqual(len(pos), 1)
        self.assertAlmostEqual(pos[0][1], 3.0)  # parede oposta
        self.assertLess(abs(pos[0][0] - 2.0), 0.11)

    def test_nao_cai_sobre_outro_ponto(self):
        a = amb(SALA)
        livre = nbr.posicoes_tomadas(a, 1, 0.3)[0]
        logica = m.Ponto("logica", livre[0], livre[1], 0.3, 1)
        nova = nbr.posicoes_tomadas(a, 1, 0.3, obstaculos=[logica])[0]
        self.assertGreater(m.distancia(livre[:2], nova[:2]), 0.14)
        logica.altura = 1.1  # em outra altura não atrapalha
        self.assertEqual(nbr.posicoes_tomadas(a, 1, 0.3, obstaculos=[logica])[0], livre)

    def test_sem_parede_livre(self):
        a = amb(SALA)
        tudo = [m.Abertura("porta", c, d, 9.0, 0.0, 2.1) for c, d in (
            ((2.0, 0.0), (1.0, 0.0)), ((4.0, 1.5), (0.0, 1.0)),
            ((2.0, 3.0), (1.0, 0.0)), ((0.0, 1.5), (0.0, 1.0)))]
        self.assertEqual(nbr.posicoes_tomadas(a, 3, 0.3, tudo), [])

    def test_ambiente_redondo(self):
        circulo = [(0.8 * math.cos(k * math.pi / 20), 0.8 * math.sin(k * math.pi / 20)) for k in range(40)]
        self.assertEqual(len(nbr.posicoes_tomadas(amb(circulo), 2, 0.3)), 2)


class TestLuz(unittest.TestCase):
    def test_retangulo_longe_da_origem(self):
        loop = [(x + 250000.0, y + 9300000.0) for x, y in SALA]
        c = nbr.centro(amb(loop))
        self.assertAlmostEqual(c[0], 250002.0, places=5)
        self.assertAlmostEqual(c[1], 9300001.5, places=5)

    def test_planta_em_l_fica_dentro(self):
        ele = [(0.0, 0.0), (6.0, 0.0), (6.0, 1.2), (1.2, 1.2), (1.2, 6.0), (0.0, 6.0)]
        a = amb(ele)
        c = nbr.centro(a)
        self.assertTrue(m.ambiente_contem(a, c, 0.0))
        self.assertGreater(m.distancia_ao_contorno(a, c), 0.4)

    def test_nao_cai_no_pilar(self):
        pilar = [(1.8, 1.3), (1.8, 1.7), (2.2, 1.7), (2.2, 1.3)]
        a = amb(SALA, pilar)
        self.assertTrue(m.ambiente_contem(a, nbr.centro(a), 0.0))


class TestTiposPeloNome(unittest.TestCase):
    def test_nomes_com_a_lista_do_json(self):
        casos = {
            u"BWC Suíte": "banheiro", u"Suíte com BWC": "banheiro", u"Lavabo": "banheiro",
            u"COZINHA": "cozinha_servico", u"Sala/Cozinha": "cozinha_servico",
            u"A. Serviço": "cozinha_servico", u"Área de serviço": "cozinha_servico",
            u"Varanda Gourmet": "varanda", u"Quarto 01": "sala_dormitorio",
            u"Sala de Estar": "sala_dormitorio", u"Escritório": "sala_dormitorio",
            u"Circulação": "outros", u"Casa de Máquinas": "outros", u"": "outros",
        }
        for nome, tipo in casos.items():
            r = m.classificar_ambiente(nome, CFG["tipos_ambiente"], nbr.TIPOS_AMBIENTE, "outros")
            self.assertEqual(r, tipo, nome)

    def test_altura_de_cada_tipo_existe(self):
        for tipo in nbr.TIPOS_AMBIENTE:
            self.assertIn(CFG["nbr5410"]["altura_tomada"][tipo], CFG["alturas_parede"])


class TestSugestaoIntacta(unittest.TestCase):
    def test_ajuste_do_usuario_protege_o_ponto(self):
        p = tomada(1.0, 0.0)
        self.assertFalse(p.sugestao_intacta)  # inserido à mão
        p.marcar_sugestao()
        self.assertTrue(p.sugestao_intacta)
        p.altura = 1.1
        self.assertFalse(p.sugestao_intacta)


if __name__ == "__main__":
    unittest.main()
