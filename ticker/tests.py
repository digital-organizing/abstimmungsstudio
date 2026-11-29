"""Tests for the significance gate.

The detector decides whether the ticker speaks at all, so it is the part worth
pinning down. It is a pure function over snapshot dicts, so these need no
database, no Influx and no vote day.
"""

from django.test import SimpleTestCase, TestCase

from abst.models import Abstimmungstag, GeoStand, Vorlage
from ticker.events import CITY_MIN_SHARE, detect
from ticker.models import TickerEvent
from ticker.service import dismiss_event, pending_events, sync_events


def snapshot(**overrides) -> dict:
    """A mid-afternoon federal vote heading for a clear No."""
    base = {
        "vorlage_id": 1,
        "name": "Testvorlage",
        "region": "CH",
        "doppeltes_mehr": False,
        "finished": False,
        "angenommen": False,
        "ja_staende": 0.0,
        "nein_staende": 0.0,
        "gemeinden_final": 400,
        "gemeinden_total": 2100,
        "total_voters": 1_000_000,
        "counted_share": 20.0,
        "counted_yes": 44.0,
        "projected_yes": 44.0,
        "ci_10": 42.0,
        "ci_90": 46.0,
        "mae": 1.0,
        "projected_bet": 45.0,
        "kantone": [],
        "large": [],
        "outliers": [],
    }
    base.update(overrides)
    return base


def kinds(events) -> list[str]:
    return [e["kind"] for e in events]


class QuietByDefaultTests(SimpleTestCase):
    def test_no_projection_means_no_events(self):
        self.assertEqual(detect(snapshot(projected_yes=None), None), [])

    def test_too_little_counted_means_no_events(self):
        self.assertEqual(detect(snapshot(counted_share=1.0), None), [])

    def test_unchanged_state_produces_no_new_keys(self):
        # detect() is stateless: a standing fact like "decided" is re-reported
        # every time, and the stable key is what stops it being posted twice.
        current = snapshot()
        first = detect(current, None)
        again = detect(current, current)
        self.assertEqual(
            {e["key"] for e in again} - {e["key"] for e in first}, set()
        )

    def test_small_drift_is_not_worth_a_post(self):
        events = detect(snapshot(projected_yes=44.8), snapshot())
        self.assertNotIn("shift", kinds(events))


class FirstSignalTests(SimpleTestCase):
    def test_first_projection_is_reported_once(self):
        events = detect(snapshot(), None)
        self.assertIn("first_signal", kinds(events))

    def test_first_signal_does_not_repeat_after_a_post(self):
        events = detect(snapshot(), snapshot())
        self.assertNotIn("first_signal", kinds(events))

    def test_a_curtain_raiser_does_not_swallow_the_first_projection(self):
        # An entry written before counting starts carries a snapshot with no
        # projection. The first real projection must still be reported.
        before_counting = snapshot(
            counted_share=0.0, projected_yes=None, ci_10=None, ci_90=None
        )
        events = detect(snapshot(), before_counting)
        self.assertIn("first_signal", kinds(events))

    def test_an_empty_previous_snapshot_is_treated_as_no_post(self):
        events = detect(snapshot(), {})
        self.assertIn("first_signal", kinds(events))


class DecidedTests(SimpleTestCase):
    def test_one_sided_band_is_decided(self):
        events = detect(snapshot(ci_10=42.0, ci_90=46.0), None)
        self.assertIn("decided", kinds(events))

    def test_band_across_fifty_is_not_decided(self):
        events = detect(snapshot(projected_yes=49.5, ci_10=47.0, ci_90=52.0), None)
        self.assertNotIn("decided", kinds(events))

    def test_too_early_to_call(self):
        events = detect(snapshot(counted_share=5.0), None)
        self.assertNotIn("decided", kinds(events))


class MovementTests(SimpleTestCase):
    def test_crossing_fifty_is_a_flip(self):
        events = detect(snapshot(projected_yes=51.0), snapshot(projected_yes=48.0))
        flip = [e for e in events if e["kind"] == "flip"]
        self.assertEqual(len(flip), 1)
        self.assertEqual(flip[0]["severity"], 3)

    def test_big_move_on_the_same_side_is_a_shift(self):
        events = detect(snapshot(projected_yes=41.0), snapshot(projected_yes=44.0))
        self.assertIn("shift", kinds(events))

    def test_a_flip_is_not_also_reported_as_a_shift(self):
        events = detect(snapshot(projected_yes=52.0), snapshot(projected_yes=44.0))
        self.assertIn("flip", kinds(events))
        self.assertNotIn("shift", kinds(events))

    def test_flip_keys_differ_so_a_second_flip_is_seen(self):
        first = detect(snapshot(projected_yes=51.0, gemeinden_final=400), snapshot(projected_yes=48.0))
        second = detect(snapshot(projected_yes=48.0, gemeinden_final=900), snapshot(projected_yes=51.0))
        self.assertNotEqual(first[0]["key"], second[0]["key"])


class PlaceTests(SimpleTestCase):
    def city(self, **overrides):
        place = {
            "geo_id": 261,
            "name": "Zürich",
            "status": "final",
            "yes": 58.0,
            "bet": 50.0,
            "voters": 250_000,
            "residual": 6.0,
        }
        place.update(overrides)
        return place

    def test_large_city_reporting_is_an_event(self):
        events = detect(snapshot(large=[self.city()]), snapshot())
        self.assertIn("city_in", kinds(events))

    def test_a_city_still_counting_is_not(self):
        events = detect(snapshot(large=[self.city(status="predicted")]), snapshot())
        self.assertNotIn("city_in", kinds(events))

    def test_a_small_place_is_not_news(self):
        below = int(1_000_000 * CITY_MIN_SHARE / 100) - 1
        events = detect(snapshot(large=[self.city(voters=below)]), snapshot())
        self.assertNotIn("city_in", kinds(events))

    def test_outliers_are_surfaced_with_low_severity(self):
        outlier = {
            "geo_id": 2701,
            "name": "Riehen",
            "kanton": "BS",
            "yes": 61.0,
            "expected": 52.0,
            "residual": 9.0,
            "voters": 15_000,
        }
        events = detect(snapshot(outliers=[outlier]), snapshot())
        found = [e for e in events if e["kind"] == "outlier"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["severity"], 1)


class StaendemehrTests(SimpleTestCase):
    def test_volksmehr_without_staendemehr_is_flagged(self):
        events = detect(
            snapshot(
                doppeltes_mehr=True,
                projected_yes=52.0,
                ci_10=51.0,
                ci_90=53.0,
                ja_staende=9.0,
                nein_staende=14.0,
            ),
            None,
        )
        self.assertIn("staende_split", kinds(events))

    def test_agreement_is_not_flagged(self):
        events = detect(
            snapshot(
                doppeltes_mehr=True,
                projected_yes=52.0,
                ci_10=51.0,
                ci_90=53.0,
                ja_staende=18.0,
                nein_staende=5.0,
            ),
            None,
        )
        self.assertNotIn("staende_split", kinds(events))

    def test_too_few_cantons_counted_is_not_flagged(self):
        events = detect(
            snapshot(
                doppeltes_mehr=True,
                projected_yes=52.0,
                ci_10=51.0,
                ci_90=53.0,
                ja_staende=1.0,
                nein_staende=2.0,
            ),
            None,
        )
        self.assertNotIn("staende_split", kinds(events))


class FinalTests(SimpleTestCase):
    def test_final_result_is_the_only_event_left(self):
        events = detect(
            snapshot(
                finished=True,
                angenommen=False,
                large=[
                    {
                        "geo_id": 261,
                        "name": "Zürich",
                        "status": "final",
                        "yes": 58.0,
                        "voters": 250_000,
                        "residual": 6.0,
                    }
                ],
            ),
            snapshot(),
        )
        self.assertEqual(kinds(events), ["final"])
        self.assertEqual(events[0]["severity"], 3)

    def test_final_reports_the_direction(self):
        events = detect(snapshot(finished=True, angenommen=True, projected_yes=56.0), None)
        self.assertIn("Ja", events[0]["summary"])


class SyncEventTests(TestCase):
    """The persistence layer is what actually guarantees "say it once"."""

    def setUp(self):
        stand = GeoStand.objects.create(date="2026-09-27", url="https://example.invalid/s")
        tag = Abstimmungstag.objects.create(
            date="2026-09-27", name="Testtag", stand=stand
        )
        self.vorlage = Vorlage.objects.create(
            name="Testvorlage", vorlagen_id=999001, region="CH", tag=tag
        )

    def test_the_same_observation_is_only_created_once(self):
        first = sync_events(self.vorlage, snapshot())
        second = sync_events(self.vorlage, snapshot())
        self.assertTrue(first)
        self.assertEqual(second, [])

    def test_a_dismissed_event_does_not_come_back(self):
        created = sync_events(self.vorlage, snapshot())
        event = next(e for e in created if e.kind == "decided")
        dismiss_event(event, "zu früh")

        sync_events(self.vorlage, snapshot())
        event.refresh_from_db()
        self.assertEqual(event.status, TickerEvent.Status.DISMISSED)
        self.assertEqual(pending_events(self.vorlage).filter(kind="decided").count(), 0)

    def test_finishing_retires_everything_except_the_result(self):
        sync_events(self.vorlage, snapshot())
        self.assertGreater(pending_events(self.vorlage).count(), 1)

        sync_events(self.vorlage, snapshot(finished=True, angenommen=False))

        remaining = list(pending_events(self.vorlage))
        self.assertEqual([e.kind for e in remaining], ["final"])


class SnapshotScopeTests(TestCase):
    """build_snapshot against canned Influx rows (Befunde 3 and 4)."""

    def setUp(self):
        from abst.models import Gemeinde, Kanton

        stand = GeoStand.objects.create(date="2026-09-27", url="https://example.invalid/s")
        tag = Abstimmungstag.objects.create(date="2026-09-27", name="Testtag", stand=stand)
        Kanton.objects.create(name="Zürich", short="ZH", kanton_id=1)
        Kanton.objects.create(name="Bern", short="BE", kanton_id=2)
        zuerich = Gemeinde.objects.create(
            name="Zürich", geo_id=261, kanton="ZH", kanton_id=1, stand=stand
        )
        Gemeinde.objects.create(
            name="Winterthur", geo_id=230, kanton="ZH", kanton_id=1, stand=stand
        )
        from abst.models import Zaehlkreis

        Zaehlkreis.objects.create(name="Kreis 2", geo_id=20261, gemeinde=zuerich)
        self.vorlage = Vorlage.objects.create(
            name="Testvorlage", vorlagen_id=999002, region="CH", tag=tag
        )

    def _snapshot(self, results, residuals=(), kantone=None):
        import polars as pl
        from unittest.mock import patch

        from ticker.state import build_snapshot

        with (
            patch("ticker.state.get_abst_results", return_value=pl.DataFrame(results)),
            patch("ticker.state.get_residuals_data", return_value=list(residuals)),
            patch(
                "ticker.state.get_abst_result_kantone",
                return_value=pl.DataFrame(kantone) if kantone else pl.DataFrame(),
            ),
            patch("ticker.state.get_national_timeline", return_value=[]),
        ):
            return build_snapshot(self.vorlage)

    def _row(self, geo_id, status, voters, yes=50.0):
        return {
            "geo_id": geo_id,
            "status": status,
            "anzahl_stimmberechtigte": voters,
            "ja_prozent": yes,
            "stimmbeteiligung": 45.0,
        }

    def test_stadtkreise_are_not_counted_as_gemeinden(self):
        snap = self._snapshot(
            [
                self._row(261, "prediction", 240_000),
                self._row(20261, "final", 30_000),
                self._row(230, "final", 80_000),
            ],
            residuals=[
                {"geo_id": 20261, "name": "20261", "residual_ja": 9.0,
                 "anzahl_stimmberechtigte": 30_000, "actual_ja": 60, "predicted_ja": 51},
            ],
        )

        self.assertEqual(snap["gemeinden_total"], 2)
        self.assertEqual(snap["gemeinden_final"], 1)
        self.assertEqual(snap["total_voters"], 320_000)
        self.assertEqual(snap["counted_share"], 25.0)
        self.assertEqual({p["geo_id"] for p in snap["large"]}, {261, 230})
        self.assertEqual(snap["outliers"], [])

    def test_a_half_counted_canton_is_one_row(self):
        snap = self._snapshot(
            [self._row(230, "final", 80_000)],
            kantone=[
                {"kanton": "1", "status": "final", "ja_stimmen": 30,
                 "nein_stimmen": 70, "anzahl_stimmberechtigte": 200},
                {"kanton": "1", "status": "prediction", "ja_stimmen": 20,
                 "nein_stimmen": 80, "anzahl_stimmberechtigte": 200},
                {"kanton": "2", "status": "final", "ja_stimmen": 60,
                 "nein_stimmen": 40, "anzahl_stimmberechtigte": 200},
            ],
        )

        self.assertEqual(
            snap["kantone"],
            [
                {"kanton": "BE", "status": "final", "standesstimme": 1.0,
                 "yes": 60.0, "counted_yes": 60.0},
                {"kanton": "ZH", "status": "partial", "standesstimme": 1.0,
                 "yes": 25.0, "counted_yes": 30.0},
            ],
        )
        self.assertEqual(
            snap["staende"],
            {
                "counted": {"ja": 1.0, "nein": 0.0, "offen": 1.0},
                "projected": {"ja": 1.0, "nein": 1.0},
            },
        )

    def test_half_cantons_count_half(self):
        from abst.models import Kanton

        Kanton.objects.filter(short="BE").update(stimmen=1)
        snap = self._snapshot(
            [self._row(230, "final", 80_000)],
            kantone=[
                {"kanton": "2", "status": "final", "ja_stimmen": 60,
                 "nein_stimmen": 40, "anzahl_stimmberechtigte": 200},
            ],
        )
        self.assertEqual(snap["staende"]["counted"]["ja"], 0.5)

    def test_complete_since_is_kept_across_refreshes(self):
        rows = [self._row(261, "final", 240_000), self._row(230, "final", 80_000)]
        first = self._snapshot(rows)
        self.assertEqual(first["complete_since"], first["ts"])

        from unittest.mock import patch
        import polars as pl

        from ticker.state import build_snapshot

        earlier = {"complete_since": "2026-09-27T12:00:00"}
        with (
            patch("ticker.state.get_abst_results", return_value=pl.DataFrame(rows)),
            patch("ticker.state.get_residuals_data", return_value=[]),
            patch("ticker.state.get_abst_result_kantone", return_value=pl.DataFrame()),
            patch("ticker.state.get_national_timeline", return_value=[]),
        ):
            again = build_snapshot(self.vorlage, earlier)
        self.assertEqual(again["complete_since"], "2026-09-27T12:00:00")


class DismissReasonTests(TestCase):
    def setUp(self):
        stand = GeoStand.objects.create(date="2026-09-27", url="https://example.invalid/s")
        tag = Abstimmungstag.objects.create(date="2026-09-27", name="Testtag", stand=stand)
        self.vorlage = Vorlage.objects.create(
            name="Testvorlage", vorlagen_id=999003, region="CH", tag=tag
        )
        self.event = sync_events(self.vorlage, snapshot())[0]

    def test_an_overlong_reason_is_rejected_and_the_event_stays_open(self):
        from django.test import override_settings

        with override_settings(TICKER_API_TOKEN="t"):
            response = self.client.post(
                f"/api/ticker/vorlage/{self.vorlage.vorlagen_id}/dismiss",
                data={"keys": [self.event.key], "reason": "x" * 700},
                content_type="application/json",
                headers={"Authorization": "Bearer t"},
            )

        self.assertEqual(response.status_code, 422)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, TickerEvent.Status.PENDING)

    def test_the_service_truncates_as_a_safety_net(self):
        dismiss_event(self.event, "x" * 700)
        self.event.refresh_from_db()
        self.assertEqual(len(self.event.dismiss_reason), 512)


class WarningTests(SimpleTestCase):
    def test_counted_without_projection_warns(self):
        from ticker.state import snapshot_warnings

        self.assertEqual(
            snapshot_warnings(snapshot(projected_yes=None, counted_share=40.0)),
            ["no_projection"],
        )

    def test_early_count_without_projection_is_normal(self):
        from ticker.state import snapshot_warnings

        self.assertEqual(
            snapshot_warnings(snapshot(projected_yes=None, counted_share=4.0)), []
        )

    def test_long_complete_but_not_official_warns(self):
        import datetime

        from ticker.state import snapshot_warnings

        snap = snapshot(complete_since="2026-09-27T12:00:00")
        at = lambda hm: datetime.datetime.fromisoformat(f"2026-09-27T{hm}")  # noqa: E731
        self.assertEqual(snapshot_warnings(snap, at("12:20")), [])
        self.assertEqual(snapshot_warnings(snap, at("12:31")), ["awaiting_official"])
        snap["finished"] = True
        self.assertEqual(snapshot_warnings(snap, at("12:31")), [])


class StaendeFromCantonsTests(SimpleTestCase):
    def test_counted_cantons_win_over_lagging_upstream(self):
        # 27.09.: upstream said 0:8.5 while 23 cantons had long rejected.
        events = detect(
            snapshot(
                doppeltes_mehr=True,
                projected_yes=52.0,
                ci_10=51.0,
                ci_90=53.0,
                ja_staende=0.0,
                nein_staende=8.5,
                staende={
                    "counted": {"ja": 14.0, "nein": 5.0, "offen": 4.0},
                    "projected": {"ja": 16.0, "nein": 7.0},
                },
            ),
            None,
        )
        self.assertNotIn("staende_split", kinds(events))

    def test_split_is_severity_three(self):
        events = detect(
            snapshot(
                doppeltes_mehr=True,
                projected_yes=52.0,
                ci_10=51.0,
                ci_90=53.0,
                staende={
                    "counted": {"ja": 4.0, "nein": 12.5, "offen": 6.5},
                    "projected": {"ja": 7.0, "nein": 16.0},
                },
            ),
            None,
        )
        split = [e for e in events if e["kind"] == "staende_split"]
        self.assertEqual(split[0]["severity"], 3)
        self.assertEqual(split[0]["payload"]["nein_staende"], 12.5)


class MovementBaselineTests(TestCase):
    """Befund 9: 595371 had the same non-story dismissed four times."""

    def setUp(self):
        from ticker.service import create_post

        stand = GeoStand.objects.create(date="2026-09-27", url="https://example.invalid/s")
        tag = Abstimmungstag.objects.create(date="2026-09-27", name="Testtag", stand=stand)
        self.vorlage = Vorlage.objects.create(
            name="Testvorlage", vorlagen_id=999004, region="ZH", tag=tag
        )
        create_post(self.vorlage, "Hochrechnung 67 %", snapshot(projected_yes=67.0,
                    ci_10=65.0, ci_90=69.0))

    def _shifts(self, yes, counted):
        created = sync_events(
            self.vorlage,
            snapshot(projected_yes=yes, ci_10=yes - 2, ci_90=yes + 2, gemeinden_final=counted),
        )
        return [e for e in created if e.kind == "shift"]

    def test_a_dismissed_shift_moves_the_baseline(self):
        first = self._shifts(65.3, 75)
        self.assertEqual(len(first), 1)
        dismiss_event(first[0], "pendelt")

        self.assertEqual(self._shifts(65.1, 92), [])
        self.assertEqual(self._shifts(65.6, 102), [])

    def test_real_movement_after_a_dismissal_still_fires(self):
        dismiss_event(self._shifts(65.3, 75)[0], "pendelt")
        self.assertEqual(len(self._shifts(63.5, 92)), 1)


class OpenStatusTests(TestCase):
    def test_a_warning_alone_keeps_a_vorlage_in_the_open_list(self):
        from django.test import override_settings

        from ticker.models import TickerState

        stand = GeoStand.objects.create(date="2026-09-27", url="https://example.invalid/s")
        tag = Abstimmungstag.objects.create(date="2026-09-27", name="Testtag", stand=stand)
        stuck = Vorlage.objects.create(name="GE", vorlagen_id=999005, region="GE", tag=tag)
        quiet = Vorlage.objects.create(name="ZH", vorlagen_id=999006, region="ZH", tag=tag)
        TickerState.objects.create(
            vorlage=stuck, snapshot=snapshot(projected_yes=None, counted_share=100.0)
        )
        TickerState.objects.create(vorlage=quiet, snapshot=snapshot())

        with override_settings(TICKER_API_TOKEN="t"):
            response = self.client.get(
                "/api/ticker/status?date=2026-09-27&open_only=true",
                headers={"Authorization": "Bearer t"},
            )

        rows = response.json()
        self.assertEqual([r["vorlage_id"] for r in rows], [999005])
        self.assertEqual(rows[0]["snapshot"]["warnings"], ["no_projection"])


class EventLogTests(TestCase):
    def test_the_log_shows_dismissed_events_with_their_reason(self):
        from django.test import override_settings

        stand = GeoStand.objects.create(date="2026-09-27", url="https://example.invalid/s")
        tag = Abstimmungstag.objects.create(date="2026-09-27", name="Testtag", stand=stand)
        vorlage = Vorlage.objects.create(
            name="Testvorlage", vorlagen_id=999007, region="CH", tag=tag
        )
        dismissed, *others = sync_events(vorlage, snapshot())
        dismiss_event(dismissed, "Kein Muster")

        with override_settings(TICKER_API_TOKEN="t"):
            response = self.client.get(
                "/api/ticker/events?status=dismissed",
                headers={"Authorization": "Bearer t"},
            )

        rows = response.json()
        self.assertEqual([r["key"] for r in rows], [dismissed.key])
        self.assertEqual(rows[0]["dismiss_reason"], "Kein Muster")
        self.assertEqual(rows[0]["vorlage_id"], 999007)
