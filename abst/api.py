import polars as pl
from typing import Literal

from django.conf import settings
from django.db.models import Q
from django.http import HttpResponse
from django.utils.crypto import constant_time_compare
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.pagination import paginate
from ninja.security import APIKeyHeader, SessionAuth, django_auth

from abst.geo import get_geo_id_list
from abst.models import Abstimmungstag, Gemeinde, Kanton, Partei, Vorlage, Zaehlkreis
from abst.predict import predict_results, prepare_predict_data
from abst.schema import (
    AbstimmungstagSchema,
    GemeindeResult,
    GemeindeSchema,
    KantonSchema,
    ScatterOptionsSchema,
    ScatterPointSchema,
    ResultsGemeindeSchema,
    ResultsKantonSchema,
    ResultsTotalSchema,
    VorlageListingSchema,
    ResidualPointSchema,
)
from abst.store import (
    get_abst_result_history,
    get_abst_result_kantone,
    get_abst_result_total,
    get_abst_results,
    get_scatterplot_data,
    COMMUNE_STATS_METRICS,
)

router = Router()


@router.get("kantone/", response=list[KantonSchema])
def get_kantone(request):
    kantone = Kanton.objects.all()
    return kantone


@router.get("tage/", response=list[AbstimmungstagSchema])
def get_abstimmungstage(request):
    tage = Abstimmungstag.objects.all().order_by("-date")
    return tage


@router.get("vorlagen", response=list[VorlageListingSchema])
@paginate(per_page=50)
def get_vorlagen(
    request,
    region: str | None = None,
    date: str | None = None,
    name: str | None = None,
    sort_by: str | None = None,
    sort_dir: str | None = None,
):
    vorlagen = Vorlage.objects.all()
    if region is not None:
        vorlagen = vorlagen.filter(region=region)

    if date is not None:
        vorlagen = vorlagen.filter(tag__date=date)

    if name is not None:
        vorlagen = vorlagen.filter(name__icontains=name.lower())

    if sort_by:
        valid_sort_fields = {
            "vorlagen_id": "vorlagen_id",
            "name": "name",
            "region": "region",
            "finished": "finished",
            "angenommen": "angenommen",
            "date": "tag__date",
            "result.jaStimmenInProzent": "result__jaStimmenInProzent",
            "result.stimmbeteiligungInProzent": "result__stimmbeteiligungInProzent",
        }
        if sort_by in valid_sort_fields:
            sort_field = valid_sort_fields[sort_by]
            if sort_dir == "desc":
                sort_field = "-" + sort_field
            vorlagen = vorlagen.order_by(sort_field)
        else:
            vorlagen = vorlagen.order_by("-tag__date", "vorlagen_id")
    else:
        vorlagen = vorlagen.order_by("-tag__date", "vorlagen_id")

    return vorlagen


@router.get("{vorlage_id}/geodata", response=str)
def get_geodata_link(request, vorlage_id: int):
    vorlage = Vorlage.objects.get(vorlagen_id=vorlage_id)
    return vorlage.tag.stand.document.url if vorlage.tag.stand.document else ""


@router.get("{vorlage_id}/total", response=list[ResultsTotalSchema])
def get_results_total(request, vorlage_id: int):
    total = get_abst_result_total(vorlage_id)
    if total is None:
        return []
    return total.to_dicts()


@router.get("{vorlage_id}/kantone", response=list[ResultsKantonSchema])
def get_results_kantone(request, vorlage_id: int):
    return get_abst_result_kantone(vorlage_id).to_dicts()


@router.get("{vorlage_id}/gemeinden/stand", response=list[GemeindeSchema])
def get_gemeinden_stand(request, vorlage_id: int):
    vorlage = Vorlage.objects.get(vorlagen_id=vorlage_id)
    stand = vorlage.tag.stand

    if not stand.document:
        return []

    gemeinden = Gemeinde.objects.filter(stand=stand).order_by("geo_id")

    return gemeinden


@router.get("{vorlage_id}/zaehlkreise/stand", response=list[GemeindeSchema])
def get_zaehlkreise_stand(request, vorlage_id: int):
    vorlage = Vorlage.objects.get(vorlagen_id=vorlage_id)
    stand = vorlage.tag.stand

    if not stand.document:
        return []

    zaehlkreise = (
        Zaehlkreis.objects.filter(gemeinde__stand=stand)
        .select_related("gemeinde")
        .order_by("geo_id")
    )

    return [
        {
            "name": z.name,
            "geo_id": z.geo_id,
            "kanton": z.gemeinde.kanton,
            "kanton_id": z.gemeinde.kanton_id,
        }
        for z in zaehlkreise
    ]


@router.get("{vorlage_id}/gemeinden", response=list[ResultsGemeindeSchema])
def get_results_gemeinden(request, vorlage_id: int):
    vorlage = Vorlage.objects.get(vorlagen_id=vorlage_id)

    if vorlage.kantonal:
        kanton = Kanton.objects.get(short=vorlage.region)
        geo_ids = get_geo_id_list(
            vorlage.tag.stand, kanton_id=kanton.kanton_id)
    else:
        geo_ids = get_geo_id_list(vorlage.tag.stand)

    df_geo = pl.DataFrame({"geo_id": geo_ids})

    df_results = get_abst_results(vorlage_id)
    if df_results is None:
        return []

    return df_results.to_dicts()


@router.get("{vorlage_id}/{geo_id}/result", response=list[GemeindeResult])
def get_result_history(request, vorlage_id: int, geo_id: int):
    result = get_abst_result_history(vorlage_id, geo_id)
    print(result)

    return result.to_dicts()


class PredictTestSchema(Schema):
    known_geo_ids: list[int]


class ResultPredictionReportSchema(Schema):
    mae_ja_prozent: float
    mae_stimmbeteiligung: float
    num_evaluated: int
    pred_ja_prozent: float


class SinglePredictionSchema(Schema):
    geo_id: int
    ja_prozent: float
    stimmbeteiligung: float


class TestPredictionResponseSchema(Schema):
    report: ResultPredictionReportSchema
    predictions: list[SinglePredictionSchema]


def _scatter_metrics() -> list[dict[str, str]]:
    base_metrics = [
        {"id": "ja_prozent", "name": "Abstimmungsresultat Ja in %"},
        {"id": "stimmbeteiligung", "name": "Stimmbeteiligung in %"},
        {"id": "anzahl_stimmberechtigte", "name": "Anzahl Stimmberechtigte"},
        {"id": "wahlen_result", "name": "Wahlresultat"},
        {"id": "abstimmung_result", "name": "Andere Abstimmung"},
    ]
    for k, v in COMMUNE_STATS_METRICS.items():
        base_metrics.append({"id": k, "name": v})
    return base_metrics


def _scatter_scopes() -> list[dict[str, str]]:
    return [
        {"id": "partei", "name": "Partei"},
        {"id": "parteigruppe", "name": "Parteigruppe"},
        {"id": "lager", "name": "Parteipolitisches Lager"},
    ]


def _scatter_wahlen_options() -> tuple[
    list[dict[str, int | str]],
    list[dict[str, int | str]],
    list[dict[str, int | str]],
]:
    parteien = [
        {
            "id": p.partei_id,
            "name": p.kurzname or p.name,
        }
        for p in Partei.objects.all().order_by("name")
    ]

    parteigruppen = [
        {
            "id": int(g["parteigruppen_id"]),
            "name": g["parteigruppen_name"],
        }
        for g in Partei.objects.exclude(parteigruppen_id=None)
        .exclude(parteigruppen_name="")
        .values("parteigruppen_id", "parteigruppen_name")
        .distinct()
        .order_by("parteigruppen_name")
    ]

    lager = [
        {
            "id": int(l["parteipolitische_lager_id"]),
            "name": l["parteipolitische_lager_name"],
        }
        for l in Partei.objects.exclude(parteipolitische_lager_id=None)
        .exclude(parteipolitische_lager_name="")
        .values("parteipolitische_lager_id", "parteipolitische_lager_name")
        .distinct()
        .order_by("parteipolitische_lager_name")
    ]

    return parteien, parteigruppen, lager


def _scatter_color_modes():
    base_modes = [
        {"id": "solid", "name": "Feste Farbe"},
        {"id": "canton", "name": "Nach Kanton"},
    ]

    color_metrics = _scatter_metrics()
    for metric in color_metrics:
        base_modes.append(
            {"id": metric["id"], "name": f"Nach {metric['name']}"})

    return base_modes


@router.get("{vorlage_id}/scatter/options", response=ScatterOptionsSchema)
def get_scatter_options(request, vorlage_id: int):
    parteien, parteigruppen, lager = _scatter_wahlen_options()
    return {
        "metrics": _scatter_metrics(),
        "scopes": _scatter_scopes(),
        "color_modes": _scatter_color_modes(),
        "parteien": parteien,
        "parteigruppen": parteigruppen,
        "lager": lager,
    }


@router.get("{vorlage_id}/scatter/data", response=list[ScatterPointSchema])
def get_scatter_data(
    request,
    vorlage_id: int,
    x_metric: str = "ja_prozent",
    y_metric: str = "stimmbeteiligung",
    size_metric: str = "anzahl_stimmberechtigte",
    color_metric: str | None = None,
    wahlen_scope: Literal["partei", "parteigruppe", "lager"] = "partei",
    wahlen_option_id: int | None = None,
    wahlen_mode: Literal["current", "last", "diff"] = "current",
    abstimmung_vorlage_id: int | None = None,
    abstimmung_result_mode: Literal["ja_prozent",
                                    "stimmbeteiligung"] = "ja_prozent",
):
    try:
        df = get_scatterplot_data(
            vorlage_id=vorlage_id,
            x_metric=x_metric,
            y_metric=y_metric,
            size_metric=size_metric,
            wahlen_scope=wahlen_scope,
            wahlen_option_id=wahlen_option_id,
            wahlen_mode=wahlen_mode,
            abstimmung_vorlage_id=abstimmung_vorlage_id,
            abstimmung_result_mode=abstimmung_result_mode,
            color_metric=color_metric,
        )
    except ValueError as exc:
        raise HttpError(400, str(exc)) from exc

    if df.is_empty():
        return []

    df = df.filter(
        pl.col("x_value").is_not_null()
        & pl.col("y_value").is_not_null()
        & pl.col("size_value").is_not_null()
    )

    return df.to_dicts()


@router.get("{vorlage_id}/scatter/export.xlsx")
def export_scatter_xlsx(
    request,
    vorlage_id: int,
    x_metric: str = "ja_prozent",
    y_metric: str = "stimmbeteiligung",
    size_metric: str = "anzahl_stimmberechtigte",
    color_metric: str | None = None,
    wahlen_scope: Literal["partei", "parteigruppe", "lager"] = "partei",
    wahlen_option_id: int | None = None,
    wahlen_mode: Literal["current", "last", "diff"] = "current",
    abstimmung_vorlage_id: int | None = None,
    abstimmung_result_mode: Literal["ja_prozent",
                                    "stimmbeteiligung"] = "ja_prozent",
):
    try:
        df = get_scatterplot_data(
            vorlage_id=vorlage_id,
            x_metric=x_metric,
            y_metric=y_metric,
            size_metric=size_metric,
            wahlen_scope=wahlen_scope,
            wahlen_option_id=wahlen_option_id,
            wahlen_mode=wahlen_mode,
            abstimmung_vorlage_id=abstimmung_vorlage_id,
            abstimmung_result_mode=abstimmung_result_mode,
            color_metric=color_metric,
        )
    except ValueError as exc:
        raise HttpError(400, str(exc)) from exc

    if not df.is_empty():
        df = df.filter(
            pl.col("x_value").is_not_null()
            & pl.col("y_value").is_not_null()
            & pl.col("size_value").is_not_null()
        )

    import io

    output = io.BytesIO()
    export_df = df.rename(
        {
            "name": "gemeinde",
            "x_value": "x_wert",
            "y_value": "y_wert",
            "size_value": "groesse_wert",
        }
    )
    export_df.write_excel(workbook=output, worksheet="Scatterplot")
    output.seek(0)

    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="scatterplot_{vorlage_id}.xlsx"'
    )
    return response


class ManualVorlageResultSchema(Schema):
    vorlage_id: int
    ja_stimmen: int
    nein_stimmen: int


class ManualResultsInputSchema(Schema):
    """One Gemeinde's results for all Vorlagen of the day, as it reports them."""

    geo_id: int
    anzahl_stimmberechtigte: int
    results: list[ManualVorlageResultSchema]
    # The official import only writes numbers it has not seen, so a stored
    # final result that differs would never be corrected again.
    overwrite: bool = False


class IngestToken(APIKeyHeader):
    """Lets an agent that fetches results elsewhere enter them like the form.

    Separate from the export tokens on purpose: those only read, these write
    results that feed the projection and the public pages.
    """

    param_name = "X-Abst-Token"

    def authenticate(self, request, key):
        tokens = getattr(settings, "INGEST_TOKENS", [])
        if key and any(constant_time_compare(key, token) for token in tokens):
            return key
        return None


class SessionWrite(SessionAuth):
    """The session for requests that change something: with a CSRF check.

    Only for somebody who is logged in, so that everybody else gets a 401
    rather than an error about CSRF.
    """

    def _get_key(self, request):
        return super()._get_key(request) if request.user.is_authenticated else None


# An agent uses the token, the form the session.
MANUAL_RESULTS_AUTH = [IngestToken(), SessionWrite()]


def _manual_entry_tag() -> Abstimmungstag:
    tag = Abstimmungstag.objects.order_by("-date").first()
    if not tag:
        raise HttpError(400, "Keine Abstimmungstage vorhanden.")
    return tag


def _manual_location(tag: Abstimmungstag, geo_id: int) -> tuple[str, str, int]:
    """Name, Kanton and kanton_id of a Gemeinde or Zählkreis of the tag's stand."""
    gemeinde = Gemeinde.objects.filter(geo_id=geo_id, stand=tag.stand).first()
    if gemeinde:
        return gemeinde.name, gemeinde.kanton, gemeinde.kanton_id
    zaehlkreis = (
        Zaehlkreis.objects.select_related("gemeinde")
        .filter(geo_id=geo_id, gemeinde__stand=tag.stand)
        .first()
    )
    if not zaehlkreis:
        raise HttpError(400, "Ungültige Gemeinde/Zählkreis für diesen Abstimmungstag.")
    return zaehlkreis.name, zaehlkreis.gemeinde.kanton, zaehlkreis.gemeinde.kanton_id


def _manual_vorlagen(tag: Abstimmungstag, kanton_id: int):
    """The Vorlagen a Gemeinde votes on: all federal ones and its canton's."""
    kanton = Kanton.objects.filter(kanton_id=kanton_id).first()
    vorlagen = Vorlage.objects.filter(tag=tag)
    if kanton:
        vorlagen = vorlagen.filter(Q(kantonal=False) | Q(region=kanton.short))
    else:
        vorlagen = vorlagen.filter(kantonal=False)
    return vorlagen.order_by("kantonal", "vorlagen_id")


@router.get("manual-results/{geo_id}", auth=MANUAL_RESULTS_AUTH)
def get_manual_results(request, geo_id: int):
    """Everything the form needs for one Gemeinde: its Vorlagen and what is stored."""
    tag = _manual_entry_tag()
    _name, _kanton, kanton_id = _manual_location(tag, geo_id)

    rows = []
    stimmberechtigte = None
    for vorlage in _manual_vorlagen(tag, kanton_id):
        row = {
            "vorlage_id": vorlage.vorlagen_id,
            "name": vorlage.name,
            "region": vorlage.region or "CH",
            "exists": False,
            "status": None,
            "ja_stimmen": None,
            "nein_stimmen": None,
        }
        results = get_abst_results(vorlage.vorlagen_id)
        if results is not None:
            found = results.filter(pl.col("geo_id") == geo_id)
            if not found.is_empty():
                stored = found.to_dicts()[0]
                # A prediction row is the model's guess, not something to edit.
                if stored.get("status") == "final":
                    row.update(
                        exists=True,
                        status="final",
                        ja_stimmen=stored.get("ja_stimmen"),
                        nein_stimmen=stored.get("nein_stimmen"),
                    )
                    stimmberechtigte = stimmberechtigte or stored.get("anzahl_stimmberechtigte")
        rows.append(row)

    if not stimmberechtigte:
        from abst.store import get_stimmberechtigte

        try:
            df_stimm = get_stimmberechtigte()
            found = df_stimm.filter(pl.col("geo_id") == geo_id) if df_stimm is not None else None
            if found is not None and not found.is_empty():
                stimmberechtigte = int(found.to_dicts()[0]["anzahl_stimmberechtigte"])
        except Exception:
            pass

    return {"anzahl_stimmberechtigte": stimmberechtigte, "vorlagen": rows}


@router.post("manual-results", auth=MANUAL_RESULTS_AUTH)
def post_manual_results(request, data: ManualResultsInputSchema):
    """Store one Gemeinde's results for several Vorlagen at once.

    Everything is checked before anything is written, so a typo in one row
    does not leave the Gemeinde half entered.
    """
    import datetime
    import logging

    from abst.schema import Result
    from abst.store import store_results, update_vorlage
    from abst.tasks import predict_results_task

    tag = _manual_entry_tag()
    geo_name, kanton_name, kanton_id = _manual_location(tag, data.geo_id)
    allowed = {v.vorlagen_id for v in _manual_vorlagen(tag, kanton_id)}

    if not data.results:
        raise HttpError(400, "Keine Resultate angegeben.")
    if data.anzahl_stimmberechtigte < 0:
        raise HttpError(400, "Anzahl Stimmberechtigte darf nicht negativ sein.")

    seen = set()
    for entry in data.results:
        if entry.vorlage_id not in allowed:
            raise HttpError(400, f"Vorlage {entry.vorlage_id} wird in dieser Gemeinde nicht abgestimmt.")
        if entry.vorlage_id in seen:
            raise HttpError(400, f"Vorlage {entry.vorlage_id} ist doppelt angegeben.")
        seen.add(entry.vorlage_id)
        if entry.ja_stimmen < 0 or entry.nein_stimmen < 0:
            raise HttpError(400, "Stimmen dürfen nicht negativ sein.")
        if entry.ja_stimmen + entry.nein_stimmen > data.anzahl_stimmberechtigte:
            raise HttpError(
                400,
                f"Vorlage {entry.vorlage_id}: Ja und Nein zusammen übersteigen die Stimmberechtigten.",
            )

    if not data.overwrite:
        conflicts = []
        for entry in data.results:
            stored = get_abst_results(entry.vorlage_id)
            if stored is None:
                continue
            row = stored.filter((pl.col("geo_id") == data.geo_id) & (pl.col("status") == "final"))
            if row.is_empty():
                continue
            existing = row.to_dicts()[0]
            if (existing["ja_stimmen"], existing["nein_stimmen"]) != (entry.ja_stimmen, entry.nein_stimmen):
                conflicts.append(entry.vorlage_id)
        if conflicts:
            raise HttpError(
                409,
                f"Für Vorlage {', '.join(map(str, conflicts))} ist ein anderes Resultat erfasst. "
                "Mit overwrite=true überschreiben.",
            )

    timestamp = datetime.datetime.now().timestamp()
    stimm = data.anzahl_stimmberechtigte
    results = []
    for entry in data.results:
        total = entry.ja_stimmen + entry.nein_stimmen
        results.append(
            GemeindeResult(
                timestamp=timestamp,
                geo_id=data.geo_id,
                vorlage_id=entry.vorlage_id,
                geo_name=geo_name,
                kanton=kanton_name,
                kanton_id=kanton_id,
                result=Result(
                    final=True,
                    ja_stimmen=entry.ja_stimmen,
                    nein_stimmen=entry.nein_stimmen,
                    anzahl_stimmberechtigte=stimm,
                    stimmbeteiligung=(total / stimm * 100) if stimm > 0 else 0.0,
                    ja_prozent=(entry.ja_stimmen / total * 100) if total > 0 else 0.0,
                ),
            )
        )
    store_results(results)

    logger = logging.getLogger(__name__)
    for entry in data.results:
        # Current numbers update immediately; the projection follows in the worker.
        update_vorlage(entry.vorlage_id)
        try:
            predict_results_task.delay(entry.vorlage_id)
        except Exception as e:
            logger.warning(f"Failed to queue prediction task, running synchronously: {e}")
            try:
                predict_results_task(entry.vorlage_id)
            except Exception as sync_exc:
                logger.error(f"Failed to run prediction task synchronously: {sync_exc}")

    return {"saved": [entry.vorlage_id for entry in data.results]}


@router.post(
    "{vorlage_id}/test_prediction",
    response=TestPredictionResponseSchema,
    auth=SessionWrite(),
)
def test_prediction(request, vorlage_id: int, payload: PredictTestSchema):
    predicted = predict_results(
        vorlage_id, known_geo_ids=payload.known_geo_ids)

    ja_values, bet_values, mask, geo_ids = prepare_predict_data(vorlage_id)

    true_ja = dict(zip(geo_ids, ja_values))
    true_bet = dict(zip(geo_ids, bet_values))
    old_mask = dict(zip(geo_ids, mask))

    accuracies_ja = []
    accuracies_bet = []

    pred_dicts = []

    pred_ja = 0
    pred_nein = 0

    for p in predicted or []:
        if p.result is None:
            continue
        geo_id = p.geo_id
        if not old_mask.get(geo_id, True):
            diff_ja = abs(p.result.ja_prozent - true_ja.get(geo_id, 0.0))
            diff_bet = abs(p.result.stimmbeteiligung -
                           true_bet.get(geo_id, 0.0))
            accuracies_ja.append(diff_ja)
            accuracies_bet.append(diff_bet)

        pred_ja += p.result.ja_stimmen
        pred_nein += p.result.nein_stimmen

        pred_dicts.append(
            {
                "geo_id": geo_id,
                "ja_prozent": p.result.ja_prozent,
                "stimmbeteiligung": p.result.stimmbeteiligung,
            }
        )

    report = {
        "mae_ja_prozent": sum(accuracies_ja) / len(accuracies_ja)
        if accuracies_ja
        else 0.0,
        "mae_stimmbeteiligung": sum(accuracies_bet) / len(accuracies_bet)
        if accuracies_bet
        else 0.0,
        "num_evaluated": len(accuracies_ja),
        "pred_ja_prozent": pred_ja / (pred_ja + pred_nein) * 100
        if (pred_ja + pred_nein) > 0
        else 0.0,
    }

    return {"report": report, "predictions": pred_dicts}


class BehaviorOptionSchema(Schema):
    id: str
    name: str
    type: Literal["vote", "election"]
    vote_id: int | None = None
    election_year: int | None = None


class FlowLinkSchema(Schema):
    source: str
    target: str
    value: float


class BehaviorCalculationSchema(Schema):
    source_labels: list[str]
    target_labels: list[str]
    links: list[FlowLinkSchema]
    total_votes: float


@router.get(
    "{vorlage_id}/behavior/options",
    response=list[BehaviorOptionSchema],
    auth=django_auth,
)
def api_get_behavior_options(request, vorlage_id: int):
    from abst.behavior import get_behavior_options
    try:
        return get_behavior_options(vorlage_id)
    except Exception as e:
        raise HttpError(400, str(e))


@router.get(
    "{vorlage_id}/behavior/calculate",
    response=BehaviorCalculationSchema,
    auth=django_auth,
)
def api_calculate_behavior(
    request,
    vorlage_id: int,
    source_type: Literal["vote", "election"] = "vote",
    source_id: int | None = None,
    wahlen_scope: Literal["partei", "parteigruppe", "lager"] = "partei",
    region: str | None = None,
):
    from abst.behavior import calculate_behavior
    try:
        return calculate_behavior(vorlage_id, source_type, source_id, wahlen_scope, region=region)
    except Exception as e:
        raise HttpError(400, str(e))


@router.get(
    "{vorlage_id}/behavior/export-excel",
    auth=django_auth,
)
def api_export_behavior_excel(
    request,
    vorlage_id: int,
    source_type: Literal["vote", "election"] = "vote",
    source_id: int | None = None,
    wahlen_scope: Literal["partei", "parteigruppe", "lager"] = "partei",
    region: str | None = None,
):
    from abst.behavior import generate_behavior_excel
    try:
        excel_bytes = generate_behavior_excel(vorlage_id, source_type, source_id, wahlen_scope, region=region)
        response = HttpResponse(
            excel_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        import datetime
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        source_name = f"vote_{source_id}" if source_type == "vote" else f"nrw2023_{wahlen_scope}"
        if region:
            source_name += f"_{region}"
        filename = f"waehlerwanderung_{vorlage_id}_{source_name}_{timestamp}.xlsx"
        response["Content-Disposition"] = (
            f'attachment; filename="{filename}"'
        )
        return response
    except Exception as e:
        raise HttpError(400, str(e))


@router.get("{vorlage_id}/timeline", response=list[dict])
def api_get_timeline(request, vorlage_id: int):
    from abst.store import get_national_timeline
    try:
        return get_national_timeline(vorlage_id)
    except Exception as e:
        raise HttpError(400, str(e))


class CorrelationItemSchema(Schema):
    id: str
    name: str
    coefficient: float


@router.get("{vorlage_id}/correlations/options")
def get_correlations_options(request, vorlage_id: int):
    options = [
        m for m in _scatter_metrics()
        if m["id"] not in ("wahlen_result", "abstimmung_result") and not m["id"].startswith("pop_age_")
    ]
    return {"metrics": options}


@router.get("{vorlage_id}/correlations/data", response=list[CorrelationItemSchema])
def get_correlations_data(request, vorlage_id: int, metric_id: str = "ja_prozent"):
    from abst.store import get_correlations
    try:
        return get_correlations(vorlage_id, metric_id)
    except Exception as exc:
        raise HttpError(400, str(exc)) from exc


@router.get("{vorlage_id}/residuals", response=list[ResidualPointSchema])
def get_residuals(request, vorlage_id: int):
    from abst.store import get_residuals_data
    try:
        return get_residuals_data(vorlage_id)
    except Exception as exc:
        raise HttpError(400, str(exc)) from exc


@router.get("{vorlage_id}/residuals/export")
def export_residuals(request, vorlage_id: int):
    from django.http import HttpResponse
    from abst.store import get_residuals_data
    import io
    import pandas as pd
    
    try:
        data = get_residuals_data(vorlage_id)
        if not data:
            return HttpResponse("No data available", status=400)
            
        df = pd.DataFrame(data)
        
        columns_map = {
            "geo_id": "Gemeinde-ID",
            "name": "Gemeinde",
            "kanton": "Kanton",
            "anzahl_stimmberechtigte": "Stimmberechtigte",
            "predicted_ja": "Prognose Ja (%)",
            "actual_ja": "Resultat Ja (%)",
            "residual_ja": "Abweichung Ja (%)",
            "predicted_bet": "Prognose Beteiligung (%)",
            "actual_bet": "Resultat Beteiligung (%)",
            "residual_bet": "Abweichung Beteiligung (%)"
        }
        
        export_cols = [col for col in columns_map.keys() if col in df.columns]
        df_export = df[export_cols].rename(columns=columns_map)
        
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
            df_export.to_excel(writer, sheet_name="Residuals", index=False)
            
            workbook = writer.book
            worksheet = writer.sheets["Residuals"]
            for i, col in enumerate(df_export.columns):
                column_len = max(df_export[col].astype(str).str.len().max(), len(col)) + 3
                worksheet.set_column(i, i, column_len)
                
        output.seek(0)
        
        response = HttpResponse(
            output.read(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = f'attachment; filename="residuals_vorlage_{vorlage_id}.xlsx"'
        return response
    except Exception as exc:
        raise HttpError(400, str(exc)) from exc

