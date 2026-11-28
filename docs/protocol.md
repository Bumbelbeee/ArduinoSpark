# Serielles Protokoll Sparki ↔ Laptop

Verbindung: USB-Seriell, **9600 Baud**, Standardport `COM8` (in der Weboberfläche wählbar).
Dieses Dokument ist der Vertrag zwischen Firmware (`firmware/`) und Backend (`backend/`).
Jeder neue Befehl wird hier eingetragen, **bevor** er gemergt wird.

## Befehle Laptop → Sparki

| Befehl | Wirkung | Antwort |
| --- | --- | --- |
| `G` / `g` | Linienfolgen starten | `STATUS:LAEUFT` |
| `S` / `s` | Stoppen, Motoren aus | `STATUS:GESTOPPT` |
| `D` / `d` | Während des Linienfolgens 360° auf der Stelle drehen, danach weiterfolgen | `STATUS:DREHT`, danach `STATUS:DREHUNG_FERTIG` |
| `H` / `h` | Anhalten, 2 Sekunden warten, Kopf zweimal von 30° links nach 30° rechts schwenken, zentrieren und vorherigen Fahrzustand fortsetzen | `STATUS:HELLO_START`, danach `STATUS:HELLO_FERTIG` oder `STATUS:HELLO_FERTIG_GESTOPPT` |
| `L` / `l` | Grundtempo direkt auf Minimum 30 setzen | `STATUS:TEMPO:30` |
| `F` / `f` | Grundtempo direkt auf Maximum 100 setzen | `STATUS:TEMPO:100` |

Das Backend hängt an jeden Befehl ein `\n` an; die Firmware ignoriert alle anderen Zeichen.

Bei ausgeführten Befehlen gibt Sparki einen kurzen 40-ms-Piepton aus und zeigt den Befehl etwa eine Sekunde auf dem LCD. Danach zeigt das Display den aktuellen Zustand (`Driving...`, `Stopped`, `Turning...` oder während der Geste `Hello...`).

## Telemetrie Sparki → Laptop

Einmal pro Sekunde, unabhängig von Befehlen:

```
L:<links> M:<mitte> R:<rechts> Fehler:<abweichung> Motor:<links>/<rechts> Status:<LAEUFT|GESTOPPT|DREHT|HELLO>
```

- `L`, `M`, `R`: Rohwerte der Liniensensoren (kleiner = dunkler, Schwelle 700)
- `Fehler`: Abweichung von der Linienmitte, −100 … 100 (negativ = Linie liegt links)
- `Motor`: aktuelle Geschwindigkeit links/rechts in Prozent

## Geplant (siehe Spec für den Agenten)

`PING`, `SCAN a1 a2 step`, `LIGHT`, `EDGE`, `GRIP OPEN|CLOSE`, `STATUS`, jeweils mit
genau einer Antwortzeile `OK …` oder `ERR …`. Erst eintragen, wenn implementiert und getestet.
