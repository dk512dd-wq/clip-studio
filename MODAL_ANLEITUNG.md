# Modal-Anleitung (Video-Engine)

Diese Schritte brauchst Du einmal. Danach reicht ein Befehl pro Lauf.

## 1. Konto anlegen
1. Öffne modal.com und melde Dich an (zum Beispiel mit GitHub).
2. Das Startguthaben gibt es ohne Karte.
3. Prüfe unter Settings, dass kein Zahlungsmittel nötig ist.

## 2. Modal auf dem Mac einrichten
1. Terminal öffnen.
2. `pip install modal`
3. `modal token new` (der Browser öffnet sich, bestätige dort).

## 3. Zwei Secrets anlegen
Im Browser unter Secrets, oder per Terminal:
1. `modal secret create elevenlabs ELEVENLABS_API_KEY=Dein_Schlüssel`
2. `modal secret create github GITHUB_TOKEN=Dein_Token`

Die Namen müssen genau so heißen: `elevenlabs` und `github`.

## 4. Gewichte einmal laden
1. In den Ordner der Engine wechseln.
2. `modal run modal_app.py --setup`
3. Das dauert einmal etwa 30 bis 60 Minuten. Die Dateien bleiben im Volume gespeichert.

## 5. Testlauf mit einem Video
1. `modal run modal_app.py --jobs v01`
2. Die Ergebnisse landen per git push im Zweig gta-engine unter out/.

## 6. Zeit pro Video messen
1. Am Ende des Laufs steht die Gesamtzeit in Minuten.
2. Die Zeit pro Shot steht in out/v01/render_log.csv (Spalte render_s).
3. Rechne: Minuten mal Preis pro Minute der A100-40GB (siehe modal.com/pricing).
4. Notiere beide Werte. Damit planen wir die weiteren Läufe.

## Mehrere Videos
`modal run modal_app.py --jobs v01,v02,v06`

Ein Aufruf läuft höchstens 3 Stunden. Fertige Videos werden beim nächsten Lauf übersprungen.
