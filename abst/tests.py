from abst.admin import AbstimmungstagAdmin
from django.contrib.admin import AdminSite
import numpy as np
from django.test import TestCase, override_settings
from unittest.mock import patch

from abst.predict import predict_missing_results


class PredictTests(TestCase):
    def test_predict_missing_results(self):
        projection = np.array([[1.0, 2.0], [1.0, 3.0], [1.0, 4.0], [1.0, 5.0]])
        # Suppose coefficients should be [0.5, 0.5]
        # Then values:
        # row 0: 0.5*1 + 0.5*2 = 1.5
        # row 1: 0.5*1 + 0.5*3 = 2.0
        # row 2: 0.5*1 + 0.5*4 = 2.5
        # row 3: 0.5*1 + 0.5*5 = 3.0
        results = [1.5, 2.0, 0.0, 0.0]
        mask = [False, False, True, True]

        y_final = predict_missing_results(projection, results, mask, alpha=0.0)

        self.assertAlmostEqual(y_final[0], 1.5)
        self.assertAlmostEqual(y_final[1], 2.0)
        self.assertAlmostEqual(y_final[2], 2.5)
        self.assertAlmostEqual(y_final[3], 3.0)


class BehaviorTests(TestCase):
    def test_behavior_options_ordering(self):
        import datetime
        from abst.behavior import get_behavior_options
        from abst.models import GeoStand, Abstimmungstag, Vorlage

        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))

        # 1. Target vote after the election date (2023-10-22)
        tag_after = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag After",
            stand=gs
        )
        target_after = Vorlage.objects.create(
            name="Target After",
            vorlagen_id=9001,
            tag=tag_after,
            region="CH",
            finished=True
        )

        # A past vote that should also be in the options
        past_tag = Abstimmungstag.objects.create(
            date=datetime.date(2024, 1, 1),
            name="Past Tag",
            stand=gs
        )
        past_vote = Vorlage.objects.create(
            name="Past Vote",
            vorlagen_id=9002,
            tag=past_tag,
            region="CH",
            finished=True
        )

        opts_after = get_behavior_options(target_after.vorlagen_id)
        # Election should be at the top of the dropdown
        self.assertTrue(len(opts_after) > 0)
        self.assertEqual(opts_after[0]["type"], "election")
        self.assertEqual(opts_after[0]["id"], "election_nrw2023")

        # Past vote should follow
        self.assertEqual(opts_after[1]["type"], "vote")
        self.assertEqual(opts_after[1]["vote_id"], past_vote.vorlagen_id)

        # 2. Target vote before the election date (2023-10-22)
        tag_before = Abstimmungstag.objects.create(
            date=datetime.date(2022, 11, 30),
            name="Tag Before",
            stand=gs
        )
        target_before = Vorlage.objects.create(
            name="Target Before",
            vorlagen_id=9003,
            tag=tag_before,
            region="CH",
            finished=True
        )

        opts_before = get_behavior_options(target_before.vorlagen_id)
        # Election should NOT be in the options
        for opt in opts_before:
            self.assertNotEqual(opt["type"], "election")

    @patch("abst.behavior.get_abst_results")
    def test_calculate_behavior_vote_smoothing(self, mock_get_abst_results):
        import datetime
        import polars as pl
        from abst.behavior import calculate_behavior
        from abst.models import GeoStand, Abstimmungstag, Vorlage, Gemeinde

        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))
        tag = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag Test",
            stand=gs
        )
        target = Vorlage.objects.create(
            name="Target Vote",
            vorlagen_id=7001,
            tag=tag,
            region="CH",
            finished=True
        )
        source = Vorlage.objects.create(
            name="Source Vote",
            vorlagen_id=7002,
            tag=tag,
            region="CH",
            finished=True
        )

        # Create 6 municipalities
        for i in range(1, 7):
            Gemeinde.objects.create(
                geo_id=i,
                name=f"Gemeinde {i}",
                kanton="Zürich",
                kanton_id=1,
                stand=gs
            )

        # Mock results dataframes
        target_df = pl.DataFrame({
            "geo_id": list(range(1, 7)),
            "ja_stimmen": [100] * 6,
            "nein_stimmen": [100] * 6,
            "anzahl_stimmberechtigte": [300] * 6,
            "status": ["completed"] * 6,
            "ja_prozent": [50.0] * 6,
            "stimmbeteiligung": [66.7] * 6,
        })
        source_df = pl.DataFrame({
            "geo_id": list(range(1, 7)),
            "ja_stimmen": [120] * 6,
            "nein_stimmen": [80] * 6,
            "anzahl_stimmberechtigte": [300] * 6,
            "status": ["completed"] * 6,
            "ja_prozent": [60.0] * 6,
            "stimmbeteiligung": [66.7] * 6,
        })

        def side_effect(abst_id):
            if abst_id == 7001:
                return target_df
            elif abst_id == 7002:
                return source_df
            return None

        mock_get_abst_results.side_effect = side_effect

        results = calculate_behavior(7001, "vote", 7002)

        # Check structure
        self.assertIn("links", results)
        self.assertIn("matrix", results)
        self.assertIn("source_labels", results)
        self.assertIn("target_labels", results)

        matrix = results["matrix"]
        self.assertEqual(len(matrix), 4)  # 3 source cols + Neuwähler
        self.assertEqual(len(matrix[0]), 4)

        # Ensure no row sum has 100% of its voters transition to a single target choice
        for r_idx, row in enumerate(matrix):
            row_sum = sum(row)
            if row_sum > 0:
                row_percents = [val / row_sum for val in row]
                for p in row_percents:
                    self.assertLess(p, 0.99)

    @patch("abst.behavior.query_election_strengths_df")
    @patch("abst.behavior.get_abst_results")
    def test_calculate_behavior_election_smoothing(self, mock_get_abst_results, mock_query_election_strengths_df):
        import datetime
        import polars as pl
        from abst.behavior import calculate_behavior
        from abst.models import GeoStand, Abstimmungstag, Vorlage, Gemeinde, Partei

        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))
        tag = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag Test",
            stand=gs
        )
        target = Vorlage.objects.create(
            name="Target Vote",
            vorlagen_id=7001,
            tag=tag,
            region="CH",
            finished=True
        )

        # Create 6 municipalities
        for i in range(1, 7):
            Gemeinde.objects.create(
                geo_id=i,
                name=f"Gemeinde {i}",
                kanton="Zürich",
                kanton_id=1,
                stand=gs
            )

        # Create parties
        Partei.objects.create(partei_id=1, name="SVP", kurzname="SVP")
        Partei.objects.create(partei_id=2, name="SP", kurzname="SP")

        # Mock results dataframes
        target_df = pl.DataFrame({
            "geo_id": list(range(1, 7)),
            "ja_stimmen": [100] * 6,
            "nein_stimmen": [100] * 6,
            "anzahl_stimmberechtigte": [300] * 6,
            "status": ["completed"] * 6,
            "ja_prozent": [50.0] * 6,
            "stimmbeteiligung": [66.7] * 6,
        })

        # 50% strength for SVP, 50% for SP
        election_df = pl.DataFrame({
            "geo_id": list(range(1, 7)),
            "1": [50.0] * 6,
            "2": [50.0] * 6,
        })

        mock_get_abst_results.return_value = target_df
        mock_query_election_strengths_df.return_value = election_df

        results = calculate_behavior(7001, "election", wahlen_scope="partei")

        # Check structure
        self.assertIn("links", results)
        self.assertIn("matrix", results)
        self.assertIn("source_labels", results)
        self.assertIn("target_labels", results)

        matrix = results["matrix"]
        self.assertEqual(len(matrix), 4)  # SVP, SP, Nichtwähler, Neuwähler
        self.assertEqual(len(matrix[0]), 4)

        # Ensure no row sum has 100% of its voters transition to a single target choice
        for r_idx, row in enumerate(matrix):
            row_sum = sum(row)
            if row_sum > 0:
                row_percents = [val / row_sum for val in row]
                for p in row_percents:
                    self.assertLess(p, 0.99)

    @patch("abst.behavior.get_abst_results")
    def test_generate_behavior_excel_vote(self, mock_get_abst_results):
        import datetime
        import io
        import polars as pl
        import pandas as pd
        from abst.behavior import generate_behavior_excel
        from abst.models import GeoStand, Abstimmungstag, Vorlage, Gemeinde

        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))
        tag = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag Test",
            stand=gs
        )
        target = Vorlage.objects.create(
            name="Target Vote",
            vorlagen_id=7001,
            tag=tag,
            region="CH",
            finished=True
        )
        source = Vorlage.objects.create(
            name="Source Vote",
            vorlagen_id=7002,
            tag=tag,
            region="CH",
            finished=True
        )

        # Create municipalities in two cantons: Zürich and Bern
        Gemeinde.objects.create(
            geo_id=1, name="Zürich Stadt", kanton="Zürich", kanton_id=1, stand=gs)
        Gemeinde.objects.create(
            geo_id=2, name="Winterthur", kanton="Zürich", kanton_id=1, stand=gs)
        Gemeinde.objects.create(geo_id=3, name="Bülach",
                                kanton="Zürich", kanton_id=1, stand=gs)
        Gemeinde.objects.create(geo_id=4, name="Uster",
                                kanton="Zürich", kanton_id=1, stand=gs)
        Gemeinde.objects.create(geo_id=5, name="Horgen",
                                kanton="Zürich", kanton_id=1, stand=gs)

        Gemeinde.objects.create(
            geo_id=6, name="Bern Stadt", kanton="Bern", kanton_id=2, stand=gs)
        Gemeinde.objects.create(geo_id=7, name="Biel",
                                kanton="Bern", kanton_id=2, stand=gs)
        Gemeinde.objects.create(geo_id=8, name="Thun",
                                kanton="Bern", kanton_id=2, stand=gs)
        Gemeinde.objects.create(geo_id=9, name="Köniz",
                                kanton="Bern", kanton_id=2, stand=gs)
        Gemeinde.objects.create(
            geo_id=10, name="Burgdorf", kanton="Bern", kanton_id=2, stand=gs)

        # Mock results dataframes
        target_df = pl.DataFrame({
            "geo_id": list(range(1, 11)),
            "ja_stimmen": [100] * 10,
            "nein_stimmen": [100] * 10,
            "anzahl_stimmberechtigte": [300] * 10,
            "status": ["completed"] * 10,
            "ja_prozent": [50.0] * 10,
            "stimmbeteiligung": [66.7] * 10,
        })
        source_df = pl.DataFrame({
            "geo_id": list(range(1, 11)),
            "ja_stimmen": [120] * 10,
            "nein_stimmen": [80] * 10,
            "anzahl_stimmberechtigte": [300] * 10,
            "status": ["completed"] * 10,
            "ja_prozent": [60.0] * 10,
            "stimmbeteiligung": [66.7] * 10,
        })

        def side_effect(abst_id):
            if abst_id == 7001:
                return target_df
            elif abst_id == 7002:
                return source_df
            return None

        mock_get_abst_results.side_effect = side_effect

        excel_bytes = generate_behavior_excel(7001, "vote", 7002)

        import zipfile
        import re
        with zipfile.ZipFile(io.BytesIO(excel_bytes)) as z:
            workbook_xml = z.read("xl/workbook.xml").decode("utf-8")
            sheet_names = re.findall(r'name="([^"]+)"', workbook_xml)

        self.assertIn("Wählerwanderung (Absolut)", sheet_names)
        self.assertIn("Wählerwanderung (Prozent)", sheet_names)
        self.assertIn("Kantonale Übersicht (Absolut)", sheet_names)
        self.assertIn("Kantonale Übersicht (Prozent)", sheet_names)
        self.assertIn("Zürich", sheet_names)
        self.assertIn("Bern", sheet_names)


class AdminActionTests(TestCase):
    def setUp(self):
        self.site = AdminSite()

    @patch("abst.admin.create_models")
    @patch("abst.admin.messages")
    def test_generate_projection_action(
        self, mock_messages, mock_create_models
    ):
        import datetime
        from abst.models import GeoStand, Abstimmungstag

        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))
        tag = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag Test",
            stand=gs
        )

        admin_inst = AbstimmungstagAdmin(Abstimmungstag, self.site)

        # Mock request
        from django.test import RequestFactory
        factory = RequestFactory()
        request = factory.get(f"/admin/abst/abstimmungstag/{tag.id}/change/")

        # Call the action
        response = admin_inst.generate_projection(request, tag.id)

        # Assertions
        mock_create_models.assert_called_once_with(tag)
        mock_messages.success.assert_called_once()
        self.assertEqual(response.status_code, 302)
        self.assertIn(
            f"/admin/abst/abstimmungstag/{tag.id}/change/", response.url)


class KantonalImportTests(TestCase):
    @patch("abst.store.requests.get")
    def test_fetch_results_kantonal_includes_zaehlkreise(self, mock_get):
        from abst.store import fetch_results_kantonal
        from abst.models import Kanton

        Kanton.objects.create(name="Zürich", short="ZH",
                              kanton_id=1, lang_code="de")

        # Mock JSON data
        mock_json = {
            "abstimmtag": "20260614",
            "kantone": [
                {
                    "geoLevelnummer": "1",
                    "geoLevelname": "Zürich",
                    "vorlagen": [

                        {
                            "vorlagenId": 1234,
                            "vorlagenTitel": [{"langKey": "de", "text": "Test Vorlage"}],
                            "vorlageBeendet": True,
                            "vorlageAngenommen": True,
                            "resultat": {"gebietAusgezaehlt": True},
                            "gemeinden": [
                                {
                                    "geoLevelnummer": "1",
                                    "geoLevelname": "Aeugst am Albis",
                                    "resultat": {
                                        "gebietAusgezaehlt": True,
                                        "jaStimmenInProzent": 50.0,
                                        "jaStimmenAbsolut": 100,
                                        "neinStimmenAbsolut": 100,
                                        "stimmbeteiligungInProzent": 50.0,
                                        "anzahlStimmberechtigte": 400
                                    }
                                }
                            ],
                            "zaehlkreise": [
                                {
                                    "geoLevelnummer": "10230",
                                    "geoLevelname": "Winterthur Altstadt",
                                    "resultat": {
                                        "gebietAusgezaehlt": True,
                                        "jaStimmenInProzent": 60.0,
                                        "jaStimmenAbsolut": 300,
                                        "neinStimmenAbsolut": 200,
                                        "stimmbeteiligungInProzent": 50.0,
                                        "anzahlStimmberechtigte": 1000
                                    }
                                }
                            ]
                        }
                    ]
                }
            ]
        }

        mock_response = mock_get.return_value
        mock_response.json.return_value = mock_json

        results, vorlagen = fetch_results_kantonal("http://mock-url.json")

        self.assertEqual(len(vorlagen), 1)
        self.assertEqual(vorlagen[0].vorlagen_id, 1234)
        self.assertTrue(vorlagen[0].has_zk)

        # Should have 2 results: 1 gemeinde + 1 zaehlkreis
        self.assertEqual(len(results), 2)

        geo_ids = [r.geo_id for r in results]
        self.assertIn(1, geo_ids)
        self.assertIn(10230, geo_ids)

        # Verify zaehlkreis data
        zk_res = next(r for r in results if r.geo_id == 10230)
        self.assertEqual(zk_res.result.ja_stimmen, 300)
        self.assertEqual(zk_res.result.nein_stimmen, 200)
        self.assertEqual(zk_res.result.stimmbeteiligung, 50.0)


class CorrelationTests(TestCase):
    def test_weighted_pearson_corr(self):
        import pandas as pd
        from abst.store import weighted_pearson_corr

        # Simple test: identical weights should match standard Pearson correlation
        x = pd.Series([1.0, 2.0, 3.0, 4.0])
        y = pd.Series([2.0, 4.0, 5.0, 8.0])
        w_equal = pd.Series([1.0, 1.0, 1.0, 1.0])

        r_weighted = weighted_pearson_corr(x, y, w_equal)
        r_pandas = x.corr(y)
        self.assertAlmostEqual(r_weighted, r_pandas, places=6)

        # Unequal weights should change the result
        # Give massive weight to the third point, which doesn't lie on the line between others
        w_unequal = pd.Series([1.0, 1.0, 1000.0, 1.0])
        r_weighted_unequal = weighted_pearson_corr(x, y, w_unequal)
        self.assertNotAlmostEqual(r_weighted_unequal, r_pandas, places=4)


@override_settings(
    STORAGES={
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
)
class ResidualsTests(TestCase):
    def test_vorlage_residuals_view(self):
        import datetime
        from abst.models import GeoStand, Abstimmungstag, Vorlage
        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))
        tag = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag Test",
            stand=gs
        )
        vorlage = Vorlage.objects.create(
            name="Test Vote",
            vorlagen_id=9999,
            tag=tag,
            region="CH",
            finished=True
        )

        response = self.client.get("/9999/residuals/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "abst/vorlage_residuals.html")

    @patch("numpy.load")
    @patch("abst.store.get_influx_client")
    @patch("abst.geo.get_geo_id_list")
    def test_get_residuals_data_success(self, mock_get_geo_id_list, mock_get_influx_client, mock_np_load):
        import datetime
        import pandas as pd
        from abst.models import GeoStand, Abstimmungstag, Vorlage, Gemeinde
        from abst.store import get_residuals_data
        from django.core.files.base import ContentFile

        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))
        tag = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag Test",
            stand=gs
        )
        tag.projection.save("dummy_ja.npy", ContentFile(b"dummy ja"))
        tag.projection_bet.save("dummy_bet.npy", ContentFile(b"dummy bet"))
        tag.save()

        vorlage = Vorlage.objects.create(
            name="Test Vote",
            vorlagen_id=8888,
            tag=tag,
            region="CH",
            finished=True
        )

        Gemeinde.objects.create(geo_id=1, name="G1", kanton="ZH", kanton_id=1, stand=gs)
        Gemeinde.objects.create(geo_id=2, name="G2", kanton="ZH", kanton_id=1, stand=gs)

        dummy_proj_ja = np.array([[1.0, 0.5], [1.0, -0.5]])
        dummy_proj_bet = np.array([[1.0, 0.2], [1.0, -0.2]])
        
        def mock_load_side_effect(f, *args, **kwargs):
            if "dummy_ja" in f.name:
                return dummy_proj_ja
            return dummy_proj_bet
        mock_np_load.side_effect = mock_load_side_effect

        mock_get_geo_id_list.return_value = [1, 2]

        mock_client = mock_get_influx_client.return_value.__enter__.return_value
        mock_query_api = mock_client.query_api.return_value
        
        mock_df = pd.DataFrame({
            "geo_id": [1, 2],
            "status": ["final", "final"],
            "ja_prozent": [60.0, 40.0],
            "stimmbeteiligung": [50.0, 48.0],
            "anzahl_stimmberechtigte": [1000, 2000]
        })
        mock_query_api.query_data_frame.return_value = mock_df

        data = get_residuals_data(8888)
        self.assertEqual(len(data), 2)
        
        first = data[0]
        self.assertEqual(first["geo_id"], 1)
        self.assertIn("actual_ja", first)
        self.assertIn("predicted_ja", first)
        self.assertIn("residual_ja", first)
        self.assertIn("name", first)
        self.assertIn("kanton", first)

        try:
            tag.projection.delete()
            tag.projection_bet.delete()
        except Exception:
            pass

    @patch("numpy.load")
    @patch("abst.store.get_influx_client")
    @patch("abst.geo.get_geo_id_list")
    def test_export_residuals(self, mock_get_geo_id_list, mock_get_influx_client, mock_np_load):
        import datetime
        import pandas as pd
        from abst.models import GeoStand, Abstimmungstag, Vorlage, Gemeinde
        from django.core.files.base import ContentFile

        gs = GeoStand.objects.create(
            url="http://test.com", date=datetime.date(2025, 1, 1))
        tag = Abstimmungstag.objects.create(
            date=datetime.date(2025, 11, 30),
            name="Tag Test",
            stand=gs
        )
        tag.projection.save("dummy_ja.npy", ContentFile(b"dummy ja"))
        tag.projection_bet.save("dummy_bet.npy", ContentFile(b"dummy bet"))
        tag.save()

        vorlage = Vorlage.objects.create(
            name="Test Vote",
            vorlagen_id=7777,
            tag=tag,
            region="CH",
            finished=True
        )

        Gemeinde.objects.create(geo_id=1, name="G1", kanton="ZH", kanton_id=1, stand=gs)
        Gemeinde.objects.create(geo_id=2, name="G2", kanton="ZH", kanton_id=1, stand=gs)

        dummy_proj_ja = np.array([[1.0, 0.5], [1.0, -0.5]])
        dummy_proj_bet = np.array([[1.0, 0.2], [1.0, -0.2]])
        
        def mock_load_side_effect(f, *args, **kwargs):
            if "dummy_ja" in f.name:
                return dummy_proj_ja
            return dummy_proj_bet
        mock_np_load.side_effect = mock_load_side_effect

        mock_get_geo_id_list.return_value = [1, 2]

        mock_client = mock_get_influx_client.return_value.__enter__.return_value
        mock_query_api = mock_client.query_api.return_value
        
        mock_df = pd.DataFrame({
            "geo_id": [1, 2],
            "status": ["final", "final"],
            "ja_prozent": [60.0, 40.0],
            "stimmbeteiligung": [50.0, 48.0],
            "anzahl_stimmberechtigte": [1000, 2000]
        })
        mock_query_api.query_data_frame.return_value = mock_df

        response = self.client.get("/api/abst/7777/residuals/export")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn("attachment; filename=", response["Content-Disposition"])

        try:
            tag.projection.delete()
            tag.projection_bet.delete()
        except Exception:
            pass




class ExportApiTests(TestCase):
    """The export is what the presentation repository builds against.

    Its shapes are a contract with theme/components/Vote*.vue over in
    do-slidevs, and a deck keeps its copy of the answer on disk — so a
    renamed field breaks decks that were already built.
    """

    def test_slim_topology_renames_layers_and_drops_districts(self):
        from abst.export_api import slim_topology

        topo = {
            "type": "Topology",
            "transform": {"scale": [1, 1], "translate": [0, 0]},
            "arcs": [[[0, 0], [1, 1]]],
            "objects": {
                "K4kant_20220101_gf": {
                    "type": "GeometryCollection",
                    "geometries": [
                        {
                            "type": "Polygon",
                            "arcs": [[0]],
                            "properties": {"kantId": 1, "kantName": "Zürich"},
                        }
                    ],
                },
                "K4bezk_20230101_gf": {
                    "type": "GeometryCollection",
                    "geometries": [{"type": "Polygon", "arcs": [[0]], "properties": {}}],
                },
                "K4voge_20250101_gf": {
                    "type": "GeometryCollection",
                    "geometries": [
                        {
                            "type": "Polygon",
                            "arcs": [[0]],
                            "properties": {
                                "vogeId": 1,
                                "vogeName": "Aeugst am Albis",
                                "kantId": 1,
                                "bezkName": "Affoltern",
                            },
                        }
                    ],
                },
            },
        }

        slim = slim_topology(topo)

        self.assertEqual(set(slim["objects"]), {"kantone", "gemeinden"})
        self.assertEqual(slim["arcs"], topo["arcs"])
        self.assertEqual(slim["transform"], topo["transform"])
        # Only the properties the deck joins or labels on survive.
        self.assertEqual(
            slim["objects"]["gemeinden"]["geometries"][0]["properties"],
            {"vogeId": 1, "vogeName": "Aeugst am Albis", "kantId": 1},
        )

    def test_slim_topology_merges_zaehlkreise_layers(self):
        """Zählkreise arrive as one layer per city and must end up together."""
        from abst.export_api import slim_topology

        def kreis(geo_id):
            return {
                "type": "Polygon",
                "arcs": [[0]],
                "properties": {
                    "id": geo_id,
                    "name": f"Kreis {geo_id}",
                    "vogeId": 261,
                    "kantId": 1,
                },
            }

        topo = {
            "transform": {"scale": [1, 1], "translate": [0, 0]},
            "arcs": [],
            "objects": {
                "zaehlkreise_ZH_Stadt": {
                    "type": "GeometryCollection",
                    "geometries": [kreis(10261)],
                },
                "zaehlkreise_ZH_Wint": {
                    "type": "GeometryCollection",
                    "geometries": [kreis(10230)],
                },
            },
        }

        slim = slim_topology(topo)

        self.assertEqual(list(slim["objects"]), ["zaehlkreise"])
        self.assertEqual(len(slim["objects"]["zaehlkreise"]["geometries"]), 2)

    def test_export_needs_a_configured_token(self):
        from django.test import override_settings

        with override_settings(EXPORT_TOKENS=["geheim"]):
            self.assertEqual(self.client.get("/api/export/vorlagen").status_code, 401)
            self.assertEqual(
                self.client.get(
                    "/api/export/vorlagen", headers={"X-Abst-Token": "falsch"}
                ).status_code,
                401,
            )
            self.assertEqual(
                self.client.get(
                    "/api/export/vorlagen", headers={"X-Abst-Token": "geheim"}
                ).status_code,
                200,
            )

    def test_export_is_off_without_tokens(self):
        """An empty list must not become an open door."""
        from django.test import override_settings

        with override_settings(EXPORT_TOKENS=[]):
            self.assertEqual(
                self.client.get(
                    "/api/export/vorlagen", headers={"X-Abst-Token": ""}
                ).status_code,
                401,
            )

    def test_total_sums_final_and_predicted_rows(self):
        """Half-counted votes arrive as two rows; the deck shows one number."""
        import polars as pl
        from unittest.mock import patch

        from abst.export_api import _total

        df = pl.DataFrame(
            {
                "status": ["final", "prediction"],
                "ja_stimmen": [300, 100],
                "nein_stimmen": [200, 400],
                "anzahl_stimmberechtigte": [2000, 2000],
            }
        )
        with patch("abst.export_api.get_abst_result_total", return_value=df):
            total = _total(1)

        self.assertEqual(total["ja_stimmen"], 400)
        self.assertEqual(total["nein_stimmen"], 600)
        self.assertEqual(total["ja_prozent"], 40.0)
        self.assertEqual(total["stimmbeteiligung"], 25.0)
        # Any predicted part makes the whole figure a projection.
        self.assertEqual(total["status"], "prediction")

    def test_metric_format_follows_the_metric_id(self):
        """The deck labels its axes with this; a count is not a percentage."""
        from abst.export_api import _metric_format

        self.assertEqual(_metric_format("ja_prozent"), "percent")
        self.assertEqual(_metric_format("stimmbeteiligung"), "percent")
        self.assertEqual(_metric_format("pop_foreign_ratio_pct_2024"), "percent")
        self.assertEqual(_metric_format("pop_change_pct_10yr"), "percent")
        self.assertEqual(_metric_format("pop_comp_births_rate_per_1000_2024"), "dec")
        self.assertEqual(_metric_format("pop_total_2024"), "int")
        self.assertEqual(_metric_format("anzahl_stimmberechtigte"), "int")

    def test_metriken_are_listable_and_searchable(self):
        from django.test import override_settings

        with override_settings(EXPORT_TOKENS=["geheim"]):
            kopf = {"X-Abst-Token": "geheim"}
            alle = self.client.get("/api/export/metriken", headers=kopf).json()
            self.assertGreater(len(alle), 100)
            self.assertTrue(all({"id", "name", "format"} <= set(m) for m in alle))

            treffer = self.client.get(
                "/api/export/metriken", {"search": "stimmbeteiligung"}, headers=kopf
            ).json()
            self.assertEqual([m["id"] for m in treffer], ["stimmbeteiligung"])

    def test_slim_topology_matches_layer_names_in_any_case(self):
        """2025 writes "K4voge_…", 2026 writes "k4voge_…".

        Matching letter for letter dropped exactly the two layers the map is
        made of, and left a file that still looked plausible: lakes, outline
        and counting districts were all there.
        """
        from abst.export_api import slim_topology

        def topo(prefix_kant, prefix_voge):
            return {
                "transform": {"scale": [1, 1], "translate": [0, 0]},
                "arcs": [],
                "objects": {
                    f"{prefix_kant}_20260101_gf_ohne_seen": {
                        "type": "GeometryCollection",
                        "geometries": [
                            {"type": "Polygon", "arcs": [[0]],
                             "properties": {"kantId": 1, "kantName": "Zürich"}}
                        ],
                    },
                    f"{prefix_voge}_20260101_gf": {
                        "type": "GeometryCollection",
                        "geometries": [
                            {"type": "Polygon", "arcs": [[0]],
                             "properties": {"vogeId": 1, "vogeName": "Aeugst", "kantId": 1}}
                        ],
                    },
                },
            }

        for kant, voge in [("K4kant", "K4voge"), ("k4kant", "k4voge")]:
            with self.subTest(schreibweise=f"{kant}/{voge}"):
                objects = slim_topology(topo(kant, voge))["objects"]
                self.assertEqual(set(objects), {"kantone", "gemeinden"})
                self.assertEqual(len(objects["gemeinden"]["geometries"]), 1)

    def test_parteifarben_only_cover_party_identities(self):
        """Ja, Nein and Enthaltung must not carry a colour from here.

        They are a polarity, not an identity: the slide deck renders them in
        the poles of its own diverging ramp so a flow diagram matches the map
        on the neighbouring slide.
        """
        from abst.farben import PARTEI_FARBEN, parteifarben_fuer

        labels = ["SVP", "SP", "Ja (Ziel)", "Nein (Ziel)", "Enthaltung (Ziel)", "Gibtsnicht"]
        farben = parteifarben_fuer(labels)

        self.assertEqual(farben, {"SVP": PARTEI_FARBEN["SVP"], "SP": PARTEI_FARBEN["SP"]})

    def test_parteifarben_are_hex_values(self):
        from abst.farben import ALLE_FARBEN

        for label, hex_wert in ALLE_FARBEN.items():
            with self.subTest(label=label):
                self.assertRegex(hex_wert, r"^#[0-9a-fA-F]{6}$")


class CantonalSummaryTests(TestCase):
    """Befund 1: cantons that report every Gemeinde in one batch (BS, GE, SH
    on 27.09.2026) never got a national_prediction_summary row."""

    # geo_id -> (kanton_id, ja_prozent, stimmbeteiligung, stimmberechtigte)
    GEMEINDEN = {
        261: (1, 55.0, 50.0, 300_000),   # ZH, Zürich
        230: (1, 45.0, 45.0, 90_000),    # ZH, Winterthur
        2701: (12, 60.0, 52.0, 150_000),  # BS, Basel
        2703: (12, 48.0, 58.0, 16_000),   # BS, Riehen
        2702: (12, 40.0, 61.0, 1_000),    # BS, Bettingen
    }

    def setUp(self):
        import datetime

        from abst import predict
        from abst.models import Abstimmungstag, Gemeinde, GeoStand, Kanton, Vorlage

        predict._predict_cache.clear()
        predict._projection_cache.clear()

        stand = GeoStand.objects.create(url="http://test", date=datetime.date(2026, 1, 1))
        Kanton.objects.create(name="Zürich", short="ZH", kanton_id=1)
        Kanton.objects.create(name="Basel-Stadt", short="BS", kanton_id=12)
        for geo_id, (kanton_id, *_rest) in self.GEMEINDEN.items():
            Gemeinde.objects.create(
                name=str(geo_id), geo_id=geo_id, kanton=str(kanton_id),
                kanton_id=kanton_id, stand=stand,
            )
        self.tag = Abstimmungstag.objects.create(
            date=datetime.date(2026, 9, 27), name="Test", stand=stand
        )
        self.tag.projection.name = "ja.npy"
        self.tag.projection_bet.name = "bet.npy"
        self.tag.save()
        n = len(self.GEMEINDEN)
        predict._projection_cache[self.tag.id] = (np.ones((n, 1)), np.ones((n, 1)))

        self.vorlage = Vorlage.objects.create(
            name="BS Vorlage", vorlagen_id=900001, tag=self.tag,
            kantonal=True, region="BS",
        )

    def _results(self, known):
        return [
            {
                "geo_id": geo_id,
                "ja_prozent": self.GEMEINDEN[geo_id][1],
                "stimmbeteiligung": self.GEMEINDEN[geo_id][2],
                "status": "final",
            }
            for geo_id in known
        ]

    def _stimmberechtigte(self):
        import polars as pl

        return pl.DataFrame({
            "geo_id": list(self.GEMEINDEN),
            "anzahl_stimmberechtigte": [g[3] for g in self.GEMEINDEN.values()],
        })

    def _run_predict_and_store(self, known):
        from abst.predict import predict_and_store

        with (
            patch("abst.predict.get_abst_results", return_value=self._results(known)),
            patch("abst.predict.get_stimmberechtigte", return_value=self._stimmberechtigte()),
            patch("abst.predict.get_confidence_percentiles", return_value=None),
            patch("abst.store.store_results") as store_results,
            patch("abst.store.store_national_summary") as store_summary,
        ):
            predict_and_store(self.vorlage.vorlagen_id)
        return store_results, store_summary

    def _expected_counted_yes(self, geo_ids):
        voters = {g: self.GEMEINDEN[g][3] * self.GEMEINDEN[g][2] / 100 for g in geo_ids}
        yes = sum(voters[g] * self.GEMEINDEN[g][1] / 100 for g in geo_ids)
        return yes / sum(voters.values()) * 100

    def test_open_gemeinden_follow_the_large_counted_ones(self):
        from abst import predict

        # Feature scale like the real SVD components, so alpha stays minor.
        n = len(self.GEMEINDEN)
        predict._projection_cache[self.tag.id] = (np.full((n, 1), 100.0), np.full((n, 1), 100.0))

        with (
            patch("abst.predict.get_abst_results", return_value=self._results([2701, 2702])),
            patch("abst.predict.get_stimmberechtigte", return_value=self._stimmberechtigte()),
        ):
            results = predict.predict_results(self.vorlage.vorlagen_id)

        riehen = next(r for r in results if r.geo_id == 2703)
        # Törbel on 29.11.2026: 424 Stimmberechtigte moved the KMG projection
        # by 4.5 Pp. Basel (150'000, 60 %) has to outweigh Bettingen
        # (1'000, 40 %); an unweighted fit lands near their plain mean of 50.
        self.assertGreater(riehen.result.ja_prozent, 57.0)

    def test_whole_canton_in_one_batch_writes_summary(self):
        store_results, store_summary = self._run_predict_and_store([2701, 2702, 2703])

        store_results.assert_not_called()
        store_summary.assert_called_once()
        kwargs = store_summary.call_args.kwargs
        expected = self._expected_counted_yes([2701, 2702, 2703])
        self.assertAlmostEqual(kwargs["counted_yes"], expected)
        self.assertAlmostEqual(kwargs["projected_yes"], expected)

    def test_whole_canton_in_one_batch_and_finished_writes_summary(self):
        self.vorlage.finished = True
        self.vorlage.save()

        store_results, store_summary = self._run_predict_and_store([2701, 2702, 2703])

        store_results.assert_not_called()
        store_summary.assert_called_once()
        self.assertAlmostEqual(
            store_summary.call_args.kwargs["projected_yes"],
            self._expected_counted_yes([2701, 2702, 2703]),
        )

    def test_partial_canton_still_predicts_and_summarises(self):
        store_results, store_summary = self._run_predict_and_store([2701])

        store_results.assert_called_once()
        predicted = {r.geo_id for r in store_results.call_args.args[0]}
        self.assertEqual(predicted, {2702, 2703})
        store_summary.assert_called_once()

    def test_no_summary_when_open_gemeinden_have_no_prediction(self):
        self.tag.projection.name = ""
        self.tag.save()

        store_results, store_summary = self._run_predict_and_store([2701])

        store_results.assert_not_called()
        store_summary.assert_not_called()

    def _run_task(self, known):
        from abst.tasks import predict_results_task

        with (
            patch("abst.predict.get_abst_results", return_value=self._results(known)),
            patch("abst.tasks.predict_and_store") as predict_and_store,
            patch("abst.tasks.update_vorlage"),
            patch("ticker.tasks.refresh_ticker_state"),
        ):
            predict_results_task(self.vorlage.vorlagen_id)
        return predict_and_store

    def test_task_runs_for_complete_canton_with_few_gemeinden(self):
        from abst.models import Gemeinde

        # Smallest case: a canton that has fewer Gemeinden than the usual
        # threshold of three known results.
        Gemeinde.objects.filter(geo_id=2702).delete()

        self._run_task([2701, 2703]).assert_called_once_with(self.vorlage.vorlagen_id)

    def test_task_waits_for_more_results_in_partial_canton(self):
        self._run_task([2701, 2703]).assert_not_called()


@override_settings(
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
)
class ManualResultsTests(TestCase):
    """The form enters a Gemeinde's results for every Vorlage of the day at once."""

    def setUp(self):
        import datetime

        from django.contrib.auth.models import User

        from abst.models import Abstimmungstag, Gemeinde, GeoStand, Kanton, Vorlage

        stand = GeoStand.objects.create(url="http://test", date=datetime.date(2026, 1, 1))
        Kanton.objects.create(name="Basel-Stadt", short="BS", kanton_id=12)
        Kanton.objects.create(name="Zürich", short="ZH", kanton_id=1)
        Gemeinde.objects.create(name="Riehen", geo_id=2703, kanton="BS", kanton_id=12, stand=stand)
        tag = Abstimmungstag.objects.create(date=datetime.date(2026, 11, 29), name="Test", stand=stand)
        for vorlagen_id, region, kantonal in ((7001, "CH", False), (7002, "BS", True), (7003, "ZH", True)):
            Vorlage.objects.create(
                name=str(vorlagen_id), vorlagen_id=vorlagen_id, tag=tag, region=region, kantonal=kantonal
            )
        self.client.force_login(User.objects.create_user("redaktion"))

    def _post(self, results, stored=None, overwrite=False, **headers):
        with (
            patch("abst.api.get_abst_results", return_value=stored),
            patch("abst.store.store_results") as store_results,
            patch("abst.store.update_vorlage"),
            patch("abst.tasks.predict_results_task") as task,
        ):
            response = self.client.post(
                "/api/abst/manual-results",
                data={
                    "geo_id": 2703, "anzahl_stimmberechtigte": 1000,
                    "results": results, "overwrite": overwrite,
                },
                content_type="application/json",
                headers=headers,
            )
        return response, store_results, task

    def test_lists_federal_and_own_canton_vorlagen(self):
        with (
            patch("abst.api.get_abst_results", return_value=None),
            patch("abst.store.get_stimmberechtigte", return_value=None),
        ):
            response = self.client.get("/api/abst/manual-results/2703")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([v["vorlage_id"] for v in response.json()["vorlagen"]], [7001, 7002])

    def test_stores_all_vorlagen_of_the_gemeinde_in_one_request(self):
        response, store_results, task = self._post([
            {"vorlage_id": 7001, "ja_stimmen": 300, "nein_stimmen": 200},
            {"vorlage_id": 7002, "ja_stimmen": 100, "nein_stimmen": 400},
        ])

        self.assertEqual(response.status_code, 200)
        stored = {r.vorlage_id: r.result.ja_prozent for r in store_results.call_args.args[0]}
        self.assertEqual(stored, {7001: 60.0, 7002: 20.0})
        self.assertEqual({c.args[0] for c in task.delay.call_args_list}, {7001, 7002})

    def test_another_cantons_vorlage_rejects_the_whole_entry(self):
        response, store_results, _task = self._post([
            {"vorlage_id": 7001, "ja_stimmen": 300, "nein_stimmen": 200},
            {"vorlage_id": 7003, "ja_stimmen": 100, "nein_stimmen": 400},
        ])

        self.assertEqual(response.status_code, 400)
        self.assertIn("7003", response.json()["detail"])
        store_results.assert_not_called()

    @override_settings(INGEST_TOKENS=["ingest"], EXPORT_TOKENS=["export"])
    def test_an_agent_writes_with_an_ingest_token_only(self):
        self.client.logout()
        result = [{"vorlage_id": 7001, "ja_stimmen": 300, "nein_stimmen": 200}]

        refused, store_results, _task = self._post(result, **{"X-Abst-Token": "export"})
        self.assertEqual(refused.status_code, 401)
        store_results.assert_not_called()

        accepted, store_results, _task = self._post(result, **{"X-Abst-Token": "ingest"})
        self.assertEqual(accepted.status_code, 200)
        store_results.assert_called_once()

    def test_a_foreign_page_cannot_write_through_a_logged_in_browser(self):
        from django.contrib.auth.models import User
        from django.test import Client

        self.client = Client(enforce_csrf_checks=True)
        result = [{"vorlage_id": 7001, "ja_stimmen": 300, "nein_stimmen": 200}]
        self.assertEqual(self._post(result)[0].status_code, 401)

        self.client.force_login(User.objects.get(username="redaktion"))
        refused, store_results, _task = self._post(result)
        self.assertEqual(refused.status_code, 403)
        store_results.assert_not_called()

        # The form's page hands out the token that its own requests send.
        self.client.get("/manual-entry/")
        token = self.client.cookies["csrftoken"].value
        accepted, store_results, _task = self._post(result, **{"X-CSRFToken": token})
        self.assertEqual(accepted.status_code, 200)
        store_results.assert_called_once()

    def test_a_different_stored_result_needs_overwrite(self):
        import polars as pl

        # The official import skips numbers it has stored, so this would stay.
        stored = pl.DataFrame({
            "geo_id": [2703], "status": ["final"], "ja_stimmen": [310], "nein_stimmen": [190],
        })
        result = [{"vorlage_id": 7001, "ja_stimmen": 300, "nein_stimmen": 200}]

        refused, store_results, _task = self._post(result, stored=stored)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("7001", refused.json()["detail"])
        store_results.assert_not_called()

        accepted, store_results, _task = self._post(result, stored=stored, overwrite=True)
        self.assertEqual(accepted.status_code, 200)
        store_results.assert_called_once()


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)
class GeodataTests(TestCase):
    """The maps get their geometry through us, and only that."""

    def setUp(self):
        import datetime

        from django.core.files.base import ContentFile

        from abst.models import Abstimmungstag, GeoStand, Vorlage

        self.stand = GeoStand.objects.create(url="http://test", date=datetime.date(2026, 1, 1))
        self.stand.document.save("stand.json", ContentFile(b'{"type": "Topology"}'))
        tag = Abstimmungstag.objects.create(date=datetime.date(2026, 11, 29), name="Test", stand=self.stand)
        Vorlage.objects.create(name="Test", vorlagen_id=7001, tag=tag)

    def test_every_map_page_links_to_data_that_loads(self):
        for page in ("/7001/map/", "/7001/analyse/", "/wahlen/map/"):
            with self.subTest(page=page):
                link = self.client.get(page).context["geo_link"]
                self.assertContains(self.client.get(page), f"'{link}'")
                response = self.client.get(link)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "application/json")
                self.assertEqual(b"".join(response.streaming_content), b'{"type": "Topology"}')

    def test_a_stand_without_a_file_has_no_link_and_no_data(self):
        self.stand.document.delete()

        self.assertEqual(self.client.get("/7001/map/").context["geo_link"], "")
        self.assertEqual(self.client.get(f"/geodata/{self.stand.pk}/").status_code, 404)

    def test_no_address_from_the_visitor_is_opened(self):
        import tempfile

        with tempfile.NamedTemporaryFile() as secret:
            secret.write(b"geheim")
            secret.flush()
            for path in ("/proxy-geodata/", f"/geodata/{self.stand.pk}/"):
                with self.subTest(path=path):
                    response = self.client.get(path, {"url": f"file://{secret.name}"})
                    self.assertNotIn(b"geheim", response.getvalue())
