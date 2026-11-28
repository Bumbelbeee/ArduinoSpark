# Serielles Protokoll Sparki ↔ Laptop

Verbindung: USB-Seriell, **9600 Baud**, Standardport `COM7` (in der Weboberfläche wählbar).
Dieses Dokument ist der Vertrag zwischen Firmware (`firmware/`) und Backend (`backend/`).
Jeder neue Befehl wird hier eingetragen, **bevor** er gemergt wird.

## Befehle Laptop → Sparki

| Befehl | Wirkung | Antwort |
| --- | --- | --- |
| `G` / `g` | Linienfolgen starten | `STATUS:LAEUFT` |
| `S` / `s` | Stoppen, Motoren aus | `STATUS:GESTOPPT` |

Das Backend hängt an jeden Befehl ein `\n` an; die Firmware ignoriert alle anderen Zeichen.

## Telemetrie Sparki → Laptop

Einmal pro Sekunde, unabhängig von Befehlen:

```
L:<links> M:<mitte> R:<rechts> Fehler:<abweichung> Motor:<links>/<rechts> Status:<LAEUFT|GESTOPPT>
```

- `L`, `M`, `R`: Rohwerte der Liniensensoren (kleiner = dunkler, Schwelle 700)
- `Fehler`: Abweichung von der Linienmitte, −100 … 100 (negativ = Linie liegt links)
- `Motor`: aktuelle Geschwindigkeit links/rechts in Prozent

## Geplant (siehe Spec für den Agenten)

`PING`, `SCAN a1 a2 step`, `LIGHT`, `EDGE`, `GRIP OPEN|CLOSE`, `STATUS`, jeweils mit
genau einer Antwortzeile `OK …` oder `ERR …`. Erst eintragen, wenn implementiert und getestet.
