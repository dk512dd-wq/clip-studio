# Bilder mit ChatGPT erzeugen (Claude in Chrome, Daniels Konto)

Werkzeuge: mcp__claude-in-chrome__* (lade sie per ToolSearch in EINEM Aufruf: tabs_context_mcp, tabs_create_mcp, navigate, computer, javascript_tool, find, file_upload, read_page) und mcp__remote-devices__device_bash (Mac-Ordner Downloads liegt dort unter $HOME/mnt/Downloads).

Pro Video (Datei /home/claude/engine/chatgpt/vXX.json mit "uploads" und "messages"):
1. Rufe tabs_context_mcp auf, dann tabs_create_mcp für einen EIGENEN neuen Tab. Nutze nie fremde Tabs. Pro Video ein neuer Chat: navigate zu https://chatgpt.com/
2. Referenzbilder hochladen: find "Fotos anhängen" (file-input, hidden) und file_upload mit origin https://chatgpt.com und den Pfaden /home/claude/refjpg/<datei> aus "uploads".
3. Nachricht senden: Klick in das Textfeld "ChatGPT fragen", dann javascript_tool: document.execCommand('insertText', false, <TEXT als JSON-String>) ; danach Taste Return (computer key "Return"). Nicht mit computer type tippen (Zeilenumbrüche würden zu früh senden).
4. Warten bis fertig: per javascript_tool alle 15 s prüfen:
   ({n:[...document.querySelectorAll('img')].filter(i=>i.naturalWidth>600 && i.complete).length, busy:!!document.querySelector('[data-testid="stop-button"]')})
   Fertig, wenn busy false ist und n um 1 gestiegen ist (Wert vor dem Senden merken). Meist 40 bis 120 s.
5. Prüfen: Screenshot (scale 0.5) ansehen. Gut ist: GTA San Andreas PS2 Look wie die Referenz (kantig, verwaschene Texturen, warmes Licht), Hochformat, kein Text, Figuren passen zur Beschreibung, Soldaten in Flecktarn. Wenn schlecht: schreibe "Bitte Bild <Nr> neu, <was falsch ist>. Gleicher Stil wie die Referenzbilder." und warte erneut. Höchstens 2 Neuversuche.
6. Herunterladen ohne Klick auf Buttons, per javascript_tool:
   const imgs=[...document.querySelectorAll('img')].filter(i=>i.naturalWidth>600); const im=imgs[imgs.length-1]; const b=await (await fetch(im.src)).blob(); const a=document.createElement('a'); a.href=URL.createObjectURL(b); a.download='<VID>__<KEY>.png'; document.body.appendChild(a); a.click(); a.remove(); b.size
   Beispiel Dateiname: v03__k_flur.png
7. Kontrolle: device_bash "ls -l $HOME/mnt/Downloads | grep <VID>__" muss die Datei zeigen.
8. Nächste Nachricht aus "messages" (gleicher Chat), wieder ab Schritt 3. Am Ende des Videos neuen Tab/Chat für das nächste Video.
Regeln: Niemals etwas anderes in ChatGPT tun, keine Einstellungen ändern, keine Dateien löschen. Wenn ChatGPT ein Limit meldet oder 3x hintereinander scheitert: stoppen und berichten.
Am Ende: Liste der heruntergeladenen Dateien pro Video und Probleme. Schließe deine Tabs am Ende.

## REGEL (Daniel, 08.12. 21:28): Jeder Prompt allein vollständig
ChatGPT vergisst im selben Chat die Referenzen. Darum bei JEDEM Standbild: kompletter Stil- und Figurenprompt (so detailliert wie möglich, als wäre es das erste Bild) plus die Referenzbilder neu anhängen. Nie nur "mach jetzt das nächste".

## FESTE REGEL Dienstgrade (Daniel, 08.12. 21:37): nur echte Heer-Dienstgrade, nie selbst erfunden
Schulterklappen Feldanzug Flecktarn. Quelle: Uniformanordnung Bundeswehr, bundeswehr.de Dienstgradabzeichen Heer.
- Rekrut/Grenadier: keine Abzeichen. Gefreiter: 1 Schrägstreifen, Obergefreiter: 2, Hauptgefreiter: 3 (Mannschaft, Schrägstreifen auf beiden Schulterklappen).
- Unteroffizier: eine unten offene Tresse. Stabsunteroffizier: eine geschlossene Tresse.
- Feldwebel: 1 Winkel (Spitze oben) plus geschlossene Tresse. Oberfeldwebel: 2 Winkel plus Tresse.
- Hauptfeldwebel: 1 Kopfwinkel (Spitze oben) plus geschlossene Tresse. Stabsfeldwebel: Kopfwinkel, darunter 1 Winkel, plus Tresse.
- Leutnant: 1 silberner Stern. Oberleutnant: 2 silberne Sterne. Hauptmann: 3 silberne Sterne. Major: silbernes Eichenlaub plus 1 silberner Stern. Oberstleutnant: Eichenlaub plus 2 Sterne.
ROLLEN: Ausbilder/Gruppenführer = Hauptfeldwebel (Kopfwinkel plus Tresse). Zugführer = Oberleutnant (2 Sterne). Kompaniechef = Hauptmann (3 Sterne), alternativ Major (Eichenlaub plus Stern) für Höheres. Rekrut = keine Abzeichen oder 1 Schrägstreifen.
BILDER: Abzeichen im ChatGPT-Prompt genau so beschreiben (Anzahl Sterne, Winkel, Tresse, Eichenlaub). Nach jedem Bild Schulterklappen prüfen, falsche neu generieren. Nichts frei erfinden.

## Dienstgrade festgelegt (Daniel 08.12. 23:14, ok)
Feldjaeger 1 = Hauptfeldwebel, Feldjaeger 2 = Oberleutnant (2 Sterne), Karriereberater = Hauptmann (3 Sterne), Onkel v02 = Hauptfeldwebel, Pilot v11 = Fliegeranzug ohne Abzeichen sichtbar.
Neu erzeugen Donnerstag: v09 k_buero, k_fj1; v13 k_fj1, k_fj2; v16 k_buero, k_berater, k_berater_shock. Siehe PRUEFUNG_DIENSTGRADE.md.

## REGEL Lippensync (09.12.)
- Jede Sprechszene: genau EINE Person im Bild, nah (Kopf bis Brust), Gesicht zur Kamera, Mund geschlossen, neutraler bis leichter Ausdruck.
- Totalen und Bilder mit zwei oder mehr Personen nur als stumme Zwischenschnitte (kind still/react/motion), nie als Sprechbild.
- Schock- und Lachbilder mit offenem Mund nur als react, nicht als Sprechbild.
