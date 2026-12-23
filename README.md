# Abstimmungsstudio

Tool für Hochrechnungen und Analysen zu Abstimmungen in der Schweiz, auf eidgenössischer, kantonaler und kommunaler Ebene.

## Struktur

Pro Abstimmungstag gibt es einen Datensatz mit den Geodaten:

<https://opendata.swiss/de/dataset/geodaten-zu-den-eidgenoessischen-abstimmungsvorlagen>

Die Abstimmungsresultate gibt es über drei verschiedene Packages, die Metadaten verlinken auf die verschiedenen Resourcen.

<https://ckan.opendata.swiss/api/3/action/package_show?id=echtzeitdaten-am-abstimmungstag-zu-eidgenoessischen-abstimmungsvorlagen>

```json
{
  "result": {
    "resources": [
      {
        "url": "...",
        "description": { "de": "...", "fr": "..." },
        "name": { "de": "...", "fr": "..." }
      }
    ]
  }
}
```

Ein Datensatz sieht so aus, wir sind an den Gemeinden und Kantonen interessiert für die verschiedenen Zwischen- und Endresultate.

```json

{
"abstimmtag":"20190210",
"timestamp":"2026-02-27T18:34:18",
"spatial_reference": [
 {
  "spatial_unit" : "kant",
  "spatial_date": "1979-01-01"
 },
 {
  "spatial_unit" : "bezk",
  "spatial_date": "2026-01-01"
 },
 {
  "spatial_unit" : "voge",
  "spatial_date": "2026-01-01"
 }
],
"schweiz":
{
"geoLevelnummer":0,
"geoLevelname":"Schweiz",
"nochKeineInformation": false,
"vorlagen":[
 {
 "vorlagenId":6260,
 "reihenfolgeAnzeige":6260,
 "vorlagenTitel": [
 {
  "langKey" : "de",
  "text": "Volksinitiative «Zersiedelung stoppen – für eine nachhaltige Siedlungsentwicklung (Zersiedelungsinitiative)»"
 },
 {
  "langKey" : "fr",
  "text": "Initiative populaire «Stopper le mitage – pour un développement durable du milieu bâti (initiative contre le mitage)»"
 },
 {
  "langKey" : "it",
  "text": "Iniziativa popolare «Fermare la dispersione degli insediamenti – per uno sviluppo insediativo sostenibile (Iniziativa contro la dispersione degli insediamenti)»."
 },
 {
  "langKey" : "rm",
  "text": "Iniziativa dal pievel «Franar laconstrucziun dischordinada – per in svilup durabel dals abitadis (Iniziativa cunter la construcziun dischordinada)»."
 },
 {
  "langKey" : "en",
  "text": "Popular initiative 'Stop urban sprawl - for sustainable urban development (urban sprawl initiative)'"
 }
 ],
 "vorlageBeendet": true,
 "provisorisch":false,
 "vorlageAngenommen":  false,
 "vorlagenArtId":  3,
 "hauptvorlagenId":  null,
    "reserveInfoText": null,
 "doppeltesMehr":true,
   "staende": {
 "jaStaendeGanz":0,
 "neinStaendeGanz":20,
 "anzahlStaendeGanz":20,
 "jaStaendeHalb":0,
 "neinStaendeHalb":6,
 "anzahlStaendeHalb":6
},
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":36.339595634,
       "jaStimmenAbsolut":737241,
       "neinStimmenAbsolut":1291513,
       "stimmbeteiligungInProzent":37.920333959,
       "eingelegteStimmzettel":2058938,
       "anzahlStimmberechtigte":5429641,
       "gueltigeStimmen":2028754
       }
,
"kantone":[
   {
   "geoLevelnummer":"1",
   "geoLevelname":"Zürich",
   "resultat":
       {
       "vorlageBeendet":true,
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":40.038409771,
       "jaStimmenAbsolut":148438,
       "neinStimmenAbsolut":222301,
       "stimmbeteiligungInProzent":39.864757571,
       "eingelegteStimmzettel":374057,
       "anzahlStimmberechtigte":938315,
       "gueltigeStimmen":370739
       }
"gemeinden":[
   {
   "geoLevelnummer":"1",
   "geoLevelname":"Aeugst am Albis",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":43.887147335,
       "jaStimmenAbsolut":280,
       "neinStimmenAbsolut":358,
       "stimmbeteiligungInProzent":45.584045584,
       "eingelegteStimmzettel":640,
       "anzahlStimmberechtigte":1404,
       "gueltigeStimmen":638
       }
}
,
   {
   "geoLevelnummer":"2",
   "geoLevelname":"Affoltern am Albis",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":36.044428520,
       "jaStimmenAbsolut":1006,
       "neinStimmenAbsolut":1785,
       "stimmbeteiligungInProzent":39.224137931,
       "eingelegteStimmzettel":2821,
       "anzahlStimmberechtigte":7192,
       "gueltigeStimmen":2791
       }
}
,
   {
   "geoLevelnummer":"3",
   "geoLevelname":"Bonstetten",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":37.782936738,
       "jaStimmenAbsolut":651,
       "neinStimmenAbsolut":1072,
       "stimmbeteiligungInProzent":47.552638775,
       "eingelegteStimmzettel":1739,
       "anzahlStimmberechtigte":3657,
       "gueltigeStimmen":1723
       }
}
,
   {
   "geoLevelnummer":"4",
   "geoLevelname":"Hausen am Albis",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":39.554317549,
       "jaStimmenAbsolut":426,
       "neinStimmenAbsolut":651,
       "stimmbeteiligungInProzent":43.173723783,
       "eingelegteStimmzettel":1091,
       "anzahlStimmberechtigte":2527,
       "gueltigeStimmen":1077
       }
}
,
   {
   "geoLevelnummer":"5",
   "geoLevelname":"Hedingen",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":39.449541284,
       "jaStimmenAbsolut":473,
       "neinStimmenAbsolut":726,
       "stimmbeteiligungInProzent":47.694126922,
       "eingelegteStimmzettel":1210,
       "anzahlStimmberechtigte":2537,
       "gueltigeStimmen":1199
       }
}
,
   {
   "geoLevelnummer":"6",
   "geoLevelname":"Kappel am Albis",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":38.050314465,
       "jaStimmenAbsolut":121,
       "neinStimmenAbsolut":197,
       "stimmbeteiligungInProzent":43.454790823,
       "eingelegteStimmzettel":322,
       "anzahlStimmberechtigte":741,
       "gueltigeStimmen":318
       }
}
,
   {
   "geoLevelnummer":"7",
   "geoLevelname":"Knonau",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":39.708265802,
       "jaStimmenAbsolut":245,
       "neinStimmenAbsolut":372,
       "stimmbeteiligungInProzent":41.610738255,
       "eingelegteStimmzettel":620,
       "anzahlStimmberechtigte":1490,
       "gueltigeStimmen":617
       }
}
,
   {
   "geoLevelnummer":"8",
   "geoLevelname":"Maschwanden",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":37.344398340,
       "jaStimmenAbsolut":90,
       "neinStimmenAbsolut":151,
       "stimmbeteiligungInProzent":53.913043478,
       "eingelegteStimmzettel":248,
       "anzahlStimmberechtigte":460,
       "gueltigeStimmen":241
       }
}
,
   {
   "geoLevelnummer":"9",
   "geoLevelname":"Mettmenstetten",
   "geoLevelParentnummer":"101",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":35.392217418,
       "jaStimmenAbsolut":573,
       "neinStimmenAbsolut":1046,
       "stimmbeteiligungInProzent":47.449723113,
       "eingelegteStimmzettel":1628,
       "anzahlStimmberechtigte":3431,
       "gueltigeStimmen":1619
       }
}
...
],
"zaehlkreise":[
   {
   "geoLevelnummer":"10230",
   "geoLevelname":"Winterthur Altstadt",
   "geoLevelParentnummer":"230",
   "resultat":
       {
       "gebietAusgezaehlt":true,
       "jaStimmenInProzent":50.140891762,
       "jaStimmenAbsolut":3025,
       "neinStimmenAbsolut":3008,
       "stimmbeteiligungInProzent":44.046085588,
       "eingelegteStimmzettel":6155,
       "anzahlStimmberechtigte":13974,
       "gueltigeStimmen":6033
       }
}
,
   {
   "geoLevelnummer":"10261",
   "geoLevelname":"Zürich Kreise 1 und 2",
   "geoLevelParentnummer":"261",
   "resultat":
       {
       "gebietAusgezaehlt":false,
       "jaStimmenInProzent":null,
       "jaStimmenAbsolut":null,
       "neinStimmenAbsolut":null,
       "stimmbeteiligungInProzent":null,
       "eingelegteStimmzettel":null,
       "anzahlStimmberechtigte":null,
       "gueltigeStimmen":null
       }
}
,
,
```

## Hochrechnungen

Für Hochrechnungen verwenden wir Sub-Matrix Factorization auf den Gemeinderesultaten der vergangenen Abstimmungen.

> We address the problem of predicting aggregate vote outcomes (e.g., national) from partial outcomes (e.g., regional) that are revealed sequentially. We combine matrix factorization techniques and generalized linear models (GLMs) to obtain a flexible, efficient, and accurate algorithm. This algorithm works in two stages: First, it learns representations of the regions from high-dimensional historical data. Second, it uses these representations to fit a GLM to the partially observed results and to predict unobserved results. We show experimentally that our algorithm is able to accurately predict the outcomes of Swiss referenda, U.S. presidential elections, and German legislative elections. We also explore the regional representations in terms of ideological and cultural patterns. Finally, we deploy an online Web platform (<www.predikon.ch>) to provide real- time vote predictions in Switzerland and a data visualization tool to explore voting behavior. A by-product is a dataset of sequential vote results for 330 referenda and 2196 Swiss municipalities.

Für jede Abstimmung wird eine neue Zerlegung mit den alten Resultaten erstellt, für alle Gemeinden, die im Geodatensatz enthalten sind.

Am Abstimmungssonntag wird von 12:00 jede Minute der aktuellste Stand der Resultate geholt und für die fehlenden Gemeinden wird mit einem Generalized Linear Model berechnet. Unter `docs/immer2020submatrix.pdf` wird die Methode genauer beschrieben.

- Ein Django Backend für die API und die Weboberläche mit HTML und Javascript
- Postgresql für Relationale Daten
- InfluxDB für die Resultate der Gemeinden

## Export für Präsentationen

Das Foliendeck-Repository `do-slidevs` holt Resultate, Wählerwanderungen und
Streudaten über `/api/export/` ab und legt sie neben die Präsentation. Ein
gebautes Deck liegt statisch auf slides.d-o.li: es kann kein Session-Cookie
mitschicken und diese Anwendung spricht kein CORS. Deshalb wird einmal beim
Bauen abgeholt statt zur Laufzeit gefragt.

Angemeldet wird sich mit einem Token im Kopf `X-Abst-Token`, nicht mit der
Session — der Aufrufer ist ein Build-Skript und kein Browser. Erlaubte Tokens
stehen in der `.env`:

```
ABST_EXPORT_TOKENS=erstes-token,zweites-token
```

**Ohne Eintrag ist der Export abgeschaltet.** Er gibt auch die
Wählerwanderung heraus, die sonst hinter `django_auth` liegt; ein Token
gehört deshalb behandelt wie ein Zugang.

| Endpunkt                        | Inhalt                                                                                                                  |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `GET /api/export/vorlagen`      | kurze Liste zum Nachschlagen der `vorlagen_id`                                                                          |
| `GET /api/export/{vorlagen_id}` | ein Bündel: Vorlage, Total, Kantone, Gemeinden — mit `?scatter=true` und `?behavior=true` auch Streudaten und Wanderung |
| `GET /api/export/geo/{datum}`   | das TopoJSON eines GeoStands, Ebenen auf feste Namen umbenannt und auf die gebrauchten Eigenschaften gekürzt            |

Die Form der Antworten ist eine Abmachung mit den Vue-Komponenten drüben
(`theme/components/Vote*.vue`). Felder dazunehmen ist unproblematisch,
umbenennen bricht die Decks — auch die schon gebauten, denn deren Daten liegen
als Datei bei. Der Schlüssel `schema` benennt die Fassung.

Die Geodaten werden beim Ausliefern verkleinert: Bezirke fallen weg, die
Ebenen heissen `land`, `kantone`, `gemeinden`, `zaehlkreise` und `seen`, und
je Fläche bleiben nur die Eigenschaften, auf die verbunden oder beschriftet
wird. Aus 810 KB werden so 618 KB, mit gzip 179 KB.

## Deployment

Every push to `main` builds the image, publishes it to
`ghcr.io/digital-organizing/abstimmungsstudio` and deploys it to the
organisation's app platform, where the app runs as `abstimmungsstudio-prod` on
the host `app-daily`. The deploy job joins the tailnet, logs in to the
app host through Tailscale SSH and asks for the deploy; its steps
are a copy of the shared workflow in the `digital-organizing/infra`
repository, which this public repository cannot call. It
needs the repository secrets `TS_OAUTH_CLIENT_ID` and `TS_OAUTH_SECRET` and no
SSH key. The platform runs `python manage.py migrate` before it switches to
the new image.

What runs on the server and what the app gets there is decided in the infra
repository, not here: `apps/abstimmungsstudio.compose.yml` (the services:
web, worker, scheduler, Redis), `apps/abstimmungsstudio.yml` (domain, limits,
the settings that are not secret) and
`secrets/daily/abstimmungsstudio.prod.yaml` (`SECRET_KEY`, the InfluxDB token,
the object storage keys, the API tokens, the database password). A new
service or a changed command is a change there.

## Resultate erfassen (Formular und Agenten)

Gemeinden melden ihre Resultate für alle Vorlagen des Tages zusammen, deshalb
wird pro Gemeinde erfasst, nicht pro Vorlage. Das Formular unter
`/manual-entry/` braucht ein Login; ein Agent, der Resultate anderswo abholt,
meldet sich mit einem Token im Kopf `X-Abst-Token` an:

```
ABST_INGEST_TOKENS=agent-token
```

Das sind **Schreibrechte** auf Zahlen, die in die Hochrechnung und auf die
öffentlichen Seiten gehen, darum getrennt von `ABST_EXPORT_TOKENS`.

| Endpunkt | Inhalt |
| --- | --- |
| `GET /api/abst/manual-results/{geo_id}` | Vorlagen des aktuellsten Tages für diese Gemeinde (eidgenössische und die ihres Kantons), bereits erfasste Resultate, Stimmberechtigte |
| `POST /api/abst/manual-results` | `{"geo_id", "anzahl_stimmberechtigte", "results": [{"vorlage_id", "ja_stimmen", "nein_stimmen"}], "overwrite": false}` |

Geprüft wird alles, bevor etwas geschrieben wird: Eine Zeile mit einer Vorlage
aus einem anderen Kanton, doppelten Vorlagen oder mehr Stimmen als
Stimmberechtigte weist die ganze Meldung zurück (400). Die BFS-Nummern stehen
in `GET /api/abst/{vorlage_id}/gemeinden/stand`.

Ist für eine Vorlage schon ein anderes definitives Resultat gespeichert, kommt
409 zurück, ausser mit `"overwrite": true`. Der Grund: Der Import aus dem
BFS-Feed schreibt nur Zahlen, die er noch nicht kennt. Ein manuell erfasstes
Resultat vor dem offiziellen wird von diesem korrigiert, sobald die Zahlen
abweichen; eines, das ein offizielles überschreibt, bliebe dagegen stehen.

## Lokal entwickeln

`DEBUG` ist ausgeschaltet, wenn nichts anderes gesagt wird, und ohne `DEBUG`
startet die Anwendung nur mit einem eigenen `SECRET_KEY`. Lokal, auch für
`manage.py test`, gehört deshalb in die `.env`:

```
DEBUG=True
```

## Zwei-Faktor-Login

Wer sich im Admin anmeldet, kann unter `/admin/mfa/` (Link im Kontomenü des
Admins) eine Authenticator-App einrichten. Danach verlangt der Login nach dem
Passwort auch den Code. Superuser entfernen einen verlorenen Authenticator im
Admin unter «TOTP devices».

Mit `MFA_REQUIRED=True` ist die App für alle vorgeschrieben: Wer keine hat,
kommt nur noch auf die Einrichtungsseite. Öffentliche Seiten und Tokens sind
davon nicht betroffen.
